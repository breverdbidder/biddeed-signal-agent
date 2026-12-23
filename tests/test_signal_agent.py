"""Offline unit tests: no network, no Chrome, no ffmpeg required."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from signal_agent import script
from signal_agent.radar_client import load_properties, load_properties_from_file
from signal_agent.models import RadarProperty


def test_spell_money():
    assert script.spell_money(178891.42) == (
        "one hundred seventy-eight thousand eight hundred ninety-one dollars and forty-two cents")
    assert script.spell_money(21186.64).endswith("dollars and sixty-four cents")
    assert script.spell_money(18062.69).endswith("dollars and sixty-nine cents")
    assert script.spell_money(1) == "one dollar"


def test_spell_case_number():
    assert script.spell_case_number("260422") == "two six zero four two two"


def test_spell_address():
    assert script.spell_address("5325 Creekwood Drive") == \
        "five thousand three hundred twenty-five Creekwood Drive"
    assert script.spell_address("202 Forest Hill Drive").startswith("two hundred two")


def test_load_properties_defaults_diligence():
    props = load_properties([{
        "case_number": "999", "property_address": "1 Test St", "city": "Cocoa",
        "sale_type": "tax_deed", "opening_bid": 100.0,
    }])
    assert props[0].diligence_title == "Title & condition"
    assert props[0].full_address.startswith("1 Test St, Cocoa")


def test_build_narration_segments():
    props = load_properties_from_file(
        Path(__file__).resolve().parents[1] / "examples" / "brevard_2027-01-14.json")
    turns = script.build_narration(props, "Brevard", "2027-01-14", "9:00 AM ET", "2026-12-22")
    assert [t["segment"] for t in turns] == [0, 1, 2, 3, 4]
    assert "178,891" not in turns[1]["text"]  # spoken form only, no digits/commas
    assert "one hundred seventy-eight thousand" in turns[1]["text"]
    assert "verify with the Clerk" in turns[-1]["text"]


def test_property_card_escapes_and_aerial():
    from signal_agent import cards
    html = cards.property_card(1, 3, "260422", "5325 Creekwood Drive", "Melbourne",
                               "$178,891.42", "Flood & HOA restrictions",
                               "Verify flood zone.", "DEC 22, 2026",
                               aerial_uri="file:///tmp/a.jpg")
    assert "5325 Creekwood Drive" in html
    assert "AERIAL VIEW" in html
    assert "Verify with Clerk before bidding" in html


if __name__ == "__main__":
    test_spell_money()
    test_spell_case_number()
    test_spell_address()
    test_load_properties_defaults_diligence()
    test_build_narration_segments()
    test_property_card_escapes_and_aerial()
    print("all tests passed")
