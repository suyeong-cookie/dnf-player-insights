"""실제 API 응답을 가명 처리해 tests/fixtures 에 녹화한다. 원본은 화면에 찍지 않는다.

실행: .venv/bin/python scripts/record_fixtures.py  (.env 에 NEOPLE_API_KEY 필요)
"""
from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

from dnfi.client import NeopleClient, NeopleError
from dnfi.config import load_settings
from dnfi.privacy import pseudonymize
from dnfi.timeutil import fmt_api, now_kst

OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures"


def save(name: str, obj) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("저장", name)


def main() -> None:
    s = load_settings()
    c = NeopleClient(s.neople_api_key, rate_per_sec=5)
    mapping: dict[str, str] = {}

    jobs = c.get("/df/jobs")
    save("jobs.json", jobs)
    job = jobs["rows"][0]
    grow = job["rows"][0]
    base = {"jobId": job["jobId"], "jobGrowId": grow["jobGrowId"], "isAllJobGrow": "true", "limit": 200}

    top = c.get("/df/servers/all/characters-fame", base)
    mid = c.get("/df/servers/all/characters-fame", {**base, "minFame": 98000, "maxFame": 100000})
    page = {"fame": mid["fame"], "rows": mid["rows"][:5]}
    save("fame_page.json", pseudonymize(page, mapping))

    dense_char = top["rows"][0]
    sparse_char = mid["rows"][100]
    path_of = lambda r: f"/df/servers/{r['serverId']}/characters/{r['characterId']}"

    save("equipment.json", pseudonymize(c.get(path_of(dense_char) + "/equip/equipment"), mapping))

    end = now_kst()
    start = end - timedelta(days=89)
    for name, ch in (("timeline_dense.json", dense_char), ("timeline_sparse.json", sparse_char)):
        t = c.get(path_of(ch) + "/timeline", {"startDate": fmt_api(start), "endDate": fmt_api(end), "limit": 100})
        t["timeline"]["rows"] = t["timeline"]["rows"][:30]
        t["timeline"]["next"] = None  # 다음 쪽 토큰은 버린다
        save(name, pseudonymize(t, mapping))

    try:
        c.get(path_of(sparse_char) + "/timeline",
              {"startDate": fmt_api(end - timedelta(days=91)), "endDate": fmt_api(end), "limit": 10})
    except NeopleError as e:
        save("error_dnf006.json", {"error": {"status": e.status, "code": e.code, "message": "TIMELINE_SEARCH_TIME_ERROR"}})


if __name__ == "__main__":
    main()
