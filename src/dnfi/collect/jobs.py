"""직업 단위. /df/jobs 의 1차 전직이 단위이고, 키는 직업 코드:전직 코드(전직 코드는 직업끼리 겹친다)."""
from __future__ import annotations

from dataclasses import dataclass

BUFFER_CAPABLE = frozenset({"크루세이더", "패러메딕", "뮤즈", "인챈트리스"})


@dataclass(frozen=True)
class JobUnit:
    job_id: str
    job_name: str
    grow_id: str
    grow_name: str
    chain_ids: frozenset[str]

    @property
    def unit_key(self) -> str:
        return f"{self.job_id}:{self.grow_id}"

    @property
    def buffer_capable(self) -> bool:
        return self.grow_name in BUFFER_CAPABLE


def fetch_job_units(client) -> list[JobUnit]:
    out: list[JobUnit] = []
    for job in client.get("/df/jobs", stage="jobs")["rows"]:
        for grow in job["rows"]:
            ids, node = set(), grow
            while node:
                ids.add(node["jobGrowId"])
                node = node.get("next")
            out.append(JobUnit(job["jobId"], job["jobName"], grow["jobGrowId"], grow["jobGrowName"], frozenset(ids)))
    return out
