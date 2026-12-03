"""캐릭터 타임라인 수집. 기간은 한국 시간, 끝 시각 <= 지금, 한 번 90일 이하(어기면 DNF006)."""
from __future__ import annotations

from datetime import datetime, timedelta

from dnfi.timeutil import fmt_api, windows_back


def _path(server_id: str, character_id: str) -> str:
    return f"/df/servers/{server_id}/characters/{character_id}/timeline"


def fetch_events(client, server_id: str, character_id: str, start: datetime, end: datetime, *,
                 stage: str) -> list[dict]:
    params: dict = {"startDate": fmt_api(start), "endDate": fmt_api(end), "limit": 100}
    out: list[dict] = []
    while True:
        tl = client.get(_path(server_id, character_id), params, stage=stage)["timeline"]
        for r in tl.get("rows") or []:
            out.append({"code": int(r["code"]), "at": r["date"],
                        "rarity": (r.get("data") or {}).get("itemRarity")})
        nxt = tl.get("next")
        if not nxt:
            return out
        params = {"next": nxt}  # 다음 쪽은 첫 조회 조건을 그대로 따른다


def fetch_history(client, server_id: str, character_id: str, end: datetime, days: int, *,
                  stage: str) -> list[dict]:
    out: list[dict] = []
    for i, (s, e) in enumerate(windows_back(end, days)):
        if i:
            e = e - timedelta(minutes=1)  # 앞 구간의 시작 분과 겹치지 않게
        out += fetch_events(client, server_id, character_id, s, e, stage=stage)
    return out
