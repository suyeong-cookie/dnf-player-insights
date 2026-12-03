"""네오플 오픈 API 클라이언트. 키는 apikey 헤더로만 보내고, 어떤 오류 문자열에도 넣지 않는다."""
from __future__ import annotations

import re
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Iterable, TypeVar

import httpx

T = TypeVar("T")
R = TypeVar("R")

RETRY_STATUS = {429, 500, 502, 503, 504}
RETRY_CODES = {"API007"}  # 400 SOCKET_CLOSE: 네오플 쪽 일시 소켓 오류(12-03 전체 실행에서 실측)
_ID = re.compile(r"[0-9a-f]{32}")


def _redact(path: str) -> str:
    """오류 문장은 Actions 로그(공개 저장소)에 남으므로 캐릭터 고유 코드를 가린다."""
    return _ID.sub("<id>", path)


class NeopleError(Exception):
    def __init__(self, status: int, code: str | None, path: str, message: str = ""):
        self.status = status
        self.code = code
        self.path = _redact(path)
        super().__init__(f"네오플 API 오류 {status} {code or ''} {self.path} {message}".strip())


class NeopleClient:
    def __init__(
        self,
        api_key: str,
        rate_per_sec: float = 20.0,
        *,
        transport: httpx.BaseTransport | None = None,
        max_retries: int = 4,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        base_url: str = "https://api.neople.co.kr",
    ):
        self._http = httpx.Client(
            base_url=base_url,
            headers={"apikey": api_key},
            transport=transport,
            timeout=30.0,
        )
        self._interval = 1.0 / rate_per_sec
        self._max_retries = max_retries
        self._sleep = sleep
        self._clock = clock
        self._lock = threading.Lock()
        self._next_at = 0.0
        self.calls: Counter[str] = Counter()

    def _wait_turn(self) -> None:
        with self._lock:
            now = self._clock()
            at = max(now, self._next_at)
            self._next_at = at + self._interval
        if at > now:
            self._sleep(at - now)

    def get(self, path: str, params: dict | None = None, *, stage: str = "misc") -> dict:
        last: NeopleError | None = None
        for attempt in range(self._max_retries + 1):
            if attempt:
                self._sleep(2 ** (attempt - 1))
            self._wait_turn()
            with self._lock:
                self.calls[stage] += 1
            try:
                resp = self._http.get(path, params=params)
            except httpx.TransportError as e:
                last = NeopleError(0, None, path, type(e).__name__)
                continue
            if resp.status_code == 200:
                return resp.json()
            code, message = _error_code(resp)
            err = NeopleError(resp.status_code, code, path, message)
            if resp.status_code in RETRY_STATUS or code in RETRY_CODES:
                last = err
                continue
            raise err
        assert last is not None
        raise last


def _error_code(resp: httpx.Response) -> tuple[str | None, str]:
    try:
        e = resp.json().get("error", {})
        return e.get("code"), str(e.get("message", ""))
    except Exception:
        return None, ""


def pmap(fn: Callable[[T], R], items: Iterable[T], workers: int) -> list[R]:
    items = list(items)
    if workers <= 1:
        return [fn(x) for x in items]
    with ThreadPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(fn, items))
