"""공개 산출물 쓰기. 공개 JSON 은 반드시 이 함수로만 쓴다."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Collection

from dnfi.privacy import assert_public_safe


def write_public_json(path: Path, obj: Any, *, known_names: Collection[str] = (), known_ids: Collection[str] = (),
                      allowed: Collection[str] = ()) -> None:
    assert_public_safe(obj, known_names=known_names, known_ids=known_ids, allowed=allowed)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
