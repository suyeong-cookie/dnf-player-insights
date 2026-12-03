from datetime import date, timedelta

import pandas as pd

from dnfi.analysis.journey import find_returns, load_updates, rest_return

AS_OF = date(2026, 12, 3)
KW = dict(gap_days=30, sensitivity=(14, 60), min_active_days=20, seed=7, updates=[], min_n=1)


def days_events(pid, days, code=201, rarity=None):
    return [(pid, code, f"{d.isoformat()} 12:00", rarity) for d in days]


def ev(rows):
    return pd.DataFrame(rows, columns=["pid", "code", "at", "rarity"])


def steady(pid, start, n, step=2, code=201):
    return days_events(pid, [start + timedelta(days=i * step) for i in range(n)], code)


def test_find_returns_threshold_inclusive():
    d = date(2026, 1, 1)
    assert find_returns([d, d + timedelta(days=30), d + timedelta(days=31)], 30) == [d + timedelta(days=30)]
    assert find_returns([d, d + timedelta(days=29)], 30) == []


def test_low_activity_excluded():
    rows = steady(1, AS_OF - timedelta(days=200), 25) + steady(2, AS_OF - timedelta(days=100), 19)
    out = rest_return(ev(rows), AS_OF, pids=[1, 2, 3], **KW)
    assert out["eligible"] == 1 and out["excluded_low_activity"] == 2  # 19일, 0건


def test_after_return_truncated_window():
    start = AS_OF - timedelta(days=200)
    rows = steady(1, start, 25)  # ~ start+48 까지
    rows += days_events(1, [AS_OF - timedelta(days=10), AS_OF - timedelta(days=8)], code=209)
    out = rest_return(ev(rows), AS_OF, pids=[1], **KW)
    ar = {(a["window"], a["group"]): a for a in out["after_return"]}
    assert ar[(7, "복귀")]["n"] == 1
    assert ar[(7, "복귀")]["raid_legion_mean"] == 2.0  # 복귀일과 이틀 뒤 레기온
    assert ar[(30, "복귀")]["n"] == 0


def test_sensitivity_counts_monotonic():
    start = AS_OF - timedelta(days=300)
    rows = steady(1, start, 20)
    for gap in (15, 35, 70):
        last = date.fromisoformat(rows[-1][2][:10])
        rows += steady(1, last + timedelta(days=gap), 3)
    out = rest_return(ev(rows), AS_OF, pids=[1], **KW)
    r = out["returns"]
    assert r["14"] == 3 and r["30"] == 2 and r["60"] == 1


def test_baseline_seeded():
    rows = steady(1, AS_OF - timedelta(days=200), 60, step=3) + steady(2, AS_OF - timedelta(days=150), 40)
    a = rest_return(ev(rows), AS_OF, pids=[1, 2], **KW)
    b = rest_return(ev(rows), AS_OF, pids=[1, 2], **KW)
    assert a["after_return"] == b["after_return"]
    base = next(x for x in a["after_return"] if x["window"] == 30 and x["group"] == "계속 활동")
    assert base["n"] == 2


def test_status_and_weighted_share():
    rows = steady(1, AS_OF - timedelta(days=60), 30)              # 최근까지 활동, 복귀 없음
    rows += steady(2, AS_OF - timedelta(days=300), 25)            # 최근 30일 기록 없음
    rows += days_events(2, [AS_OF - timedelta(days=100)])          # 복귀 1번
    sample_w = pd.DataFrame({"pid": [1, 2], "weight": [1.0, 3.0]})
    out = rest_return(ev(rows), AS_OF, pids=[1, 2], weights=sample_w, **KW)
    assert out["returning_share"] == 0.75
    assert out["status"] == {"active_30d_share": 0.25, "no_record_30d_share": 0.75}
    wk = {w["week_start"]: w["returns_per_1000"] for w in out["weekly_returns"]}
    assert sum(wk.values()) == 750.0


def test_load_updates(tmp_path):
    assert load_updates(tmp_path / "없음.yaml") == []
    p = tmp_path / "u.yaml"
    p.write_text("- date: 2026-03-25\n  name: 시즌 11\n  source: https://example.com/1\n", encoding="utf-8")
    assert load_updates(p) == [{"date": "2026-03-25", "name": "시즌 11", "source": "https://example.com/1"}]


def test_weekly_starts_after_gap_can_be_observed():
    # 기간 시작 뒤 gap_days 가 지나야 '공백 뒤 복귀'가 생길 수 있다. 그 전 주는 0 이 아니라 측정 불가라 뺀다.
    rows = steady(1, AS_OF - timedelta(days=300), 25)
    out = rest_return(ev(rows), AS_OF, pids=[1], **KW)
    first = date.fromisoformat(out["weekly_returns"][0]["week_start"])
    earliest = AS_OF - timedelta(days=365) + timedelta(days=1 + 30)
    assert first >= earliest and first - earliest < timedelta(days=7)
    assert first.weekday() == 0
