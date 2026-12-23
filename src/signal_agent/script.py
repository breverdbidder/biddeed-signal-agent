"""Build the spoken narration script from Radar properties.

Numbers, case numbers and money are spelled out the way a voice should read
them (the TTS contract: ``turns[].text`` is read verbatim). Each turn is
bound to a video segment so cards can be retimed to the voice.
"""
from __future__ import annotations

import re
from datetime import datetime

from .models import RadarProperty

_SMALL = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight",
          "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen",
          "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy",
         "eighty", "ninety"]


def spell_int(n: int) -> str:
    if n < 20:
        return _SMALL[n]
    if n < 100:
        return _TENS[n // 10] + (("-" + _SMALL[n % 10]) if n % 10 else "")
    if n < 1000:
        return _SMALL[n // 100] + " hundred" + ((" " + spell_int(n % 100)) if n % 100 else "")
    if n < 1_000_000:
        return spell_int(n // 1000) + " thousand" + ((" " + spell_int(n % 1000)) if n % 1000 else "")
    return spell_int(n // 1_000_000) + " million" + ((" " + spell_int(n % 1_000_000)) if n % 1_000_000 else "")


def spell_case_number(case: str) -> str:
    digits = re.sub(r"\D", "", case or "")
    if not digits:
        return case
    return " ".join(spell_int(int(ch)) if False else _SMALL[int(ch)] for ch in digits)


def spell_money(amount: float) -> str:
    dollars = int(amount)
    cents = round((amount - dollars) * 100)
    text = spell_int(dollars) + (" dollar" if dollars == 1 else " dollars")
    if cents:
        text += f" and {spell_int(cents)} cents"
    return text


def spell_address(address: str) -> str:
    """'5325 Creekwood Drive' -> 'fifty-three twenty-five Creekwood Drive'."""
    parts = address.split()
    if parts and parts[0].isdigit():
        parts[0] = spell_int(int(parts[0]))
    return " ".join(parts)


def _date_long(iso_date: str | None) -> str:
    try:
        return datetime.strptime(iso_date, "%Y-%m-%d").strftime("%B %d, %Y").replace(" 0", " ")
    except Exception:
        return iso_date or ""


def _date_label(iso_date: str | None) -> str:
    try:
        return datetime.strptime(iso_date, "%Y-%m-%d").strftime("%b %d, %Y").upper().replace(" 0", " ")
    except Exception:
        return (iso_date or "").upper()


def build_narration(properties: list[RadarProperty], county: str,
                    auction_date: str | None, auction_time_label: str,
                    snapshot_date: str) -> list[dict]:
    """Return turns: [{"text": spoken text, "segment": segment_index}, ...].

    Segment 0 = cover, 1..N = one per property, N+1 = closing card.
    """
    n = len(properties)
    homes = "home" if n == 1 else "homes"
    turns: list[dict] = [{
        "segment": 0,
        "text": (
            f"This is BidDeed Signal Media Prototype zero zero one. It is a short vertical "
            f"preview for a {county}, Florida tax deed auction scheduled for "
            f"{_date_long(auction_date)}, at {auction_time_label}. "
            f"The snapshot date on screen is {_date_long(snapshot_date)}. "
            f"The first card introduces {spell_int(n)} {homes} in one auction. "
            f"Each property card shows a real aerial view of the home."
        ),
    }]
    for i, p in enumerate(properties, start=1):
        bid = f" of {spell_money(p.opening_bid)}." if p.opening_bid is not None else "."
        turns.append({
            "segment": i,
            "text": (
                f"Card {spell_int(i + 1)} is case {spell_case_number(p.case_number)}, "
                f"{spell_address(p.address)} in {p.city}, with a published opening bid{bid} "
                f"The diligence flag is {(p.diligence_title or '').lower()}. "
                f"{p.diligence_detail or 'Verify title, condition and costs.'}"
            ),
        })
    turns.append({
        "segment": n + 1,
        "text": (
            "The closing card says: Know the deal. Know the risk. "
            "Discover the scheduled auction. Investigate title, condition, and comps. "
            "Decide by verifying costs and your bid ceiling. The footer is important: "
            "opening bids may change, they are not sale prices, the maximum bid is withheld, "
            "and you must verify with the Clerk before bidding. "
            "Aerial images show the property location; verify details with the Clerk and Property Appraiser."
        ),
    })
    return turns


def date_label(iso_date: str | None) -> str:
    return _date_label(iso_date)


def snapshot_label(snapshot_date: str) -> str:
    return _date_label(snapshot_date)
