"""핵심 발견: 그날 집계에서 정해진 규칙으로 고른 문장. 7일 전 대비 변화가 있으면 그것부터."""
from __future__ import annotations

from dnfi.report.payload import ROLE_KO, _band_label, buffer_dealer_modes, build_payload, display_names
from dnfi.report.verify import _banned_hits


def _share_change(payload: dict) -> str | None:
    top = (payload["changes"].get("share_top3") or [None])[0]
    if not top:
        return None
    c = top["change_pctp"]
    return (f"7일 전보다 활성 캐릭터 비중이 가장 크게 바뀐 전직은 {top['name']}입니다"
            f"({top['role']} 안 비중 {top['share_pct_prev']:.2f}% → {top['share_pct_now']:.2f}%, {c:+.2f}%p).")


def _returns(payload: dict) -> str | None:
    r = payload["changes"].get("returns_30")
    if r:
        return (f"상위권 표본에서 30일 넘게 기록이 끊겼다 다시 생긴 복귀는 7일 전 집계 {r['prev']}건, "
                f"오늘 집계 {r['now']}건입니다.")
    rr = payload["today"].get("rest_return")
    if rr and rr["returning_share_pct"] is not None:
        return (f"최근 1년 기록이 충분한 상위권 표본 {rr['eligible']:,}명 중 30일 넘게 기록이 끊겼다 "
                f"돌아온 적이 있는 비율은 {rr['returning_share_pct']:.1f}%입니다.")
    return None


def _raid_step(journey: dict) -> str | None:
    bands = {b["band10"]: b for b in (journey.get("participation") or {}).get("bands", [])
             if not b.get("insufficient") and b.get("d90")}
    pairs = [(b, b + 1) for b in sorted(bands) if b + 1 in bands]
    if not pairs:
        return None
    lo, hi = max(pairs, key=lambda p: abs(bands[p[1]]["d90"]["raid"] - bands[p[0]]["d90"]["raid"]))
    x, y = bands[lo]["d90"]["raid"] * 100, bands[hi]["d90"]["raid"] * 100
    return (f"최근 90일 레이드 참여율은 직업 안 명성 {_band_label(lo)} 구간 {x:.1f}%에서 "
            f"{_band_label(hi)} 구간 {y:.1f}%로, 이웃한 두 구간 사이에서 가장 크게 달라집니다.")


def _concentration(balance: dict, role: str) -> str | None:
    skip = buffer_dealer_modes(balance.get("jobs", []))
    jobs = [j for j in balance.get("jobs", []) if j["role"] == role and j.get("top_share_index") is not None
            and (j["unit_key"], j["role"]) not in skip]
    if not jobs:
        return None
    suffix = f"({ROLE_KO[role]})"
    # 문장이 이미 역할을 말하므로 이름 뒤 역할 꼬리는 뗀다.
    names = {k: v.removesuffix(suffix) for k, v in display_names(balance["jobs"]).items()}
    hi = max(jobs, key=lambda j: j["top_share_index"])
    lo = min(jobs, key=lambda j: j["top_share_index"])
    head = (f"{ROLE_KO[role]} 전직 중 전체 상위권에 자기 비중보다 가장 많이 올라 있는 곳은 "
            f"{names[(hi['unit_key'], role)]}, 쏠림 지수 {hi['top_share_index']:.2f}입니다.")
    if hi is lo:
        return head
    tail = f" 가장 적게 올라 있는 곳은 {names[(lo['unit_key'], role)]}, {lo['top_share_index']:.2f}입니다."
    if skip and role == "dealer":
        tail += " 버퍼 전직을 딜러로 쓰는 경우는 인원이 적어 뺐습니다."
    return head + tail


def pick_findings(today: dict, prev: dict | None, k: int = 5) -> list[str]:
    """today·prev = {"balance": ..., "journey": ...}. 표본 부족 칸은 쓰지 않는다."""
    payload = build_payload(today, prev)
    cands = [_share_change(payload), _returns(payload), _raid_step(today.get("journey") or {}),
             _concentration(today.get("balance") or {}, "dealer"),
             _concentration(today.get("balance") or {}, "buffer")]
    return [c for c in cands if c and not _banned_hits(c)][:k]
