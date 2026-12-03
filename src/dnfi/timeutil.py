"""한국 시간 도구. 네오플 타임라인은 끝 시각이 지금(KST) 이하, 기간 90일 이하여야 한다."""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")


def now_kst() -> datetime:
    return datetime.now(KST).replace(second=0, microsecond=0)


def windows_back(end: datetime, days: int, span: int = 90) -> list[tuple[datetime, datetime]]:
    """end 에서 days 일 전까지를 span 일 이하 구간으로 나눈다. 최근 구간이 먼저."""
    end = end.astimezone(KST)
    start_limit = end - timedelta(days=days)
    out: list[tuple[datetime, datetime]] = []
    hi = end
    while hi > start_limit:
        lo = max(start_limit, hi - timedelta(days=span))
        out.append((lo, hi))
        hi = lo
    return out


def fmt_api(dt: datetime) -> str:
    return dt.astimezone(KST).strftime("%Y%m%dT%H%M")
