from datetime import datetime

import pandas as pd
import pytest

from dnfi.analysis.journey import participation
from dnfi.timeutil import KST

AS_OF = datetime(2026, 12, 3, 14, 0, tzinfo=KST)


def sample(n, band=9, unit="u:1", role="dealer", start=0, weight=None):
    d = {"pid": list(range(start, start + n)), "unit_key": unit, "role": role, "band10": band}
    if weight is not None:
        d["weight"] = weight
    return pd.DataFrame(d)


def ev(rows):
    return pd.DataFrame(rows, columns=["pid", "code", "at", "rarity"])


def band(out, b, role=None):
    rows = out["by_role"][role] if role else out["bands"]
    return next(x for x in rows if x["band10"] == b)


def test_participation_rates():
    s = sample(10)
    e = ev([(i, 201, "2026-11-25 10:00", None) for i in range(4)] +
           [(4, 201, "2026-10-01 10:00", None),        # 30일 밖, 90일 안
            (5, 209, "2026-11-30 10:00", None),
            (6, 505, "2026-11-30 10:00", "태초"),
            (7, 505, "2026-11-30 10:00", "레어")])
    out = participation(s, e, AS_OF, min_n=5)
    b = band(out, 9)
    assert b["n"] == 10 and b["insufficient"] is False
    assert b["d90"] == {"any": 0.8, "legion": 0.1, "raid": 0.5, "high_item": 0.1}
    assert b["d30"] == {"any": 0.7, "legion": 0.1, "raid": 0.4, "high_item": 0.1}
    assert band(out, 9, "dealer")["d90"]["raid"] == 0.5


def test_participation_empty_timeline():
    out = participation(sample(10), ev([(0, 201, "2026-11-30 10:00", None)]), AS_OF, min_n=5)
    assert band(out, 9)["d90"]["any"] == 0.1


def test_participation_weighted():
    s = pd.concat([sample(10, unit="u:1", weight=1.0), sample(10, unit="u:2", start=10, weight=3.0)],
                  ignore_index=True)
    e = ev([(i, 201, "2026-11-30 10:00", None) for i in range(10)])  # u:1 전원 레이드
    out = participation(s, e, AS_OF, min_n=5)
    assert band(out, 9)["d90"]["raid"] == pytest.approx(0.25)  # 10×1 / (10×1 + 10×3)
    assert band(out, 9)["n"] == 20


def test_participation_insufficient():
    out = participation(sample(3), ev([]), AS_OF, min_n=5)
    b = band(out, 9)
    assert b["insufficient"] is True and b["d90"] is None
