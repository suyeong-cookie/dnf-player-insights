from datetime import datetime, timedelta

from dnfi.collect.timeline import fetch_events, fetch_history
from dnfi.timeutil import KST
from tests.fakes import load_fixture

END = datetime(2026, 12, 3, 14, 20, tzinfo=KST)


class PagedFake:
    def __init__(self, pages):
        self.pages = pages
        self.params = []

    def get(self, path, params=None, *, stage="misc"):
        self.params.append(params)
        i = len(self.params) - 1
        rows, nxt = self.pages[min(i, len(self.pages) - 1)]
        return {"timeline": {"date": {}, "next": nxt, "rows": rows}}


def row(code, at, rarity=None):
    return {"code": code, "name": "x", "date": at, "data": {"itemRarity": rarity} if rarity else {}}


def test_fetch_events_follows_next():
    c = PagedFake([([row(201, "2026-12-01 10:00")], "tok"), ([row(505, "2026-11-30 09:00", "에픽")], None)])
    ev = fetch_events(c, "cain", "cid", END - timedelta(days=90), END, stage="t")
    assert ev == [{"code": 201, "at": "2026-12-01 10:00", "rarity": None},
                  {"code": 505, "at": "2026-11-30 09:00", "rarity": "에픽"}]
    assert c.params[0] == {"startDate": "20260904T1420", "endDate": "20261203T1420", "limit": 100}
    assert c.params[1] == {"next": "tok"}


def test_fetch_history_windows_ok():
    c = PagedFake([([], None)])
    fetch_history(c, "cain", "cid", END, days=365, stage="t")
    assert len(c.params) == 5
    spans = [(datetime.strptime(p["startDate"], "%Y%m%dT%H%M"), datetime.strptime(p["endDate"], "%Y%m%dT%H%M"))
             for p in c.params]
    assert all(e - s <= timedelta(days=90) for s, e in spans)
    assert all(spans[i + 1][1] < spans[i][0] for i in range(len(spans) - 1))  # 구간이 겹치지 않음


def test_fetch_events_from_fixture():
    t = load_fixture("timeline_dense.json")
    c = PagedFake([(t["timeline"]["rows"], None)])
    ev = fetch_events(c, "cain", "cid", END - timedelta(days=90), END, stage="t")
    assert len(ev) == 30
    assert all(isinstance(e["code"], int) for e in ev)
    assert any(e["rarity"] for e in ev)
