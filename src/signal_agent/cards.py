"""Render SIGNAL cards (720x1280) as HTML, screenshotted via headless Chrome.

Design matches BidDeed_SIGNAL_Media_Prototype_001: deep navy, amber accents,
BidDeed.AI / ZoneWise.AI header, PREVIEW / 001, auction snapshot footer.
The illustrative schematic is replaced by the real property aerial
(``aerial_uri``); when no aerial is available the card falls back to a
schematic placeholder panel so the pipeline never hard-fails.
"""
from __future__ import annotations

import html
import shutil
import subprocess
from pathlib import Path

W, H = 720, 1280

CSS = """
* { margin:0; padding:0; box-sizing:border-box; }
body { width:720px; height:1280px; overflow:hidden;
  font-family: 'Helvetica Neue', Arial, sans-serif; color:#eef2f8;
  background: radial-gradient(1200px 800px at 50% 0%, #12325e 0%, #0a1e3d 45%, #07162e 100%); }
.wrap { padding:44px 44px 36px; display:flex; flex-direction:column; height:100%; }
.top { display:flex; justify-content:space-between; align-items:baseline; }
.brand { font-size:25px; font-weight:700; letter-spacing:.2px; }
.preview { font-size:19px; color:#9fb4d8; letter-spacing:2px; }
.sub { color:#f5a623; font-size:19px; font-weight:700; letter-spacing:3px; margin-top:6px; }
.rule { display:flex; gap:10px; margin:18px 0 30px; }
.rule span { height:4px; width:44px; background:#f5a623; border-radius:2px; }
.rule span.off { background:#33507e; }
.kicker { color:#f5a623; font-size:21px; font-weight:700; letter-spacing:2.5px; }
.headline { font-size:62px; font-weight:800; line-height:1.08; margin-top:14px; }
.city { font-size:30px; color:#a9bedd; margin-top:10px; }
.media { margin-top:34px; border-radius:18px; overflow:hidden; border:1px solid #2b4a7a;
  background:#0d2a52; height:430px; }
.media img { width:100%; height:100%; object-fit:cover; display:block; }
.media .schematic { height:100%; display:flex; align-items:center; justify-content:center;
  color:#7fa3d9; font-size:22px; letter-spacing:2px; text-align:center; padding:0 40px; }
.caption { font-size:17px; color:#8fa8cc; letter-spacing:1.5px; margin-top:12px; text-align:center; }
.label { font-size:19px; color:#9fb4d8; letter-spacing:2.5px; margin-top:36px; }
.bid { font-size:64px; font-weight:800; margin-top:8px; }
.diligence { margin-top:30px; border:1px solid #2b4a7a; border-radius:16px; padding:24px 28px;
  background:rgba(10,30,61,.65); }
.diligence .t { color:#f5a623; font-size:18px; font-weight:700; letter-spacing:2px; }
.diligence .h { font-size:31px; font-weight:700; margin-top:8px; }
.diligence .d { font-size:23px; color:#b7c9e4; margin-top:8px; line-height:1.35; }
.footer { margin-top:auto; font-size:19px; color:#8fa8cc; line-height:1.45; }
.footer b { color:#c7d6ee; letter-spacing:1px; }
.schedule { margin-top:26px; border:1px solid #2b4a7a; border-radius:16px; padding:22px 28px;
  background:rgba(10,30,61,.65); }
.schedule .t { color:#f5a623; font-size:18px; font-weight:700; letter-spacing:2px; }
.schedule .when { font-size:40px; font-weight:800; margin-top:6px; }
.steps { margin-top:30px; display:flex; flex-direction:column; gap:16px; }
.step { display:flex; gap:22px; align-items:center; border:1px solid #2b4a7a; border-radius:16px;
  padding:22px 26px; background:rgba(10,30,61,.65); }
.step .n { color:#f5a623; font-size:30px; font-weight:800; }
.step .h { font-size:24px; font-weight:700; letter-spacing:1.5px; }
.step .d { font-size:22px; color:#b7c9e4; margin-top:4px; }
.cta { margin-top:30px; background:#f5a623; color:#10233f; border-radius:16px;
  padding:26px; text-align:center; }
.cta .s { font-size:23px; font-weight:600; }
.cta .b { font-size:44px; font-weight:800; margin-top:4px; }
"""

FOOTER = """<div class="footer"><b>AUCTION SNAPSHOT / {snapshot}</b><br>
Opening bids may change; not sale prices.<br>Max Bid withheld &bull; Verify with Clerk before bidding.</div>"""


def _header(active_dashes: int) -> str:
    dashes = "".join(f'<span class="{"off" if i >= active_dashes else ""}"></span>' for i in range(12))
    return f"""<div class="top"><div class="brand">BidDeed.AI / ZoneWise.AI</div>
<div class="preview">PREVIEW / 001</div></div>
<div class="sub">SIGNALS PROPERTY INTELLIGENCE</div><div class="rule">{dashes}</div>"""


def cover_card(county: str, n_homes: int, date_label: str, time_label: str,
               snapshot_label: str, aerial_uri: str | None = None) -> str:
    media = (f'<img src="{aerial_uri}" alt="">' if aerial_uri else
             '<div class="schematic">ILLUSTRATIVE SCHEMATIC</div>')
    caption = "AERIAL VIEW" if aerial_uri else "ILLUSTRATIVE SCHEMATIC"
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>
<div class="wrap">{_header(1)}
<div class="kicker">TAX DEED AUCTION</div>
<div class="headline">{n_homes} homes.<br>One auction.</div>
<div class="city">{html.escape(county)}, FL</div>
<div class="media">{media}</div><div class="caption">{caption}</div>
<div class="schedule"><div class="t">SCHEDULED</div><div class="when">{html.escape(date_label)}</div>
<div class="city" style="font-size:23px;margin-top:4px;">{html.escape(time_label)}</div></div>
{FOOTER.format(snapshot=html.escape(snapshot_label))}</div></body></html>"""


def property_card(index: int, total: int, case_number: str, address: str, city: str,
                  opening_bid_label: str, diligence_title: str, diligence_detail: str,
                  snapshot_label: str, aerial_uri: str | None = None) -> str:
    media = (f'<img src="{aerial_uri}" alt="">' if aerial_uri else
             '<div class="schematic">ILLUSTRATIVE SCHEMATIC</div>')
    caption = ("AERIAL VIEW &bull; NOT TO SCALE" if aerial_uri else
               "ILLUSTRATIVE SCHEMATIC &bull; NOT PROPERTY PHOTO")
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>
<div class="wrap">{_header(2 + index)}
<div class="kicker">CASE {html.escape(case_number)} / {index:02d} OF {total:02d}</div>
<div class="headline" style="font-size:54px;">{html.escape(address)}</div>
<div class="city">{html.escape(city)}, FL</div>
<div class="media">{media}</div><div class="caption">{caption}</div>
<div class="label">PUBLISHED OPENING BID</div><div class="bid">{html.escape(opening_bid_label)}</div>
<div class="diligence"><div class="t">DUE DILIGENCE FIRST</div>
<div class="h">{html.escape(diligence_title)}</div><div class="d">{html.escape(diligence_detail)}</div></div>
{FOOTER.format(snapshot=html.escape(snapshot_label))}</div></body></html>"""


def closing_card(snapshot_label: str) -> str:
    steps = "".join(
        f'<div class="step"><div class="n">{n:02d}</div><div><div class="h">{h}</div><div class="d">{d}</div></div></div>'
        for n, h, d in [(1, "DISCOVER", "Find the scheduled auction"),
                        (2, "INVESTIGATE", "Check title, condition and comps"),
                        (3, "DECIDE", "Verify costs and your bid ceiling")])
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>{CSS}</style></head><body>
<div class="wrap">{_header(12)}
<div class="kicker">BEFORE YOU BID</div>
<div class="headline">Know the deal.<br>Know the risk.</div>
<div class="steps">{steps}</div>
<div class="cta"><div class="s">Foreclosure + tax deed intelligence</div><div class="b">biddeed.ai</div></div>
{FOOTER.format(snapshot=html.escape(snapshot_label))}</div></body></html>"""


def render_png(html_text: str, out_path: str | Path, chrome: str | None = None) -> Path:
    """Screenshot one card HTML to a 720x1280 PNG with headless Chrome."""
    chrome = chrome or shutil.which("google-chrome") or shutil.which("chromium") \
        or shutil.which("chromium-browser") or "google-chrome"
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp_html = out.with_suffix(".html")
    tmp_html.write_text(html_text)
    uri = tmp_html.resolve().as_uri()
    cmd = [chrome, "--headless=new", "--disable-gpu", "--no-sandbox",
           f"--screenshot={out}", f"--window-size={W},{H}",
           "--hide-scrollbars", uri]
    subprocess.run(cmd, check=True, capture_output=True, timeout=60)
    tmp_html.unlink(missing_ok=True)
    return out
