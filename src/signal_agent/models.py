"""Data models shared across the SIGNAL pipeline.

A ``RadarProperty`` is one row from BidDeed.ai Auction Radar
(``multi_county_auctions`` via ``GET /api/auctions`` in breverdbidder/biddeed-web).
Only fields the video actually renders are required; everything else is
optional and degrades gracefully (unknown renders as omitted, never invented).
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class RadarProperty:
    # --- identity (required to render a card) ---
    case_number: str
    address: str
    city: str
    # --- auction facts ---
    opening_bid: float | None = None
    auction_date: str | None = None  # YYYY-MM-DD
    auction_time: str | None = None
    county: str = "Brevard County"
    state: str = "FL"
    zip_code: str | None = None
    sale_type: str | None = None  # foreclosure | tax_deed
    # --- parcel / location ---
    parcel_id: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    # --- diligence flag shown on the card ---
    diligence_title: str | None = None
    diligence_detail: str | None = None
    # --- passthrough ---
    source_url: str | None = None
    raw: dict = field(default_factory=dict)

    @property
    def label(self) -> str:
        return f"Case {self.case_number} — {self.address}, {self.city}"

    @property
    def full_address(self) -> str:
        parts = [self.address, self.city, self.state]
        if self.zip_code:
            parts.append(self.zip_code)
        return ", ".join(parts)


@dataclass
class VideoPlan:
    """One rendered video: ordered segments + narration script."""
    title: str
    county: str
    auction_date_label: str  # e.g. "JAN 14, 2027"
    auction_time_label: str  # e.g. "9:00 AM ET"
    snapshot_label: str  # e.g. "DEC 22, 2026"
    properties: list[RadarProperty]
    narration_turns: list[dict]  # [{"text": ..., "segment": int}, ...]
    music_path: str | None = None
    output_path: str = "signal_preview.mp4"
