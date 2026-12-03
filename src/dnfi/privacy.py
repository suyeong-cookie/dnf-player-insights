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
_TOKEN = re.compile(r"[^\s\.,:;!?\"'()\[\]{}<>/|=·…]+")


class PrivacyError(Exception):
    pass


def assert_public_safe(obj: Any, *, known_names: Collection[str] = (), known_ids: Collection[str] = ()) -> None:
    names = known_names if isinstance(known_names, (set, frozenset)) else set(known_names)
    ids = known_ids if isinstance(known_ids, (set, frozenset)) else set(known_ids)
    stack: list[tuple[str, Any]] = [("$", obj)]
    while stack:
        where, o = stack.pop()
        if isinstance(o, dict):
            for k, v in o.items():
                if k in FORBIDDEN_KEYS:
                    raise PrivacyError(f"공개 금지 키 {k} ({where})")
                stack.append((f"{where}.{k}", v))
                if isinstance(k, str):
                    stack.append((f"{where}.<키>", k))
        elif isinstance(o, (list, tuple)):
            stack.extend((f"{where}[{i}]", v) for i, v in enumerate(o))
        elif isinstance(o, str):
            if names and (o in names or any(t in names for t in _TOKEN.findall(o))):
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
