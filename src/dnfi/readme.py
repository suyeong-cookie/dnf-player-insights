"""README 의 고정 글 채우기: 기준 날짜 하나의 집계에서 숫자를 끼워 넣는다(손으로 숫자를 적지 않게)."""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from pathlib import Path

START, END = "<!-- findings:start -->", "<!-- findings:end -->"
_SEG = re.compile(r"^([^\[\]]+)(?:\[([^\]]+)\])?$")


def resolve(data, path: str):
    """'balance.jobs[grow_name=웨펀마스터,role=dealer].top_share_index' 같은 경로를 따라간다.
    [k=v,...] 는 조건이 모두 맞는 첫 항목, [N] 은 N 번째 항목. 못 찾으면 KeyError."""
    cur = data
    for seg in path.split("."):
        m = _SEG.match(seg)
        if not m:
            raise KeyError(f"경로 형식 오류: {seg} ({path})")
        key, sel = m.groups()
        if not isinstance(cur, dict) or key not in cur:
            raise KeyError(f"경로를 못 찾음: {key} ({path})")
        cur = cur[key]
        if sel is None:
            continue
        if not isinstance(cur, list):
            raise KeyError(f"목록이 아님: {key} ({path})")
        if sel.isdigit():
            i = int(sel)
            if i >= len(cur):
                raise KeyError(f"순번 범위 밖: {seg} ({path})")
            cur = cur[i]
            continue
        conds = dict(c.split("=", 1) for c in sel.split(","))
        hit = [x for x in cur if isinstance(x, dict) and all(str(x.get(k)) == v for k, v in conds.items())]
        if not hit:
            raise KeyError(f"조건에 맞는 항목 없음: {seg} ({path})")
        cur = hit[0]
    return cur


def render_text(template: str, metrics: dict[str, str], data: dict) -> str:
    """글 속 {이름} 또는 {이름:형식} 을 metrics 의 경로 값으로 채운다. 빠진 이름·경로는 KeyError."""
    values = {name: resolve(data, path) for name, path in metrics.items()}
    return template.format_map(values)


def replace_block(text: str, block: str) -> str:
    if text.count(START) != 1 or text.count(END) != 1 or text.index(START) > text.index(END):
        raise ValueError("README 에 findings 표시가 한 쌍 있어야 합니다")
    head, rest = text.split(START, 1)
    _, tail = rest.split(END, 1)
    return f"{head}{START}\n{block}\n{END}{tail}"


def _day(public_dir: Path, day: str) -> dict | None:
    out = {}
    for name in ("balance", "journey"):
        f = public_dir / day / f"{name}.json"
        if not f.exists():
            return None
        out[name] = json.loads(f.read_text(encoding="utf-8"))
    return out


def update_readme(readme: Path, public_dir: Path, base_date: str) -> None:
    from dnfi.site.findings import pick_findings

    today = _day(public_dir, base_date)
    if today is None:
        raise FileNotFoundError(f"{base_date} 집계가 없습니다")
    prev = _day(public_dir, (date.fromisoformat(base_date) - timedelta(days=7)).isoformat())
    lines = [f"{base_date} 집계 기준(매일 바뀌는 값은 결과 페이지에서 봅니다).", ""]
    lines += [f"- {f}" for f in pick_findings(today, prev)]
    readme.write_text(replace_block(readme.read_text(encoding="utf-8"), "\n".join(lines)), encoding="utf-8")
