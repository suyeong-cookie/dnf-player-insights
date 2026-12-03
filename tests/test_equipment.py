import httpx
import pandas as pd
import pytest

from dnfi.client import NeopleClient
from dnfi.collect.equipment import fetch_equipment, parse_equipment
from tests.fakes import load_fixture


def test_parse_equipment_fixture():
    p = parse_equipment(load_fixture("equipment.json"))
    assert p["reinforce_mean"] == pytest.approx(169 / 12)  # 칭호 빼고 12칸: 15 + 14×11
    assert p["amp_share"] == 1.0
    assert p["high_rarity_share"] == 1.0
    assert p["rarity_counts"] == {"태초": 7, "에픽": 5}
    assert p["set_name"] == "영원히 이어지는 황금향 세트"


def test_parse_equipment_empty():
    p = parse_equipment({"equipment": []})
    assert p == {"reinforce_mean": 0.0, "amp_share": 0.0, "high_rarity_share": 0.0,
                 "rarity_counts": {}, "set_name": None}


def test_fetch_equipment_drops_ids_and_skips_missing():
    eq = load_fixture("equipment.json")

    def handler(request):
        if "gone" in request.url.path:
            return httpx.Response(404, json={"error": {"status": 404, "code": "DNF001", "message": "NOT_FOUND_CHARACTER"}})
        return httpx.Response(200, json=eq)

    c = NeopleClient("K", rate_per_sec=1e9, transport=httpx.MockTransport(handler), sleep=lambda s: None)
    sample = pd.DataFrame({"server_id": ["cain", "cain"], "character_id": ["a" * 32, "gone"],
                           "unit_key": ["u:1", "u:1"], "role": ["dealer", "dealer"], "segment": ["top", "top"]})
    out = fetch_equipment(c, sample, workers=2)
    assert len(out) == 1
    assert "character_id" not in out.columns and "character_name" not in out.columns
    assert out.attrs["skipped"] == 1
    assert out.iloc[0]["unit_key"] == "u:1" and out.iloc[0]["segment"] == "top"
