"""리포트 숫자 검증: 글에 나온 숫자가 입력 묶음의 값(반올림 허용)인지, 금지 표현이 없는지 본다."""
from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

BANNED = ("강하다", "약하다", "강한 직업", "약한 직업", "세다", "강캐", "약캐", "사기", "OP",
          "성능이 좋", "성능이 나쁘", "너프가 필요", "상향이 필요")
FIXED = {Decimal(n) for n in (*range(0, 11), 14, 30, 60, 90, 365)}
_NUM = re.compile(r"[+-]?\d[\d,]*(?:\.\d+)?")


def extract_numbers(text: str) -> list[Decimal]:
    """`1,234`·`12.5%`·`+3.2%p`·`-4` 를 절댓값 Decimal 로. 날짜 `2026-12-03` 은 2026·12·3 으로 나뉜다."""
    out = []
    for m in _NUM.finditer(text):
        raw = m.group().lstrip("+-").replace(",", "")
        try:
            out.append(abs(Decimal(raw)))
        except InvalidOperation:
            continue
    return out


def _q(x: Decimal, places: int) -> Decimal:
    return x.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def _variants(x: Decimal) -> set[Decimal]:
    x = abs(x)
    out = {x, *(_q(x, p) for p in (0, 1, 2))}
    if x <= 1:
        out |= {_q(x * 100, p) for p in (0, 1)}
    return out


def _walk(obj, acc: set[Decimal]) -> None:
    if isinstance(obj, dict):
        for v in obj.values():
            _walk(v, acc)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _walk(v, acc)
    elif isinstance(obj, bool) or obj is None:
        return
    elif isinstance(obj, (int, float)):
        acc |= _variants(Decimal(str(obj)))
    elif isinstance(obj, str):
        for d in extract_numbers(obj):  # 날짜의 연·월·일, 구간 이름의 숫자
            acc.add(d)


def allowed_numbers(payload: dict) -> set[Decimal]:
    acc = set(FIXED)
    _walk(payload, acc)
    return acc


def _banned_hits(text: str) -> list[str]:
    hits = []
    for w in BANNED:
        pat = rf"(?<![A-Za-z]){re.escape(w)}(?![A-Za-z])" if w.isascii() else re.escape(w)
        if re.search(pat, text):
            hits.append(w)
    return hits


def verify_report(text: str, payload: dict) -> list[str]:
    ok = allowed_numbers(payload)
    problems = []
    seen = set()
    for d in extract_numbers(text):
        if d not in ok and d not in seen:
            seen.add(d)
            problems.append(f"입력에 없는 숫자: {d}")
    problems += [f"금지 표현: {w}" for w in _banned_hits(text)]
    return problems
