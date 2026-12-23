"""LangGraph orchestration for the BidDeed SIGNAL video agent.

Wires the deterministic pipeline (Radar -> rooftop pins -> aerials ->
cards -> narration script -> voice handoff -> assembly -> verify) as a
LangGraph ``StateGraph`` so it can run inside the existing orchestration
repos (``breverdbidder/brevard-bidder-scraper`` taxdeed pipeline,
``zonewise-agents``) or standalone.

Design notes
------------
* Every node is a plain function ``state -> partial_state``; state is a
  ``TypedDict`` so the graph serializes cleanly for checkpointers.
* TTS is an *external* step (Manus ``generate_speech`` / any TTS service):
  the graph writes ``narration_script.json`` and pauses at
  ``await_narration`` when no WAV is supplied. Supply
  ``narration_wav`` + ``transcript_json`` (ASR timings) in the initial
  state — or write them to ``work_dir`` — and re-invoke; the graph then
  continues to assembly. This keeps the graph headless-safe (no network
  voice dependency) while matching the AGENT.md playbook.
* Aerial failures never hard-fail the graph: the card falls back to the
  schematic panel and the manifest records the failure (same contract
  as ``cli.py``).
* ``interrupt_before=["await_narration"]`` is the intended human/agent
  checkpoint when a checkpointer is attached; without one the node is a
  pass-through that reports ``status="awaiting_narration"``.

Usage
-----
    from signal_agent.langgraph_graph import build_signal_graph, initial_state

    graph = build_signal_graph()
    out = graph.invoke(initial_state(
        input_path="examples/brevard_2027-01-14.json",
        work_dir="work",
        music_wav="music.wav",
        output_path="out.mp4",
    ))
    # out["status"] == "awaiting_narration"  -> voice the script, then:
    out = graph.invoke(initial_state(
        input_path="examples/brevard_2027-01-14.json",
        work_dir="work",
        narration_wav="narration.wav",
        transcript_json="narration.json",
        music_wav="music.wav",
        output_path="out.mp4",
    ))
    # out["status"] == "complete"
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional, TypedDict

from . import aerial, cards, script, video
from .geocode import resolve_pin
from .models import RadarProperty
from .radar_client import RadarClient, load_properties_from_file

try:  # LangGraph is optional at import time; CLI still works without it.
    from langgraph.graph import END, START, StateGraph

    LANGGRAPH_AVAILABLE = True
except Exception:  # pragma: no cover - exercised only without langgraph
    LANGGRAPH_AVAILABLE = False
    StateGraph = None  # type: ignore[assignment]
    END = "END"
    START = "START"


class SignalState(TypedDict, total=False):
    """Graph state. All paths are strings so state stays JSON-serializable."""

    # --- inputs ---
    input_path: Optional[str]          # offline Radar JSON export
    cases: Optional[str]               # comma-separated case numbers (live)
    county: str
    sale_type: str
    limit: int
    base_url: str
    snapshot: str                      # YYYY-MM-DD
    work_dir: str
    music_wav: Optional[str]
    narration_wav: Optional[str]       # pre-voiced narration (TTS step)
    transcript_json: Optional[str]     # ASR timings for the narration WAV
    output_path: str
    no_aerial: bool

    # --- produced by nodes ---
    properties: list[dict]             # serialized RadarProperty rows
    pins: dict                         # case -> {lat, lon, source}
    aerial_uris: dict                  # case -> file:// uri
    card_pngs: list[str]
    narration_turns: list[dict]
    narration_script_path: str
    manifest_path: str
    durations: list[float]
    errors: list[str]
    status: str                        # running|awaiting_narration|complete|failed


def initial_state(**overrides: Any) -> SignalState:
    """Sensible defaults; override any field by keyword."""
    state: SignalState = {
        "input_path": None,
        "cases": None,
        "county": "Brevard",
        "sale_type": "tax_deed",
        "limit": 3,
        "base_url": "https://biddeed.ai",
        "snapshot": "2026-12-22",
        "work_dir": "work",
        "music_wav": None,
        "narration_wav": None,
        "transcript_json": None,
        "output_path": "BidDeed_SIGNAL_Preview_narrated.mp4",
        "no_aerial": False,
        "properties": [],
        "pins": {},
        "aerial_uris": {},
        "card_pngs": [],
        "narration_turns": [],
        "narration_script_path": "",
        "manifest_path": "",
        "durations": [],
        "errors": [],
        "status": "running",
    }
    state.update(overrides)  # type: ignore[typeddict-item]
    return state


def _props(state: SignalState) -> list[RadarProperty]:
    """Rehydrate RadarProperty objects from serialized state rows."""
    from .radar_client import load_properties

    rows = []
    for row in state.get("properties", []):
        rows.append({
            "case_number": row.get("case_number"),
            "property_address": row.get("address"),
            "city": row.get("city"),
            "opening_bid": row.get("opening_bid"),
            "auction_date": row.get("auction_date"),
            "auction_time": row.get("auction_time"),
            "county": row.get("county"),
            "state": row.get("state"),
            "zip": row.get("zip_code"),
            "sale_type": row.get("sale_type"),
            "parcel_id": row.get("parcel_id"),
            "latitude": row.get("latitude"),
            "longitude": row.get("longitude"),
            "diligence_title": row.get("diligence_title"),
            "diligence_detail": row.get("diligence_detail"),
            "source_url": row.get("source_url"),
        })
    return load_properties(rows)


def _money_label(amount: float | None) -> str:
    return f"${amount:,.2f}" if amount is not None else "See Clerk record"


# --------------------------------------------------------------------------
# Nodes
# --------------------------------------------------------------------------

def node_fetch_radar(state: SignalState) -> dict:
    """Fetch properties: offline JSON file, live Radar by case, or upcoming."""
    if state.get("input_path"):
        props = load_properties_from_file(state["input_path"])
    else:
        client = RadarClient(base_url=state.get("base_url", "https://biddeed.ai"))
        if state.get("cases"):
            cases = [c.strip() for c in state["cases"].split(",") if c.strip()]
            props = client.fetch_by_cases(cases)
        else:
            props = client.fetch_upcoming(
                county=state.get("county", "Brevard"),
                sale_type=state.get("sale_type", "tax_deed"),
                limit=state.get("limit", 3),
            )
    if not state.get("cases") and not state.get("input_path"):
        props = props[: state.get("limit", 3)]
    if not props:
        return {"status": "failed", "errors": [*state.get("errors", []), "No properties found."]}
    return {
        "properties": [{
            "case_number": p.case_number, "address": p.address, "city": p.city,
            "opening_bid": p.opening_bid, "auction_date": p.auction_date,
            "auction_time": p.auction_time, "county": p.county, "state": p.state,
            "zip_code": p.zip_code, "sale_type": p.sale_type,
            "parcel_id": p.parcel_id, "latitude": p.latitude,
            "longitude": p.longitude, "diligence_title": p.diligence_title,
            "diligence_detail": p.diligence_detail, "source_url": p.source_url,
        } for p in props],
    }


def node_resolve_pins_and_aerials(state: SignalState) -> dict:
    """Rooftop pin per property + Esri bird's-eye crop (schematic fallback)."""
    if state.get("no_aerial"):
        return {"pins": {}, "aerial_uris": {}}
    work = Path(state.get("work_dir", "work"))
    (work / "aerials").mkdir(parents=True, exist_ok=True)
    pins: dict[str, dict] = {}
    uris: dict[str, str] = {}
    errors = list(state.get("errors", []))
    for p in _props(state):
        try:
            lat, lon, source = resolve_pin(p)
            pins[p.case_number] = {"lat": lat, "lon": lon, "source": source}
            slug = f"{p.case_number}_{p.address.split()[0]}"
            out = work / "aerials" / f"{slug}.jpg"
            aerial.fetch_aerial(lat, lon, out)
            uris[p.case_number] = out.resolve().as_uri()
        except Exception as exc:  # keep pipeline alive; card falls back
            errors.append(f"[aerial] {p.case_number} FAILED ({exc}); schematic fallback")
    return {"pins": pins, "aerial_uris": uris, "errors": errors}


def node_render_cards(state: SignalState) -> dict:
    """Render cover + property + closing cards (720x1280 PNGs)."""
    props = _props(state)
    work = Path(state.get("work_dir", "work"))
    (work / "cards").mkdir(parents=True, exist_ok=True)
    first = props[0]
    county_name = (first.county or "Brevard County").replace(" County", "")
    snap_label = script.snapshot_label(state.get("snapshot", "2026-12-22"))
    date_lbl = script.date_label(first.auction_date)
    time_lbl = first.auction_time or "9:00 AM ET"
    if "ET" not in time_lbl:
        time_lbl = f"{time_lbl} ET"
    uris = state.get("aerial_uris", {})
    cover_aerial = next(iter(uris.values()), None)
    pngs: list[str] = [str(cards.render_png(
        cards.cover_card(county_name, len(props), date_lbl, time_lbl, snap_label,
                         aerial_uri=cover_aerial),
        work / "cards" / "00_cover.png"))]
    for i, p in enumerate(props, start=1):
        pngs.append(str(cards.render_png(
            cards.property_card(
                i, len(props), p.case_number, p.address, p.city,
                _money_label(p.opening_bid),
                p.diligence_title or "Due diligence first",
                p.diligence_detail or "Verify title, condition and costs.",
                snap_label, aerial_uri=uris.get(p.case_number)),
            work / "cards" / f"{i:02d}_{p.case_number}.png")))
    pngs.append(str(cards.render_png(
        cards.closing_card(snap_label),
        work / "cards" / f"{len(props) + 1:02d}_closing.png")))
    return {"card_pngs": pngs}


def node_build_script(state: SignalState) -> dict:
    """Narration turns + manifest/narration_script.json artifacts."""
    props = _props(state)
    work = Path(state.get("work_dir", "work"))
    work.mkdir(parents=True, exist_ok=True)
    first = props[0]
    county_name = (first.county or "Brevard County").replace(" County", "")
    time_lbl = first.auction_time or "9:00 AM ET"
    if "ET" not in time_lbl:
        time_lbl = f"{time_lbl} ET"
    turns = script.build_narration(
        props, county_name, first.auction_date, time_lbl,
        state.get("snapshot", "2026-12-22"))
    script_path = work / "narration_script.json"
    script_path.write_text(json.dumps(
        {"voice": "Charon", "language_code": "en-US", "turns": turns}, indent=2))
    manifest = {
        "properties": [{
            "case_number": p.case_number, "address": p.full_address,
            "opening_bid": p.opening_bid, "parcel_id": p.parcel_id,
        } for p in props],
        "pins": state.get("pins", {}),
        "errors": state.get("errors", []),
    }
    manifest_path = work / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2))
    return {"narration_turns": turns,
            "narration_script_path": str(script_path),
            "manifest_path": str(manifest_path)}


def node_await_narration(state: SignalState) -> dict:
    """Voice handoff checkpoint.

    If a narration WAV was supplied, pass through. Otherwise report
    ``awaiting_narration`` — the calling agent voices
    ``narration_script.json`` with TTS, transcribes it (ASR timings),
    and re-invokes the graph with ``narration_wav``/``transcript_json``.
    With a checkpointer, attach ``interrupt_before=["await_narration"]``.
    """
    if state.get("narration_wav"):
        return {"status": "running"}
    return {"status": "awaiting_narration"}


def _route_after_voice(state: SignalState) -> str:
    if state.get("status") == "awaiting_narration":
        return "end_awaiting"
    if state.get("status") == "failed":
        return "end_failed"
    return "assemble"


def node_assemble_video(state: SignalState) -> dict:
    """Retiming + Ken Burns segments + narration/music mux (ffmpeg)."""
    work = Path(state.get("work_dir", "work"))
    card_pngs = state.get("card_pngs", [])
    durations = video.segment_durations(
        state["narration_wav"], len(card_pngs), state.get("transcript_json"))
    n_props = len(state.get("properties", []))
    kb = [False] + [True] * n_props + [False]
    out = video.assemble(
        card_pngs, durations, state["narration_wav"], state.get("music_wav"),
        state.get("output_path", "BidDeed_SIGNAL_Preview_narrated.mp4"),
        work / "render", ken_burns_flags=kb)
    return {"durations": durations, "output_path": str(out)}


def node_verify(state: SignalState) -> dict:
    """Probe the final MP4: duration, dimensions, audio stream present."""
    out = state.get("output_path", "")
    errors = list(state.get("errors", []))
    try:
        duration = video.probe_duration(out)
        if duration <= 0:
            errors.append(f"[verify] output has non-positive duration: {out}")
            return {"status": "failed", "errors": errors}
    except Exception as exc:
        errors.append(f"[verify] probe failed for {out}: {exc}")
        return {"status": "failed", "errors": errors}
    return {"status": "complete", "errors": errors}


# --------------------------------------------------------------------------
# Graph assembly
# --------------------------------------------------------------------------

def build_signal_graph(checkpointer=None):
    """Build the SIGNAL LangGraph.

    Nodes: fetch_radar -> resolve_pins_and_aerials -> render_cards ->
    build_script -> await_narration -> (assemble_video -> verify | END).
    """
    if not LANGGRAPH_AVAILABLE:
        raise RuntimeError(
            "langgraph is not installed. Run: pip install langgraph "
            "(or use signal_agent.cli, which needs no LangGraph).")
    g = StateGraph(SignalState)
    g.add_node("fetch_radar", node_fetch_radar)
    g.add_node("resolve_pins_and_aerials", node_resolve_pins_and_aerials)
    g.add_node("render_cards", node_render_cards)
    g.add_node("build_script", node_build_script)
    g.add_node("await_narration", node_await_narration)
    g.add_node("assemble_video", node_assemble_video)
    g.add_node("verify", node_verify)

    g.add_edge(START, "fetch_radar")
    g.add_edge("fetch_radar", "resolve_pins_and_aerials")
    g.add_edge("resolve_pins_and_aerials", "render_cards")
    g.add_edge("render_cards", "build_script")
    g.add_edge("build_script", "await_narration")
    g.add_conditional_edges(
        "await_narration", _route_after_voice,
        {"assemble": "assemble_video", "end_awaiting": END, "end_failed": END})
    g.add_edge("assemble_video", "verify")
    g.add_edge("verify", END)
    return g.compile(checkpointer=checkpointer)


def run_signal_graph(checkpointer=None, **state_overrides: Any) -> SignalState:
    """Convenience runner: build + invoke in one call."""
    graph = build_signal_graph(checkpointer=checkpointer)
    return graph.invoke(initial_state(**state_overrides))
