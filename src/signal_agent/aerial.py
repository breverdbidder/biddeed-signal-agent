"""Bird's-eye aerials from Esri World Imagery tiles.

Stitches a 3x3 tile mosaic at zoom 19 (~0.26 m/px at Florida latitudes),
crops a centered window on the resolved pin, and draws a pin marker so a
human reviewer can confirm the crop is on the right rooftop before render.
Attribution: Esri World Imagery — see README (cite on publish).
"""
from __future__ import annotations

import io
import math
import time
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw

TILE_URL = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"
UA = {"User-Agent": "biddeed-signal-agent/0.1 (aerial fetch)"}


def _latlon_to_tile_xy(lat: float, lon: float, z: int) -> tuple[float, float]:
    n = 2 ** z
    x = (lon + 180.0) / 360.0 * n
    latr = math.radians(lat)
    y = (1.0 - math.log(math.tan(latr) + 1 / math.cos(latr)) / math.pi) / 2.0 * n
    return x, y


def _fetch_tile(z: int, x: int, y: int) -> Image.Image:
    url = TILE_URL.format(z=z, x=x, y=y)
    req = urllib.request.Request(url, headers=UA)
    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return Image.open(io.BytesIO(resp.read())).convert("RGB")
        except Exception as exc:
            last_exc = exc
            time.sleep(1.5 * (attempt + 1))
    raise last_exc  # type: ignore[misc]


def fetch_aerial(lat: float, lon: float, out_path: str | Path,
                 zoom: int = 19, crop_px: int = 512,
                 draw_pin: bool = True) -> Path:
    """Download, stitch and crop an aerial centered on (lat, lon)."""
    fx, fy = _latlon_to_tile_xy(lat, lon, zoom)
    cx, cy = int(fx), int(fy)
    canvas = Image.new("RGB", (768, 768))
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            canvas.paste(_fetch_tile(zoom, cx + dx, cy + dy),
                         ((dx + 1) * 256, (dy + 1) * 256))
    px = int((fx - (cx - 1)) * 256)
    py = int((fy - (cy - 1)) * 256)
    x0 = max(0, min(768 - crop_px, px - crop_px // 2))
    y0 = max(0, min(768 - crop_px, py - crop_px // 2))
    crop = canvas.crop((x0, y0, x0 + crop_px, y0 + crop_px))
    if draw_pin:
        d = ImageDraw.Draw(crop)
        ccx, ccy = px - x0, py - y0
        r = 26
        d.ellipse([ccx - r, ccy - r, ccx + r, ccy + r], outline=(255, 180, 0), width=4)
        d.line([ccx - 40, ccy, ccx + 40, ccy], fill=(255, 180, 0), width=3)
        d.line([ccx, ccy - 40, ccx, ccy + 40], fill=(255, 180, 0), width=3)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    crop.save(out, quality=92)
    return out


def fetch_property_aerial(lat: float, lon: float, out_path: str | Path) -> Path:
    """Alias with the domain name used by the pipeline."""
    return fetch_aerial(lat, lon, out_path)
