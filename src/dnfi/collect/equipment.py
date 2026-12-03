"""장착 장비 수집. 결과 표에는 캐릭터 식별 정보를 남기지 않는다."""
from __future__ import annotations

from collections import Counter

import pandas as pd

from dnfi.client import NeopleError, pmap

HIGH_RARITY = frozenset({"에픽", "신화", "태초"})


def parse_equipment(resp: dict) -> dict:
    slots = [s for s in (resp.get("equipment") or [])
             if s.get("slotId") != "TITLE" and s.get("slotName") != "칭호"]
    if not slots:
        return {"reinforce_mean": 0.0, "amp_share": 0.0, "high_rarity_share": 0.0,
                "rarity_counts": {}, "set_name": None}
    n = len(slots)
    sets = Counter(s["setItemName"] for s in slots if s.get("setItemName"))
    set_name = sorted(sets.items(), key=lambda kv: (-kv[1], kv[0]))[0][0] if sets else None
    return {
        "reinforce_mean": sum(int(s.get("reinforce") or 0) for s in slots) / n,
        "amp_share": sum(s.get("amplificationName") is not None for s in slots) / n,
        "high_rarity_share": sum(s.get("itemRarity") in HIGH_RARITY for s in slots) / n,
        "rarity_counts": dict(Counter(s.get("itemRarity") for s in slots if s.get("itemRarity"))),
        "set_name": set_name,
    }


def fetch_equipment(client, sample: pd.DataFrame, workers: int) -> pd.DataFrame:
    recs = sample[["server_id", "character_id", "unit_key", "role", "segment"]].to_dict("records")

    def one(r: dict) -> dict | None:
        try:
            resp = client.get(f"/df/servers/{r['server_id']}/characters/{r['character_id']}/equip/equipment",
                              stage="equipment")
        except NeopleError as e:
            if e.status == 404:  # 그사이 삭제·이전된 캐릭터
                return None
            raise
        return {"unit_key": r["unit_key"], "role": r["role"], "segment": r["segment"], **parse_equipment(resp)}

    got = pmap(one, recs, workers)
    out = pd.DataFrame([g for g in got if g is not None],
                       columns=["unit_key", "role", "segment", "reinforce_mean", "amp_share",
                                "high_rarity_share", "rarity_counts", "set_name"])
    out.attrs["skipped"] = sum(g is None for g in got)
    return out
