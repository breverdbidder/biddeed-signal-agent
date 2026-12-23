# biddeed-signal-agent

Daily **Auction Radar → SIGNAL video** agent for BidDeed.ai. Takes upcoming
auctions from BidDeed.ai Auction Radar (`GET /api/auctions`, backed by
`multi_county_auctions` in `breverdbidder/biddeed-web`) and renders the
SIGNAL Media Prototype format: a vertical (720×1280) preview with a cover
card, one card per property featuring a **real bird's-eye aerial** of the
home, and a "Know the deal. Know the risk." close — voiced with narration
over the campaign music bed.

Prototype reference: `breverdbidder/biddeed-campaign-assets/signal-preview/`
(Prototype 001: Brevard County tax deed auction, Jan 14, 2027).

## How it works

```
Radar API ──> properties ──> rooftop pin (county/Census/Esri/Radar)
                                │
                                ├─> Esri World Imagery aerial crop (+pin check)
                                ├─> HTML cards (720×1280) ──> headless Chrome PNGs
                                ├─> narration script (spoken-form numbers)
                                │        └─> TTS voice (agent step) + ASR timings
                                └─> ffmpeg: Ken Burns aerial push-ins,
                                    retime cards to voice, mix over music,
                                    loudnorm −16 LUFS ──> narrated MP4
```

## Quick start

```bash
pip install -r requirements.txt
# system deps: ffmpeg/ffprobe, google-chrome (headless screenshots)

# 1) Cards + aerials + narration script (offline example data)
PYTHONPATH=src python -m signal_agent.cli \
  --input examples/brevard_2027-01-14.json --work-dir work

# 2) Voice narration_script.json with TTS, transcribe it for timings, then:
PYTHONPATH=src python -m signal_agent.cli \
  --input examples/brevard_2027-01-14.json \
  --narration-wav narration.wav --transcript-json narration.json \
  --music-wav music.wav --out BidDeed_SIGNAL_Preview_narrated.mp4

# Live Radar instead of the example file:
PYTHONPATH=src python -m signal_agent.cli --county Brevard --sale-type tax_deed --limit 3
```

Tests (offline): `python tests/test_signal_agent.py`

## LangGraph orchestration

The pipeline is also a LangGraph `StateGraph`
(`src/signal_agent/langgraph_graph.py`) — the same code ships inside
`breverdbidder/brevard-bidder-scraper` under `src/signal_agent/` +
`agents/signal_video/` for that repo's tax-deed orchestration:

```python
from signal_agent.langgraph_graph import build_signal_graph, initial_state

graph = build_signal_graph()
result = graph.invoke(initial_state(
    input_path="examples/brevard_2027-01-14.json",
    work_dir="work", music_wav="music.wav", output_path="out.mp4"))
# result["status"] == "awaiting_narration" -> voice narration_script.json
# with TTS, ASR timings, re-invoke with narration_wav + transcript_json.
# result["status"] == "complete"
```

Install with `pip install langgraph` (the CLI above needs no LangGraph).

## Layout

| path | purpose |
|---|---|
| `src/signal_agent/radar_client.py` | Auction Radar API client + JSON loader |
| `src/signal_agent/geocode.py` | Rooftop pin resolution (Brevard 911 points → Census → Esri → Radar → OSM) |
| `src/signal_agent/aerial.py` | Esri World Imagery bird's-eye crops |
| `src/signal_agent/cards.py` | 720×1280 card templates (Prototype 001 design) |
| `src/signal_agent/script.py` | Spoken-form narration builder |
| `src/signal_agent/video.py` | Segment assembly, Ken Burns, audio mix |
| `src/signal_agent/cli.py` | End-to-end CLI |
| `src/signal_agent/langgraph_graph.py` | LangGraph StateGraph orchestration (fetch → pins/aerials → cards → script → voice handoff → assemble → verify) |
| `AGENT.md` | Agent playbook (fetch → pin → aerial → cards → voice → verify → publish) |
| `examples/` | Example Radar export (Brevard, Jan 14 2027) |

## Data sources & attribution

- Auctions: BidDeed.ai Auction Radar (`multi_county_auctions`).
- Aerials: Esri World Imagery (cite Esri on publish).
- Address points: Brevard County 911 / BCPAO GIS services.
- Imagery shows property location only; opening bids are published opening
  bids, not sale prices. Verify with the Clerk before bidding.
