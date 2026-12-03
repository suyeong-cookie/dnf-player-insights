"""LLM 에 넘길 입력 묶음. 집계 JSON 에서 필요한 수치만 고르고, 변화량은 여기서 미리 계산한다(LLM 이 빼기를 하지 않게)."""
from __future__ import annotations

from collections import Counter

SCOPE = {
    "level_floor": 110,           # 명성 검색 대상: 110레벨 이상
    "login_window_days": 90,      # 최근 90일 안 접속
    "top_segment": "직업·역할 안 명성 백분위 90 초과",
    "mid_segment": "직업·역할 안 명성 백분위 40 초과 60 이하",
    "min_n": 20,
    "gap_days": 30,
    "gap_sensitivity_days": [14, 60],
    "rest_min_active_days": 20,
    "rest_window_days": 365,
}
ROLE_KO = {"dealer": "딜러", "buffer": "버퍼"}


def _pct(x):
    return None if x is None else round(x * 100, 2)


def _base_name(job: dict) -> str:
    g = job.get("grow_name") or ""
    return job["job_name"] if not g or g.startswith("자각") else g


def display_names(jobs: list[dict]) -> dict[tuple, str]:
    """(unit_key, role) → 화면 이름. 남·여 직업이 같은 전직 이름이면 직업 이름을 앞에 붙이고,
    한 전직이 딜러·버퍼 둘 다면 역할을 붙인다."""
    roles = Counter(j["unit_key"] for j in jobs)
    units_per_base: dict[str, set] = {}
    for j in jobs:
        units_per_base.setdefault(_base_name(j), set()).add(j["unit_key"])

    def name(j: dict) -> str:
        base = _base_name(j)
        if len(units_per_base[base]) > 1:
            base = f"{j['job_name']} {base}"
        return base + (f"({ROLE_KO[j['role']]})" if roles[j["unit_key"]] > 1 else "")

    return {(j["unit_key"], j["role"]): name(j) for j in jobs}


def buffer_dealer_modes(jobs: list[dict]) -> set[tuple]:
    """버퍼 전직을 딜러로 쓰는 경우(같은 전직이 버퍼로도 있음). 인원이 아주 적어 쏠림 지수가 0 근처로 몰린다."""
    buff = {j["unit_key"] for j in jobs if j["role"] == "buffer"}
    return {(j["unit_key"], "dealer") for j in jobs if j["role"] == "dealer" and j["unit_key"] in buff}


def _band_label(b: int) -> str:
    return f"백분위 {b * 10}~{(b + 1) * 10}%"


def _jobs_today(balance: dict) -> dict:
    jobs = balance.get("jobs", [])
    names = display_names(jobs)
    rows = [{"name": names[(j["unit_key"], j["role"])], "role": ROLE_KO.get(j["role"], j["role"]),
             "active_count": j["active_count"], "share_pct": _pct(j["share"]),
             "top_share_index": j["top_share_index"]} for j in jobs]
    by_share = {ROLE_KO[role]: sorted((r for r in rows if r["role"] == ROLE_KO[role]), key=lambda r: -r["share_pct"])[:5]
                for role in ("dealer", "buffer")}
    by_top = sorted((r for r in rows if r["top_share_index"] is not None), key=lambda r: -r["top_share_index"])
    return {"jobs_by_share": by_share, "top_share_high": by_top[:5], "top_share_low": by_top[::-1][:5]}


def _gaps(balance: dict) -> dict:
    out = {}
    names = display_names(balance.get("jobs", []))
    for metric, items in balance.get("gaps", {}).items():
        out[metric] = [{"name": names.get((g["unit_key"], g["role"]), _base_name(g)),
                        "role": ROLE_KO.get(g["role"], g["role"]),
                        "top": round(g["top"], 2), "mid": round(g["mid"], 2), "diff": round(g["diff"], 2)}
                       for g in items[:3]]
    return out


def _participation(journey: dict) -> list[dict]:
    bands = (journey.get("participation") or {}).get("bands", [])
    return [{"band": _band_label(b["band10"]), "n": b["n"],
             **{f"{k}_pct": _pct(v) for k, v in b["d90"].items()}}
            for b in bands if not b.get("insufficient") and b.get("d90")]


def _rest(journey: dict) -> dict | None:
    rr = journey.get("rest_return")
    if not rr:
        return None
    return {
        "eligible": rr["eligible"],
        "excluded_low_activity": rr["excluded_low_activity"],
        "returns_by_gap_days": rr["returns"],
        "returning_share_pct": _pct(rr["returning_share"]),
        "active_30d_share_pct": _pct(rr["status"]["active_30d_share"]),
        "no_record_30d_share_pct": _pct(rr["status"]["no_record_30d_share"]),
        "after_return": [{"window_days": a["window"], "group": a["group"], "n": a["n"],
                          **{k: (None if a.get(k) is None else round(a[k], 2))
                             for k in ("raid_legion_mean", "high_item_mean", "enhance_mean")}}
                         for a in rr["after_return"] if not a.get("insufficient")],
        "weekly_returns_per_1000_last8": rr["weekly_returns"][-8:],
        "updates": [{"date": u["date"], "name": u["name"]} for u in rr.get("updates", [])],
    }


def _summary(day: dict) -> dict:
    balance, journey = day.get("balance") or {}, day.get("journey") or {}
    return {"date": balance.get("date") or journey.get("date"), "population": balance.get("population"),
            **_jobs_today(balance), "top_mid_gaps": _gaps(balance),
            "participation_d90": _participation(journey), "rest_return": _rest(journey)}


def _changes(today: dict, prev: dict) -> dict:
    out: dict = {}
    tj, pj = today["balance"].get("jobs", []), prev["balance"].get("jobs", [])
    names = display_names(tj)
    before = {(j["unit_key"], j["role"]): j["share"] for j in pj}
    moved = [{"name": names[k], "role": ROLE_KO.get(j["role"], j["role"]),
              "share_pct_prev": _pct(before[k]), "share_pct_now": _pct(j["share"]),
              "change_pctp": round((j["share"] - before[k]) * 100, 2)}
             for j in tj if (k := (j["unit_key"], j["role"])) in before]
    out["share_top3"] = sorted(moved, key=lambda r: -abs(r["change_pctp"]))[:3]

    tb = {b["band10"]: b for b in (today["journey"].get("participation") or {}).get("bands", [])}
    pb = {b["band10"]: b for b in (prev["journey"].get("participation") or {}).get("bands", [])}
    out["raid_d90_by_band"] = [
        {"band": _band_label(b), "prev_pct": _pct(pb[b]["d90"]["raid"]), "now_pct": _pct(tb[b]["d90"]["raid"]),
         "change_pctp": round((tb[b]["d90"]["raid"] - pb[b]["d90"]["raid"]) * 100, 2)}
        for b in sorted(tb) if b in pb and tb[b].get("d90") and pb[b].get("d90")]

    tr, pr = today["journey"].get("rest_return"), prev["journey"].get("rest_return")
    if tr and pr:
        now, was = tr["returns"]["30"], pr["returns"]["30"]
        out["returns_30"] = {"prev": was, "now": now, "change": now - was}
    return out


def build_payload(today: dict, prev: dict | None) -> dict:
    """today·prev = {"balance": balance.json, "journey": journey.json}. prev 가 없으면 changes 는 빈 dict."""
    return {"today": _summary(today), "scope": SCOPE,
            "prev_date": None if prev is None else (prev["balance"].get("date") or prev["journey"].get("date")),
            "changes": {} if prev is None else _changes(today, prev)}
