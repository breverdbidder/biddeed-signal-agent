"""Resolve an address to a rooftop-accurate pin for the aerial crop.

Why this exists: generic geocoders return parcel/street centroids, which can
land in the road or on the wrong lot (observed live on 202 Forest Hill Dr and
1325 Giralda Cir NW). Resolution order, best first:

1. Manual pin overrides (``PIN_OVERRIDES`` / config) — human-verified rooftop.
2. Brevard County 911 Address Points (official county situs points).
3. Esri World Geocoder locator (PointAddress rooftop points where available).
4. Radar latitude/longitude shipped with the auction row.
5. U.S. Census Bureau geocoder (address-range interpolation — street level,
   kept late because it lands in the road on curved streets; verified live
   on 202 Forest Hill Dr and 1325 Giralda Cir NW, Dec 23 2026).
6. Nominatim (OpenStreetMap) — last resort.

Every resolver returns ``(lat, lon, source)`` so the render manifest can
record exactly where each pin came from. County GIS is queried over REST;
if the county server is unreachable the chain simply falls through.
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request

from .models import RadarProperty

UA = {"User-Agent": "biddeed-signal-agent/0.1"}

# Brevard County 911 Address Points (official county service).
BREVARD_ADDRESS_POINTS = (
    "https://gis.brevardfl.gov/gissrv/rest/services/"
    "Emergency_Management/9_1_1_Emergency_Response_Layers/MapServer/0/query"
)
CENSUS_GEOCODER = "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress"
ESRI_LOCATOR = "https://geocode.arcgis.com/arcgis/rest/services/World/GeocodeServer/findAddressCandidates"
NOMINATIM = "https://nominatim.openstreetmap.org/search"

# Human-verified rooftop pins: "house number + street key" -> (lat, lon).
# Add entries after visually confirming the pin on the aerial (see README).
PIN_OVERRIDES: dict[str, tuple[float, float]] = {
    # Human-verified rooftop pins (checked against Esri aerial, Dec 23 2026).
    # Street-number parity determines side of road: even/odd sides differ per street.
    "5325 creekwood dr": (28.1963815, -80.6858116),      # east side, screened-pool home
    "202 forest hill dr": (28.403859519588, -80.747180162346),  # Esri PointAddress, verified on dark-roof home
    "1325 giralda cir nw": (28.02276, -80.71130),         # brown-roof home south of street (verify visually)
}


def _get_json(url: str, timeout: int = 25) -> dict | None:
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


def _street_key(address: str) -> str:
    words = address.lower().replace(".", " ").split()
    suffixes = {"drive": "dr", "circle": "cir", "street": "st", "road": "rd",
                "avenue": "ave", "lane": "ln", "court": "ct", "boulevard": "blvd"}
    words = [suffixes.get(w, w) for w in words]
    return " ".join(words)


def resolve_county_address_point(prop: RadarProperty) -> tuple[float, float, str] | None:
    """Query Brevard 911 Address Points by house number + street name."""
    parts = prop.address.split()
    if not parts:
        return None
    number = parts[0]
    street = " ".join(parts[1:]).upper().replace(".", "")
    street_core = street.split()[0] if street.split() else ""
    candidates = [
        f"UPPER(SITUS) LIKE '%{number} {street_core}%'",
        f"UPPER(ADDRESS) LIKE '%{number} {street_core}%'",
        f"ADDR_NUM = '{number}' AND UPPER(STREET) LIKE '%{street_core}%'",
    ]
    for where in candidates:
        params = {"where": where, "outFields": "*", "returnGeometry": "true",
                  "outSR": "4326", "f": "json", "resultRecordCount": "5"}
        data = _get_json(BREVARD_ADDRESS_POINTS + "?" + urllib.parse.urlencode(params))
        if not data or data.get("status") == "error":
            continue
        for feat in data.get("features", []):
            geom = feat.get("geometry") or {}
            x, y = geom.get("x"), geom.get("y")
            if x is not None and y is not None:
                return float(y), float(x), "brevard-county-911-address-point"
    return None


def resolve_census(prop: RadarProperty) -> tuple[float, float, str] | None:
    params = {"address": prop.full_address, "benchmark": "Public_AR_Current", "format": "json"}
    data = _get_json(CENSUS_GEOCODER + "?" + urllib.parse.urlencode(params))
    try:
        coords = data["result"]["addressMatches"][0]["coordinates"]
        return float(coords["y"]), float(coords["x"]), "us-census-geocoder"
    except Exception:
        return None


def resolve_esri(prop: RadarProperty) -> tuple[float, float, str] | None:
    params = {"f": "json", "singleLine": prop.full_address, "outFields": "Match_addr",
              "maxLocations": "1"}
    data = _get_json(ESRI_LOCATOR + "?" + urllib.parse.urlencode(params))
    try:
        loc = data["candidates"][0]["location"]
        return float(loc["y"]), float(loc["x"]), "esri-world-geocoder"
    except Exception:
        return None


def resolve_radar(prop: RadarProperty) -> tuple[float, float, str] | None:
    if prop.latitude is not None and prop.longitude is not None:
        return float(prop.latitude), float(prop.longitude), "radar-latlon"
    return None


def resolve_nominatim(prop: RadarProperty) -> tuple[float, float, str] | None:
    params = {"q": prop.full_address, "format": "json", "limit": "1"}
    data = _get_json(NOMINATIM + "?" + urllib.parse.urlencode(params))
    try:
        hit = data[0]
        return float(hit["lat"]), float(hit["lon"]), "nominatim"
    except Exception:
        return None


def resolve_pin(prop: RadarProperty,
                overrides: dict[str, tuple[float, float]] | None = None
                ) -> tuple[float, float, str]:
    """Best-effort rooftop pin. Raises LookupError if nothing resolves."""
    key = _street_key(prop.address)
    merged = {**PIN_OVERRIDES, **(overrides or {})}
    if key in merged:
        lat, lon = merged[key]
        return lat, lon, "manual-pin-override"
    for resolver in (resolve_county_address_point, resolve_esri,
                     resolve_radar, resolve_census, resolve_nominatim):
        hit = resolver(prop)
        if hit:
            return hit
    raise LookupError(f"Could not geocode {prop.full_address!r} with any resolver")
