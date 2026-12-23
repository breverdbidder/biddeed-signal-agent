"""Client for BidDeed.ai Auction Radar.

Source of truth: breverdbidder/biddeed-web
  - GET /api/auctions  (params: county, sale_type, case_number, address,
    from, to, upcoming, limit, offset, has_coords, order)
  - Backed by Supabase table ``multi_county_auctions``.

Usage:
    client = RadarClient(base_url="https://biddeed.ai")
    props = client.fetch_upcoming(county="Brevard", sale_type="tax_deed", limit=3)

A JSON file exported from Radar (or any list of dicts with the same keys)
can be used instead via ``RadarClient.from_json_file`` / ``load_properties`` —
handy for offline runs and tests.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request
from pathlib import Path

from .models import RadarProperty

# Diligence defaults keyed by sale_type; per-property flags override these.
DEFAULT_DILIGENCE = {
    "tax_deed": ("Title & condition", "Verify recorded liens and inspect condition."),
    "foreclosure": ("Title & judgment", "Verify liens, judgment and occupancy."),
}


def _to_property(row: dict) -> RadarProperty:
    sale_type = row.get("sale_type") or row.get("auction_type")
    default_title, default_detail = DEFAULT_DILIGENCE.get(
        sale_type or "", ("Due diligence first", "Verify title, condition and costs.")
    )
    return RadarProperty(
        case_number=str(row.get("case_number") or row.get("id") or ""),
        address=str(row.get("property_address") or row.get("address") or ""),
        city=str(row.get("city") or ""),
        opening_bid=row.get("opening_bid"),
        auction_date=row.get("auction_date"),
        auction_time=row.get("auction_time"),
        county=row.get("county") or "Brevard County",
        state=row.get("state") or "FL",
        zip_code=row.get("zip"),
        sale_type=sale_type,
        parcel_id=row.get("parcel_id"),
        latitude=row.get("latitude"),
        longitude=row.get("longitude"),
        diligence_title=row.get("diligence_title") or default_title,
        diligence_detail=row.get("diligence_detail") or default_detail,
        source_url=row.get("source_url") or row.get("auction_url"),
        raw=row,
    )


def load_properties(rows: list[dict]) -> list[RadarProperty]:
    return [_to_property(r) for r in rows if r]


def load_properties_from_file(path: str | Path) -> list[RadarProperty]:
    data = json.loads(Path(path).read_text())
    if isinstance(data, dict):
        data = data.get("auctions") or data.get("data") or data.get("rows") or []
    return load_properties(data)


class RadarClient:
    def __init__(self, base_url: str = "https://biddeed.ai", timeout: int = 30):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def fetch(self, **params) -> list[RadarProperty]:
        qs = {k: v for k, v in params.items() if v is not None}
        url = f"{self.base_url}/api/auctions?" + urllib.parse.urlencode(qs)
        req = urllib.request.Request(url, headers={"User-Agent": "biddeed-signal-agent/0.1"})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        rows = payload if isinstance(payload, list) else (
            payload.get("auctions") or payload.get("data") or payload.get("rows") or []
        )
        return load_properties(rows)

    def fetch_upcoming(self, county="Brevard", sale_type="tax_deed", limit=3, **kw):
        return self.fetch(county=county, sale_type=sale_type, upcoming="true",
                          limit=limit, order="auction_date", **kw)

    def fetch_by_cases(self, case_numbers: list[str]) -> list[RadarProperty]:
        out: list[RadarProperty] = []
        for case in case_numbers:
            out.extend(self.fetch(case_number=case, limit=1))
        return out
