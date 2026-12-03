"""4.1 성장 구간별 콘텐츠 참여율과 상위권 휴식·복귀."""
from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from dnfi.analysis.balance import HIGH_RARITY

RAID = frozenset({201, 210})
LEGION = frozenset({209})
ACQUIRE = frozenset(range(501, 522)) | frozenset(range(550, 558))
ENHANCE = frozenset(range(401, 500))
STEPS = ("any", "legion", "raid", "high_item")


def _flags(events: pd.DataFrame) -> pd.DataFrame:
    e = events
    return pd.DataFrame({
        "pid": e["pid"],
        "any": True,
        "legion": e["code"].isin(LEGION),
        "raid": e["code"].isin(RAID),
        "high_item": e["code"].isin(ACQUIRE) & e["rarity"].isin(HIGH_RARITY),
    }).groupby("pid").any()


def _rates(s: pd.DataFrame, flags: pd.DataFrame) -> dict:
    f = flags.reindex(s["pid"]).fillna(False).astype(bool).to_numpy()
    w = s["weight"].to_numpy(dtype=float)
    return {k: round(float((f[:, i] * w).sum() / w.sum()), 4) for i, k in enumerate(STEPS)}


def _bands(s: pd.DataFrame, windows: dict[str, pd.DataFrame], min_n: int) -> list[dict]:
    out = []
    for b in range(10):
        g = s[s["band10"] == b]
        n = int(len(g))
        rec = {"band10": b, "n": n, "insufficient": n < min_n}
        for name, flags in windows.items():
            rec[name] = None if rec["insufficient"] else _rates(g, flags)
        out.append(rec)
    return out


def participation(sample: pd.DataFrame, events: pd.DataFrame, as_of: datetime, min_n: int = 20) -> dict:
    s = sample.copy()
    if "weight" not in s.columns:
        s["weight"] = 1.0
    at = pd.to_datetime(events["at"]).dt.tz_localize(None) if len(events) else pd.Series([], dtype="datetime64[ns]")
    now = as_of.replace(tzinfo=None)
    windows = {}
    for days in (90, 30):
        ev = events[(at >= now - timedelta(days=days)).to_numpy()] if len(events) else events
        windows[f"d{days}"] = _flags(ev) if len(ev) else pd.DataFrame(columns=STEPS)
    return {
        "bands": _bands(s, windows, min_n),
        "by_role": {role: _bands(g, windows, min_n) for role, g in s.groupby("role", sort=True)},
    }
