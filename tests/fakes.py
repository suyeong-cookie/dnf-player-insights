"""시험용 가짜 네오플 API. 실제 명성 검색 규칙(폭 2,000, 높은 순 최대 200건)을 흉내 낸다."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class FakeFameAPI:
    def __init__(self, population: list[dict], jobs: dict | None = None):
        # population 행: characterId, serverId, fame, jobId, jobGrowId(각성 코드), isBuff
        self.population = population
        self.jobs = jobs or load_fixture("jobs.json")
        self.calls: Counter[str] = Counter()
        self.chains = {}
        for j in self.jobs["rows"]:
            for g in j["rows"]:
                ids, node = set(), g
                while node:
                    ids.add(node["jobGrowId"])
                    node = node.get("next")
                self.chains[(j["jobId"], g["jobGrowId"])] = ids

    def get(self, path, params=None, *, stage="misc"):
        self.calls[stage] += 1
        params = params or {}
        if path == "/df/jobs":
            return self.jobs
        if path.endswith("/equip/equipment"):
            return load_fixture("equipment.json")
        if path.endswith("/timeline"):
            cid = path.split("/")[-2]
            rows = load_fixture("timeline_dense.json")["timeline"]["rows"] if int(cid, 16) % 2 == 0 else []
            return {"timeline": {"date": {}, "next": None, "rows": rows}}
        assert path == "/df/servers/all/characters-fame", path
        pop = self.population
        if "jobId" in params:
            pop = [p for p in pop if p["jobId"] == params["jobId"]]
            if "jobGrowId" in params:
                chain = self.chains[(params["jobId"], params["jobGrowId"])]
                pop = [p for p in pop if p["jobGrowId"] in chain]
        if "isBuff" in params:
            want = params["isBuff"] == "true"
            pop = [p for p in pop if p["isBuff"] == want]
        top = max((p["fame"] for p in self.population), default=0)
        hi = int(params.get("maxFame", top))
        lo = int(params.get("minFame", hi - 2000))
        if hi - lo > 2000:
            lo = hi - 2000
        hits = sorted((p for p in pop if lo <= p["fame"] <= hi), key=lambda p: -p["fame"])
        limit = int(params.get("limit", 10))
        rows = [{"serverId": p["serverId"], "characterId": p["characterId"],
                 "characterName": p.get("name", "이름" + p["characterId"][:4]), "level": 115,
                 "jobId": p["jobId"], "jobName": "직업", "jobGrowId": p["jobGrowId"],
                 "jobGrowName": "전직", "fame": p["fame"]} for p in hits[:limit]]
        return {"fame": {"min": lo, "max": hi}, "rows": rows}


def person(i: int, fame: int, job_id: str, grow_id: str, is_buff: bool = False, server: str = "cain") -> dict:
    return {"characterId": f"{i:032x}", "serverId": server, "fame": fame,
            "jobId": job_id, "jobGrowId": grow_id, "isBuff": is_buff}
