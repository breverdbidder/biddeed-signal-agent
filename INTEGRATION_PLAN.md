# SIGNAL Agent — LangGraph Integration Plan (ready to run)

Status: **code pushed + tested** (Dec 23, 2026). This plan is the handoff
for wiring the daily SIGNAL video into the existing orchestration.

## Repos (where everything lives)

| repo | visibility | what |
|---|---|---|
| `breverdbidder/biddeed-signal-agent` | **public** | Standalone agent package + LangGraph graph + CLI + tests + example data |
| `breverdbidder/brevard-bidder-scraper` | private (stays private — credential workflows) | Same package at `src/signal_agent/` + entry point `agents/signal_video/` inside the tax-deed LangGraph orchestration |
| `breverdbidder/biddeed-campaign-assets` | **public** | Published videos: `signal-preview/BidDeed_SIGNAL_Aerial_001_narrated.mp4` + narration MP3 |

Watch the aerial video (public, no login):
https://github.com/breverdbidder/biddeed-campaign-assets/blob/main/signal-preview/BidDeed_SIGNAL_Aerial_001_narrated.mp4
Direct file: https://raw.githubusercontent.com/breverdbidder/biddeed-campaign-assets/main/signal-preview/BidDeed_SIGNAL_Aerial_001_narrated.mp4

## Graph (already built)

`src/signal_agent/langgraph_graph.py` — `build_signal_graph()`:

```
fetch_radar → resolve_pins_and_aerials → render_cards → build_script
→ await_narration ─┬─ (no WAV yet) → END status=awaiting_narration
                   └─ (WAV + ASR)  → assemble_video → verify → END complete
```

Nodes are plain `state → partial_state` functions over a JSON-serializable
`SignalState` TypedDict, so the graph composes as a subgraph in
`brevard-bidder-scraper` (`src/agents/taxdeed_langgraph.py`,
`src/orchestration/langgraph_pipeline.py`) or runs standalone.

## Run it (5 minutes)

```bash
pip install -r requirements.txt   # Pillow + langgraph; needs ffmpeg + Chrome
# system deps: ffmpeg, ffprobe, google-chrome (headless screenshots)

# 1) Fetch + pins + aerials + cards + script (stops at voice handoff)
PYTHONPATH=src python -m signal_agent.cli \
  --county Brevard --sale-type tax_deed --limit 3 --work-dir work

# 2) Voice work/narration_script.json with TTS (Charon, en-US), ASR → timings JSON

# 3) Assemble
PYTHONPATH=src python -m signal_agent.cli \
  --county Brevard --sale-type tax_deed --limit 3 \
  --narration-wav narration.wav --transcript-json narration.json \
  --music-wav music.wav --out BidDeed_SIGNAL_Preview_narrated.mp4

# LangGraph equivalent:
#   from signal_agent.langgraph_graph import build_signal_graph, initial_state
#   graph = build_signal_graph()
#   graph.invoke(initial_state(county="Brevard", work_dir="work", ...))
```

Offline example (no network): `--input examples/brevard_2027-01-14.json`.
Tests: `python tests/test_signal_agent.py` (all passing).

## Daily schedule wiring (next step, owner: scraper orchestration)

1. Cron/agent trigger each morning → invoke graph with
   `county=Brevard, sale_type=tax_deed, limit=3, upcoming=true`.
2. On `status=awaiting_narration` → TTS step (Charon) → ASR timings →
   re-invoke with `narration_wav` + `transcript_json`.
3. On `status=complete` → copy MP4 + narration MP3 to
   `biddeed-campaign-assets/signal-preview/`, commit, push (Ariel-approved
   finals only, per `AGENT.md`).
4. Optional checkpointing: pass a checkpointer to `build_signal_graph()`
   and `interrupt_before=["await_narration"]` so the voice handoff
   survives restarts.

## Rooftop pin policy (accuracy)

Resolution order: manual `PIN_OVERRIDES` → Brevard County 911 Address
Points → Esri PointAddress → Radar lat/lon → Census → Nominatim.
Census is deliberately late (street interpolation landed in the road on
202 Forest Hill Dr / 1325 Giralda Cir NW). Every run writes
`work/manifest.json` with the pin source per case — eyeball aerials
before publishing; add overrides after visual confirmation.
Future upgrade: BCPAO EagleView oblique (needs 7-digit account #).

## Invite / access

- Public (anyone with the link): `biddeed-signal-agent`,
  `biddeed-campaign-assets`.
- Private: `brevard-bidder-scraper` — invite collaborators in
  Settings → Collaborators (they see `src/signal_agent/` +
  `agents/signal_video/`). Do not make it public: it tracks credential
  workflows and `.secrets.baseline`.
