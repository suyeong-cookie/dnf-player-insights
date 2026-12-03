"""명성 전수 수집. 결과는 명성 높은 순 최대 200건이므로 위에서부터 아래로 내려가며 모은다."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

import pandas as pd

from dnfi.client import pmap
from dnfi.collect.jobs import JobUnit

FAME_PATH = "/df/servers/all/characters-fame"
PAGE = 200
WIDTH = 2000
PROBE_MAXES = (130000, 110000, 90000, 70000, 50000)  # 새 버퍼 전직 확인용


@dataclass
class CensusResult:
    rows: list[dict] = field(default_factory=list)
    stuck_values: list[int] = field(default_factory=list)
    calls: int = 0


def _bool(v: bool) -> str:
    return "true" if v else "false"


def census_unit(client, unit: JobUnit, is_buff: bool | None) -> CensusResult:
    base = {"jobId": unit.job_id, "jobGrowId": unit.grow_id, "isAllJobGrow": "true", "limit": PAGE}
    if is_buff is not None:
        base["isBuff"] = _bool(is_buff)
    role = "buffer" if is_buff else "dealer"
    seen: dict[str, dict] = {}
    res = CensusResult()
    params = dict(base)  # 첫 호출은 범위 없이: 최고 명성 구간
    while True:
        resp = client.get(FAME_PATH, params, stage="census")
        res.calls += 1
        rows = resp.get("rows", [])
        lo, hi = int(resp["fame"]["min"]), int(resp["fame"]["max"])
        for r in rows:
            seen.setdefault(r["characterId"], {
                "server_id": r["serverId"], "character_id": r["characterId"],
                "character_name": r["characterName"], "level": r["level"],
                "unit_key": unit.unit_key, "job_name": unit.job_name, "grow_name": unit.grow_name,
                "fame": int(r["fame"]), "role": role,
            })
        if len(rows) >= PAGE:
            m = min(int(r["fame"]) for r in rows)
            if m == hi:  # 한 명성 값에 200명 이상: 더 못 내려간다
                res.stuck_values.append(m)
                nxt = m - 1
            else:
                nxt = m  # 동점은 다시 받고 고유 코드로 중복 제거
        else:
            nxt = lo - 1
        if nxt < 0:
            break
        params = {**base, "minFame": max(0, nxt - WIDTH), "maxFame": nxt}
    res.rows = list(seen.values())
    return res


def discover_buffer_units(client, units: list[JobUnit],
                          probe_maxes: Sequence[int] = PROBE_MAXES) -> set[str]:
    by_job: dict[str, list[JobUnit]] = {}
    for u in units:
        by_job.setdefault(u.job_id, []).append(u)
    found: set[str] = set()
    for mx in probe_maxes:
        resp = client.get(FAME_PATH, {"isBuff": "true", "minFame": mx - WIDTH, "maxFame": mx, "limit": PAGE},
                          stage="census")
        for r in resp.get("rows", []):
            for u in by_job.get(r["jobId"], []):
                if r["jobGrowId"] in u.chain_ids:
                    found.add(u.unit_key)
    return found


def census_all(client, units: list[JobUnit], workers: int) -> tuple[pd.DataFrame, dict]:
    discovered = discover_buffer_units(client, units)
    tasks: list[tuple[JobUnit, bool | None]] = []
    for u in units:
        if u.buffer_capable or u.unit_key in discovered:
            tasks += [(u, True), (u, False)]
        else:
            tasks.append((u, None))
    results = pmap(lambda t: census_unit(client, t[0], t[1]), tasks, workers)
    rows = [r for res in results for r in res.rows]
    cols = ["server_id", "character_id", "character_name", "level", "unit_key", "job_name", "grow_name", "fame", "role"]
    df = pd.DataFrame(rows, columns=cols)
    df["_o"] = (df["role"] != "buffer").astype(int)  # 버퍼 쪽을 남긴다
    df = df.sort_values(["character_id", "_o"]).drop_duplicates("character_id").drop(columns="_o")
    df = df.reset_index(drop=True)
    named = {u.unit_key for u in units if u.buffer_capable}
    stats = {
        "units": len(units),
        "rows": int(len(df)),
        "calls": sum(r.calls for r in results) + len(PROBE_MAXES),
        "stuck_values": sorted(v for r in results for v in r.stuck_values),
        "new_buffer_units": sorted(discovered - named),
    }
    return df, stats
