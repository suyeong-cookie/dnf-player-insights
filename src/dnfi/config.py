"""설정. 비밀값은 환경변수나 .env(git 제외)에서만 읽는다."""
from __future__ import annotations

import os
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Mapping

RATE_CAP = 50.0  # 설계서 6·7장: 공식 한도(초당 1,000건)의 5% 까지만


@dataclass(frozen=True)
class Settings:
    neople_api_key: str | None = None
    anthropic_api_key: str | None = None
    rate_per_sec: float = 20.0
    workers: int = 8
    equip_per_segment: int = 50
    participation_per_band: int = 30
    rest_per_unit: int = 60
    rest_min_active_days: int = 20
    gap_days: int = 30
    gap_sensitivity: tuple[int, ...] = (14, 60)
    min_n: int = 20
    llm_model: str = "claude-haiku-5-5"
    seed: int = 20261203

    def public_dict(self) -> dict:
        d = asdict(self)
        d.pop("neople_api_key")
        d.pop("anthropic_api_key")
        return d


def _read_dotenv(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def load_settings(env: Mapping[str, str] | None = None, dotenv: Path | None = Path(".env")) -> Settings:
    merged: dict[str, str] = {}
    if dotenv is not None and Path(dotenv).exists():
        merged.update(_read_dotenv(Path(dotenv)))
    merged.update(os.environ if env is None else env)
    rate = float(merged.get("DNFI_RATE", 20.0))
    if rate > RATE_CAP:
        raise ValueError(f"DNFI_RATE 는 {RATE_CAP:g} 이하여야 합니다")
    return Settings(
        neople_api_key=merged.get("NEOPLE_API_KEY") or None,
        anthropic_api_key=merged.get("ANTHROPIC_API_KEY") or None,
        rate_per_sec=rate,
        workers=int(merged.get("DNFI_WORKERS", 8)),
    )
