"""4.2 직업 밸런스와 상위·중위 세그먼트 집계. 명성은 성능이 아니므로 '강하다/약하다'는 다루지 않는다."""
from __future__ import annotations

import math
from collections import Counter
from datetime import date

import pandas as pd

from dnfi.collect.equipment import HIGH_RARITY  # noqa: F401  (다른 모듈이 여기서 가져간다)
from dnfi.collect.jobs import JobUnit
from dnfi.segments import add_segments

METRICS = ("reinforce_mean", "amp_share", "high_rarity_share")
NO_SET = "세트 없음"


def _r(x: float) -> float:
    return round(float(x), 4)


def _entropy(labels: list[str]) -> float:
    c = Counter(labels)
    if len(c) <= 1:
        return 0.0
    n = sum(c.values())
    h = -sum(v / n * math.log(v / n) for v in c.values())
    return _r(h / math.log(len(c)))


def build_balance(census: pd.DataFrame, equip: pd.DataFrame, units: list[JobUnit], as_of: date, min_n: int) -> dict:
    df = census if "global_top" in census.columns else add_segments(census)
    names = {u.unit_key: (u.job_name, u.grow_name) for u in units}
    role_total = df.groupby("role").size().to_dict()
    role_top = df[df.global_top].groupby("role").size().to_dict()

    jobs = []
    for (uk, role), g in df.groupby(["unit_key", "role"], sort=True):
        share = len(g) / role_total[role]
        top_n = int(g["global_top"].sum())
        top_share = top_n / role_top[role] if role_top.get(role) else 0.0
        jn, gn = names.get(uk, (g["job_name"].iloc[0], g["grow_name"].iloc[0]))
        q = g["fame"].quantile([0.1, 0.5, 0.9])
        jobs.append({"unit_key": uk, "job_name": jn, "grow_name": gn, "role": role,
                     "active_count": int(len(g)), "share": _r(share),
                     "fame_p10": int(round(q[0.1])), "fame_p50": int(round(q[0.5])), "fame_p90": int(round(q[0.9])),
                     "top_share_index": _r(top_share / share)})

    segments = []
    seg_map: dict[tuple[str, str, str], dict] = {}
    for (uk, role, seg), g in equip.groupby(["unit_key", "role", "segment"], sort=True):
        if seg not in ("top", "mid"):
            continue
        n = int(len(g))
        rec = {"unit_key": uk, "role": role, "segment": seg, "n": n, "insufficient": n < min_n}
        if rec["insufficient"]:
            rec.update({m: None for m in METRICS} | {"top_set": None, "set_diversity": None})
        else:
            labels = [s if isinstance(s, str) and s else NO_SET for s in g["set_name"]]
            name, cnt = sorted(Counter(labels).items(), key=lambda kv: (-kv[1], kv[0]))[0]
            rec.update({m: _r(g[m].mean()) for m in METRICS})
            rec["top_set"] = {"name": name, "share": _r(cnt / n)}
            rec["set_diversity"] = _entropy(labels)
        segments.append(rec)
        seg_map[(uk, role, seg)] = rec

    gaps: dict[str, list[dict]] = {}
    for m in METRICS:
        rows = []
        for (uk, role, seg), top in seg_map.items():
            if seg != "top" or top["insufficient"]:
                continue
            mid = seg_map.get((uk, role, "mid"))
            if not mid or mid["insufficient"]:
                continue
            jn, gn = names.get(uk, ("", ""))
            rows.append({"unit_key": uk, "job_name": jn, "grow_name": gn, "role": role,
                         "top": top[m], "mid": mid[m], "diff": _r(top[m] - mid[m])})
        gaps[m] = sorted(rows, key=lambda r: (-abs(r["diff"]), r["unit_key"]))[:5]

    medians = {}
    for seg in ("top", "mid"):
        ok = [r for r in segments if r["segment"] == seg and not r["insufficient"]]
        medians[seg] = {"units": len(ok)} | {m: (_r(float(pd.Series([r[m] for r in ok]).median())) if ok else None)
                                             for m in METRICS}

    return {"date": as_of.isoformat(),
            "population": {"total": int(len(df)), "dealer": int(role_total.get("dealer", 0)),
                           "buffer": int(role_total.get("buffer", 0))},
            "jobs": jobs, "segments": segments, "gaps": gaps, "segment_medians": medians}
