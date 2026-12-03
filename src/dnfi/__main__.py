"""명령: python -m dnfi run [--date YYYY-MM-DD] [--stages collect,analyze] [--purge-raw]"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date

from dnfi.config import load_settings
from dnfi.pipeline import POST_STAGES, STAGES, run
from dnfi.timeutil import now_kst


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="dnfi")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="수집·집계·리포트·페이지")
    r.add_argument("--date", type=date.fromisoformat, default=None)
    r.add_argument("--stages", default=",".join([*STAGES, *POST_STAGES]))
    r.add_argument("--purge-raw", action="store_true")
    rd = sub.add_parser("readme", help="README 핵심 발견 칸을 기준 날짜 집계로 다시 쓰기")
    rd.add_argument("--base-date", required=True)
    a = ap.parse_args(argv)
    if a.cmd == "readme":
        from pathlib import Path
        from dnfi.readme import update_readme
        update_readme(Path("README.md"), Path("public") / "data", a.base_date)
        return 0
    if a.cmd == "run":
        meta = run(a.date or now_kst().date(), [s for s in a.stages.split(",") if s], load_settings(),
                   purge_raw=a.purge_raw)
        print(json.dumps({k: meta.get(k) for k in ("date", "finished_at", "calls_by_stage", "seconds_by_stage")},
                         ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
