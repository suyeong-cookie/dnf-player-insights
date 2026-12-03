from datetime import date

import pandas as pd

from dnfi.analysis.balance import build_balance
from dnfi.collect.jobs import JobUnit
from dnfi.privacy import assert_public_safe

UNITS = [JobUnit("ja", "직업가", "ga", "전직가", frozenset({"ga"})),
         JobUnit("jb", "직업나", "gb", "전직나", frozenset({"gb"}))]
A, B = UNITS[0].unit_key, UNITS[1].unit_key


def census():
    rows = []
    def add(unit, fame, i, role="dealer"):
        rows.append({"server_id": "cain", "character_id": f"{i:032x}", "character_name": f"캐릭{i}",
                     "level": 115, "unit_key": unit, "job_name": "x", "grow_name": "y", "fame": fame, "role": role})
    i = 0
    for f in range(991, 997): add(A, f, i); i += 1
    for f in range(997, 1001): add(B, f, i); i += 1
    lows = list(range(1, 91))
    for f in lows[:24]: add(A, f, i); i += 1
    for f in lows[24:]: add(B, f, i); i += 1
    return pd.DataFrame(rows)


def equip(unit, segment, n, reinforce, sets=None):
    return pd.DataFrame({"unit_key": unit, "role": "dealer", "segment": segment,
                         "reinforce_mean": [reinforce] * n, "amp_share": [0.5] * n,
                         "high_rarity_share": [1.0] * n, "rarity_counts": [{"에픽": 1}] * n,
                         "set_name": sets or [None] * n})


def test_top_share_index():
    out = build_balance(census(), equip(A, "top", 0, 0), UNITS, date(2026, 12, 3), min_n=20)
    job = {j["unit_key"]: j for j in out["jobs"]}
    assert job[A]["share"] == 0.3 and job[A]["top_share_index"] == 2.0
    assert job[B]["top_share_index"] == round(0.4 / 0.7, 4)
    assert job[A]["job_name"] == "직업가" and job[A]["grow_name"] == "전직가"
    assert out["population"] == {"total": 100, "dealer": 100, "buffer": 0}
    assert out["date"] == "2026-12-03"


def test_segments_gaps_and_sets():
    e = pd.concat([equip(A, "top", 20, 14.0, ["황금향"] * 15 + [None] * 5), equip(A, "mid", 20, 10.0)],
                  ignore_index=True)
    out = build_balance(census(), e, UNITS, date(2026, 12, 3), min_n=20)
    seg = {(s["unit_key"], s["segment"]): s for s in out["segments"]}
    assert seg[(A, "top")]["top_set"] == {"name": "황금향", "share": 0.75}
    assert seg[(A, "mid")]["top_set"] == {"name": "세트 없음", "share": 1.0}
    assert seg[(A, "mid")]["set_diversity"] == 0.0
    assert 0 < seg[(A, "top")]["set_diversity"] < 1
    g = out["gaps"]["reinforce_mean"]
    assert g[0]["unit_key"] == A and g[0]["diff"] == 4.0 and g[0]["top"] == 14.0 and g[0]["mid"] == 10.0


def test_insufficient_segment():
    e = pd.concat([equip(A, "top", 5, 14.0), equip(A, "mid", 20, 10.0)], ignore_index=True)
    out = build_balance(census(), e, UNITS, date(2026, 12, 3), min_n=20)
    seg = {(s["unit_key"], s["segment"]): s for s in out["segments"]}
    assert seg[(A, "top")]["insufficient"] is True
    assert seg[(A, "top")]["reinforce_mean"] is None
    assert out["gaps"]["reinforce_mean"] == []


def test_balance_is_public_safe():
    c = census()
    e = pd.concat([equip(A, "top", 20, 14.0), equip(A, "mid", 20, 10.0)], ignore_index=True)
    out = build_balance(c, e, UNITS, date(2026, 12, 3), min_n=20)
    assert_public_safe(out, known_ids=set(c.character_id), known_names=set(c.character_name))


def test_segment_medians_across_units():
    # 직업마다 상위·중위 값의 중앙값. 표본 부족 칸은 뺀다(가설 글이 손 계산 없이 인용할 수 있게).
    e = pd.concat([equip(A, "top", 20, 14.0), equip(B, "top", 20, 10.0),
                   equip(A, "mid", 20, 6.0), equip(B, "mid", 5, 1.0)], ignore_index=True)
    out = build_balance(census(), e, UNITS, date(2026, 12, 3), min_n=20)
    sm = out["segment_medians"]
    assert sm["top"]["reinforce_mean"] == 12.0 and sm["top"]["units"] == 2
    assert sm["mid"]["reinforce_mean"] == 6.0 and sm["mid"]["units"] == 1
    assert sm["top"]["high_rarity_share"] == 1.0 and sm["mid"]["amp_share"] == 0.5
