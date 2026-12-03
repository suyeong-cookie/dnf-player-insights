"""공개 안전장치. 약관 제5조 5항: 원본·캐릭터 식별 정보는 공개 산출물에 나가면 안 된다."""
from __future__ import annotations

import copy
import re
from typing import Any, Collection

FORBIDDEN_KEYS = frozenset({
    "characterId", "characterName", "adventureName", "guildId", "guildName",
    "character_id", "character_name", "adventure_name", "guild_id", "guild_name",
})

_HEX32 = re.compile(r"[0-9a-f]{32}")
# 코드가 만드는 날짜·시각 값. 날짜 모양 이름을 쓴 캐릭터가 있어(12-03 실측 151명) 이 형식은 이름과 비교하지 않는다.
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2})?)?")


class PrivacyError(Exception):
    pass


def assert_public_safe(obj: Any, *, known_names: Collection[str] = (), known_ids: Collection[str] = (),
                       allowed: Collection[str] = ()) -> None:
    """금지 키, 캐릭터 고유 코드(32자리 16진수 조각), 칸 값 전체가 캐릭터명인 경우를 막는다.

    문장 속 단어는 검사하지 않는다. 247만 명 중에는 '레이드'·'뮤즈' 같은 흔한 말을 이름으로 쓴 캐릭터가 있어
    단어 검사는 오탐만 낸다(12-03 첫 실행). 이름은 원본에만 있고 LLM 에도 넣지 않으므로, 새는 길은 코드가
    이름을 칸 값으로 통째 복사하는 경우뿐이다. 직업·세트·등급 같은 게임 내용 어휘는 allowed 로 빼고, 코드가 만드는 날짜·시각 값도 비교하지 않는다.
    """
    names = known_names if isinstance(known_names, (set, frozenset)) else set(known_names)
    ok = allowed if isinstance(allowed, (set, frozenset)) else set(allowed)
    ids = known_ids if isinstance(known_ids, (set, frozenset)) else set(known_ids)
    stack: list[tuple[str, Any]] = [("$", obj)]
    while stack:
        where, o = stack.pop()
        if isinstance(o, dict):
            for k, v in o.items():
                if k in FORBIDDEN_KEYS:
                    raise PrivacyError(f"공개 금지 키 {k} ({where})")
                stack.append((f"{where}.{k}", v))
                if isinstance(k, str) and ids and any(h in ids for h in _HEX32.findall(k)):
                    raise PrivacyError(f"캐릭터 고유 코드가 키에 들어 있음 ({where})")
        elif isinstance(o, (list, tuple)):
            stack.extend((f"{where}[{i}]", v) for i, v in enumerate(o))
        elif isinstance(o, str):
            if names and o in names and o not in ok and not _DATE.fullmatch(o):
                raise PrivacyError(f"캐릭터명이 들어 있음 ({where})")
            if ids and any(h in ids for h in _HEX32.findall(o)):
                raise PrivacyError(f"캐릭터 고유 코드가 들어 있음 ({where})")


_PREFIX = {
    "characterId": "cid_", "character_id": "cid_",
    "characterName": "가명", "character_name": "가명",
    "adventureName": "모험단", "adventure_name": "모험단",
    "guildId": "gid_", "guild_id": "gid_",
    "guildName": "길드", "guild_name": "길드",
}


def pseudonymize(obj: Any, mapping: dict[str, str] | None = None) -> Any:
    """녹화 파일용. 금지 키의 값을 같은 값은 같은 가명으로 바꾼 사본을 돌려준다."""
    mapping = {} if mapping is None else mapping
    counters: dict[str, int] = {}

    def fake(key: str, value: Any) -> Any:
        if value is None or value == "":
            return value
        mk = f"{_PREFIX[key]}|{value}"
        if mk not in mapping:
            p = _PREFIX[key]
            counters[p] = counters.get(p, 0) + 1
            mapping[mk] = f"{p}{counters[p]:03d}"
        return mapping[mk]

    def walk(o: Any) -> Any:
        if isinstance(o, dict):
            return {k: (fake(k, v) if k in _PREFIX else walk(v)) for k, v in o.items()}
        if isinstance(o, list):
            return [walk(v) for v in o]
        return o

    return walk(copy.deepcopy(obj))
