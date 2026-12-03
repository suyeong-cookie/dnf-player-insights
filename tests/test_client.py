import json
import threading

import httpx
import pytest

from dnfi.client import NeopleClient, NeopleError, pmap


def make_client(handler, key="K", **kw):
    sleeps = []
    kw.setdefault("sleep", sleeps.append)
    kw.setdefault("rate_per_sec", 1e9)  # 재시도 시험에서는 속도 제한 대기를 빼고 본다
    c = NeopleClient(key, transport=httpx.MockTransport(handler), **kw)
    return c, sleeps


def test_key_only_in_header():
    seen = {}

    def handler(request):
        seen["key"] = request.headers.get("apikey")
        seen["url"] = str(request.url)
        return httpx.Response(200, json={"rows": []})

    c, _ = make_client(handler, key="K9secret")
    assert c.get("/df/servers", {"a": 1}) == {"rows": []}
    assert seen["key"] == "K9secret"
    assert "K9secret" not in seen["url"]


def test_retry_then_success():
    codes = iter([503, 200])

    def handler(request):
        code = next(codes)
        return httpx.Response(code, json={"ok": code == 200})

    c, sleeps = make_client(handler)
    assert c.get("/x", stage="s") == {"ok": True}
    assert c.calls["s"] == 2
    assert sleeps == [1]


def test_dnf006_no_retry():
    n = {"calls": 0}

    def handler(request):
        n["calls"] += 1
        body = {"error": {"status": 400, "code": "DNF006", "message": "TIMELINE_SEARCH_TIME_ERROR"}}
        return httpx.Response(400, json=body)

    c, sleeps = make_client(handler)
    with pytest.raises(NeopleError) as ei:
        c.get("/df/servers/x/characters/y/timeline")
    assert ei.value.code == "DNF006"
    assert ei.value.status == 400
    assert n["calls"] == 1
    assert sleeps == []


def test_error_hides_key():
    def handler(request):
        return httpx.Response(500, text="boom")

    c, sleeps = make_client(handler, key="SECRET123")
    with pytest.raises(NeopleError) as ei:
        c.get("/x", {"q": 1})
    assert "SECRET123" not in str(ei.value)
    assert "SECRET123" not in repr(ei.value)
    assert sleeps == [1, 2, 4, 8]


def test_transport_error_retried():
    state = {"n": 0}

    def handler(request):
        state["n"] += 1
        if state["n"] == 1:
            raise httpx.ConnectError("down", request=request)
        return httpx.Response(200, json={})

    c, sleeps = make_client(handler)
    assert c.get("/x") == {}
    assert sleeps == [1]


def test_rate_limit_spacing():
    now = {"t": 0.0}
    sleeps = []

    def fake_sleep(s):
        sleeps.append(s)
        now["t"] += s

    def handler(request):
        return httpx.Response(200, json={})

    c = NeopleClient("K", rate_per_sec=10, transport=httpx.MockTransport(handler),
                     sleep=fake_sleep, clock=lambda: now["t"])
    for _ in range(3):
        c.get("/x")
    assert sum(sleeps) >= 0.2 - 1e-9


def test_pmap_keeps_order_and_raises():
    assert pmap(lambda x: x * 2, range(20), workers=4) == [x * 2 for x in range(20)]

    def boom(x):
        if x == 3:
            raise ValueError("bad")
        return x

    with pytest.raises(ValueError):
        pmap(boom, range(10), workers=3)


def test_socket_close_400_is_retried():
    replies = iter([httpx.Response(400, json={"error": {"status": 400, "code": "API007", "message": "SOCKET_CLOSE"}}),
                    httpx.Response(200, json={"ok": True})])
    c, sleeps = make_client(lambda request: next(replies))
    assert c.get("/x") == {"ok": True}
    assert sleeps == [1]


def test_other_400_not_retried():
    c, sleeps = make_client(lambda r: httpx.Response(400, json={"error": {"code": "DNF006", "message": "TIME"}}))
    with pytest.raises(NeopleError):
        c.get("/x")
    assert sleeps == []


def test_error_text_hides_character_id():
    cid = "0123456789abcdef0123456789abcdef"  # 가짜 코드(실제 캐릭터 코드를 시험에 넣지 않는다)
    c, _ = make_client(lambda r: httpx.Response(400, json={"error": {"code": "DNF006", "message": "TIME"}}))
    with pytest.raises(NeopleError) as ei:
        c.get(f"/df/servers/bakal/characters/{cid}/timeline")
    assert cid not in str(ei.value) and cid not in ei.value.path
    assert "/df/servers/bakal/characters/" in str(ei.value)
