"""4.1 성장 구간별 콘텐츠 참여율과 상위권 휴식·복귀."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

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


# ---- 4.1(나) 상위권 휴식·복귀 ----

def find_returns(days, gap_days: int) -> list:
    """정렬된 활동일에서 앞 활동일과 gap_days 이상 떨어진 날(복귀일)."""
    days = sorted(set(days))
    return [b for a, b in zip(days, days[1:]) if (b - a).days >= gap_days]


def load_updates(path) -> list[dict]:
    p = Path(path)
    if not p.exists():
        return []
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or []
    return [{"date": str(u["date"]), "name": str(u["name"]), "source": str(u["source"])} for u in data]


def _count(evs: list[tuple], start, end) -> dict:
    rl = hi = en = 0
    for d, code, rarity in evs:
        if start <= d < end:
            rl += code in RAID or code in LEGION
            hi += code in ACQUIRE and rarity in HIGH_RARITY
            en += code in ENHANCE
    return {"raid_legion": rl, "high_item": hi, "enhance": en}


def _wmean(items: list[tuple[float, dict]], key: str) -> float:
    tw = sum(w for w, _ in items)
    return round(sum(w * c[key] for w, c in items) / tw, 4)


def rest_return(events: pd.DataFrame, as_of, *, gap_days: int, sensitivity, min_active_days: int, seed: int,
                updates: list[dict], min_n: int, pids=None, weights: pd.DataFrame | None = None) -> dict:
    as_of = as_of.date() if isinstance(as_of, datetime) else as_of
    start = as_of - timedelta(days=365)
    by_pid: dict[int, list[tuple]] = defaultdict(list)
    if len(events):
        ds = pd.to_datetime(events["at"]).dt.date
        for pid, d, code, rarity in zip(events["pid"], ds, events["code"], events["rarity"]):
            if start < d <= as_of:
                by_pid[int(pid)].append((d, int(code), rarity))
    universe = sorted(set(int(p) for p in pids) if pids is not None else by_pid)
    wmap = dict(zip(weights["pid"].astype(int), weights["weight"].astype(float))) if weights is not None else {}
    w = lambda p: wmap.get(p, 1.0)

    days = {p: sorted({d for d, _, _ in by_pid.get(p, [])}) for p in universe}
    eligible = [p for p in universe if len(days[p]) >= min_active_days]
    W = sum(w(p) for p in eligible)
    gaps = sorted({gap_days, *sensitivity})
    rets = {g: {p: find_returns(days[p], g) for p in eligible} for g in gaps}
    main = rets[gap_days]

    rng = np.random.default_rng(seed)
    after = []
    base_day = {}
    for p in eligible:
        if not main[p]:
            cand = [d for d in days[p] if d + timedelta(days=30) <= as_of]
            if cand:
                base_day[p] = cand[int(rng.integers(len(cand)))]
    for window in (7, 30):
        groups = {
            "복귀": [(w(p), _count(by_pid[p], d, d + timedelta(days=window)))
                     for p in eligible for d in main[p] if d + timedelta(days=window) <= as_of],
            "계속 활동": [(w(p), _count(by_pid[p], d, d + timedelta(days=window))) for p, d in base_day.items()],
        }
        for name, items in groups.items():
            n = len(items)
            rec = {"window": window, "group": name, "n": n, "insufficient": n < min_n}
            for k in ("raid_legion", "high_item", "enhance"):
                rec[f"{k}_mean"] = None if rec["insufficient"] or not items else _wmean(items, k)
            after.append(rec)

    recent = as_of - timedelta(days=30)
    active30 = sum(w(p) for p in eligible if days[p] and days[p][-1] > recent)
    monday = lambda d: d - timedelta(days=d.weekday())
    weeks: dict[date, float] = {}
    # 가장 이른 복귀일은 start+1+gap_days. 그 전 주는 0 이 아니라 측정 불가라 넣지 않는다.
    first = start + timedelta(days=1 + gap_days)
    wk = monday(first) if first.weekday() == 0 else monday(first) + timedelta(days=7)
    while wk <= as_of:
        weeks[wk] = 0.0
        wk += timedelta(days=7)
    for p in eligible:
        for d in main[p]:
            if monday(d) in weeks:
                weeks[monday(d)] += w(p)

    share = lambda x: round(x / W, 4) if W else None
    return {
        "eligible": len(eligible),
        "excluded_low_activity": len(universe) - len(eligible),
        "returns": {str(g): sum(len(v) for v in rets[g].values()) for g in gaps},
        "returning_share": share(sum(w(p) for p in eligible if main[p])),
        "after_return": after,
        "status": {"active_30d_share": share(active30),
                   "no_record_30d_share": share(W - active30) if W else None},
        "weekly_returns": [{"week_start": k.isoformat(), "returns_per_1000": round(v / W * 1000, 2) if W else None}
                           for k, v in sorted(weeks.items())],
        "updates": [u for u in updates if start.isoformat() <= u["date"] <= as_of.isoformat()],
    }
