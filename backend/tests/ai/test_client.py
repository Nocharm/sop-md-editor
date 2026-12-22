"""app/ai/client.py — 진짜 소켓에서: 200 · 401 · 503 · 깨진 본문 · null · 잘림 · 상한 · 기한 · 취소하면 받는 쪽이 끊김을 봄 · 예외에 주소 · 토큰이 없음."""

import asyncio
import http.client
import time

import pytest

from app.ai import client
from app.ai.client import AiCallError, AiEndpoint, call_chat, is_public_address, is_usable_token, is_usable_url, read_endpoints
from app.settings import settings
from tests.ai import RawServer, completion, hold_until_peer_closes, reply_json, serve_raw

TOKEN = "tok-synthetic-123"
MESSAGES = [{"role": "system", "content": "sys"}, {"role": "user", "content": "hello"}]


def endpoint_for(server: RawServer, token: str = TOKEN) -> AiEndpoint:
    return AiEndpoint("default", f"http://127.0.0.1:{server.port}/v1", "fake-model", token)


def call(endpoint: AiEndpoint, timeout: float = 5.0) -> client.AiReply:
    return asyncio.run(call_chat(endpoint, MESSAGES, max_tokens=123, timeout=timeout))


def test_a_good_answer_comes_back_with_tokens_and_the_request_has_the_openai_shape() -> None:
    with serve_raw(reply_json(200, completion('{"items": []}'))) as server:
        reply = call(endpoint_for(server))

    request = server.requests[0]
    assert (reply.content, reply.is_cut, reply.prompt_tokens, reply.completion_tokens) == ('{"items": []}', False, 11, 7)
    assert request.path == "/v1/chat/completions"
    body = request.read_json()
    assert (body["model"], body["max_tokens"], body["messages"]) == ("fake-model", 123, MESSAGES)
    assert body["response_format"] == {"type": "json_object"}
    assert body["chat_template_kwargs"]["reasoning_effort"] == "low"
    assert request.headers["authorization"] == f"Bearer {TOKEN}"


def test_an_empty_token_leaves_the_authorization_header_out() -> None:
    with serve_raw(reply_json(200, completion("{}"))) as server:
        call(endpoint_for(server, token="  "))

    assert "authorization" not in server.requests[0].headers


@pytest.mark.parametrize(
    ("status", "body", "code"),
    [(401, {"error": "no"}, "client_error"), (400, {"error": "no"}, "client_error"), (302, {}, "client_error"), (503, {"error": "down"}, "server_error"), (500, {}, "server_error")],
)
def test_error_statuses_become_one_of_two_codes_and_redirects_are_not_followed(status: int, body: object, code: str) -> None:
    with serve_raw(reply_json(status, body)) as server:
        with pytest.raises(AiCallError) as caught:
            call(endpoint_for(server))

    assert caught.value.code == code
    assert len(server.requests) == 1  # 3xx도 따라가지 않는다


@pytest.mark.parametrize(
    "body",
    [b"not json", b"[]", b'{"choices": []}', b'{"choices": [{"message": 5}]}', b'{"choices": [{"message": {"content": 5}}]}', b'{"choices": [{"message": {"content": ["a"]}}]}'],
)
def test_a_body_that_cannot_be_read_is_bad_reply(body: bytes) -> None:
    with serve_raw(reply_json(200, body)) as server, pytest.raises(AiCallError) as caught:
        call(endpoint_for(server))

    assert caught.value.code == "bad_reply"


def test_null_content_is_an_empty_answer_and_length_marks_a_cut_answer() -> None:
    with serve_raw(reply_json(200, completion(None))) as server:
        thought_only = call(endpoint_for(server))
    with serve_raw(reply_json(200, completion('{"items": [{"n": 1', finish_reason="length", usage=False))) as server:
        cut = call(endpoint_for(server))

    assert (thought_only.content, thought_only.is_cut) == ("", False)
    assert (cut.is_cut, cut.prompt_tokens, cut.completion_tokens) == (True, None, None)


def test_an_answer_over_the_cap_is_bad_reply(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client, "MAX_REPLY_BYTES", 100)
    with serve_raw(reply_json(200, completion("x" * 500))) as server, pytest.raises(AiCallError) as caught:
        call(endpoint_for(server))

    assert caught.value.code == "bad_reply"


def test_nothing_listening_is_a_connection_error() -> None:
    with serve_raw(reply_json(200, {})) as server:
        endpoint = endpoint_for(server)
    with pytest.raises(AiCallError) as caught:  # 서버를 닫은 뒤의 포트
        call(endpoint)

    assert caught.value.code == "connection"


def test_a_slow_answer_times_out_and_the_socket_is_closed_so_the_server_sees_it() -> None:
    holder: list[RawServer] = []
    with serve_raw(hold_until_peer_closes(holder)) as server:
        holder.append(server)
        started = time.monotonic()
        with pytest.raises(AiCallError) as caught:
            call(endpoint_for(server), timeout=0.4)

        assert caught.value.code == "timeout"
        assert time.monotonic() - started < client.WAIT_MARGIN_SECONDS + 0.4 + 1.0
        assert server.peer_closed.wait(2.0)


def test_cancelling_the_call_closes_the_socket_within_a_second() -> None:
    holder: list[RawServer] = []

    async def scenario(server: RawServer) -> float:
        task = asyncio.create_task(call_chat(endpoint_for(server), MESSAGES, max_tokens=10, timeout=30))
        while not server.requests:  # 요청이 서버에 닿을 때까지
            await asyncio.sleep(0.01)
        cancelled_at = time.monotonic()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return cancelled_at

    with serve_raw(hold_until_peer_closes(holder)) as server:
        holder.append(server)
        cancelled_at = asyncio.run(scenario(server))

        assert server.peer_closed.wait(1.0)
        assert time.monotonic() - cancelled_at < 1.5


@pytest.mark.parametrize("base_url", ["", "ftp://host/v1", "file:///etc/passwd", "http://", "/v1", "http://host:notaport/v1"])
def test_a_bad_address_is_a_config_error_without_a_network_call(base_url: str) -> None:
    with pytest.raises(AiCallError) as caught:
        call(AiEndpoint("default", base_url, "m", TOKEN))

    assert caught.value.code == "config"


def test_the_error_carries_only_its_code_never_the_address_or_the_token() -> None:
    with serve_raw(reply_json(503, {"error": "http://internal-host.example/secret"})) as server:
        endpoint = endpoint_for(server)
        with pytest.raises(AiCallError) as caught:
            call(endpoint)

    assert str(caught.value) == "server_error"
    assert TOKEN not in repr(caught.value) and str(server.port) not in repr(caught.value)
    assert caught.value.__cause__ is None and caught.value.__context__ is None  # 트레이스백에 http.client 예외(주소가 든 글)가 따라오지 않는다


def test_endpoints_come_from_one_server_or_a_json_list_in_the_written_order() -> None:
    single = read_endpoints("", base_url="http://gw/v1", model="m1", token="t")
    many = read_endpoints(
        '[{"name": "a", "base_url": "http://a/v1", "token": "ta", "model": "m1", "models": ["m2", "m1"]}, {"name": "b", "base_url": "http://b/v1", "model": "m3"}]',
        base_url="ignored", model="ignored", token="ignored",
    )

    assert single == [AiEndpoint("default", "http://gw/v1", "m1", "t")]
    assert [(e.name, e.model, e.token) for e in many] == [("a", "m1", "ta"), ("a", "m2", "ta"), ("b", "m3", "")]
    assert read_endpoints("", base_url="", model="", token="") == []


@pytest.mark.parametrize("raw", ["{", "{}", '"x"', "[1]", '[{"name": "a"}]', '[{"base_url": "http://a"}]', '[{"name": "a", "base_url": "http://a", "models": "m"}]'])
def test_a_wrong_endpoint_list_is_bad_endpoints_without_echoing_the_value(raw: str) -> None:
    with pytest.raises(ValueError, match="^bad_endpoints$"):
        read_endpoints(raw, base_url="", model="", token="")


# --- 틀린 설정 · 접속 · 짧은 답 · 공인 주소 ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "base_url",
    ["http://[gw-host.example]/v1", "http://[gw-host/v1", "http://127.0.0.1:port/v1", "http://127.0.0.1:99999/v1", "http://gw..example/v1", "http://gw.example/한글", "http://gw.example/a b", " ", "http://u:pw@gw.example/v1", "http://" + "a" * 70 + ".example/v1"],
)
def test_a_wrongly_shaped_address_is_not_usable_and_never_raises(base_url: str) -> None:
    assert is_usable_url(base_url) is False
    with pytest.raises(AiCallError) as caught:
        call(AiEndpoint("d", base_url, "m", TOKEN))
    assert caught.value.code == "config" and caught.value.__context__ is None and (not base_url.strip() or base_url.strip() not in str(caught.value))


def test_good_addresses_are_usable() -> None:
    assert all(is_usable_url(url) for url in ("http://gw.example/v1", "https://10.0.0.5:8443/v1/", "http://[::1]:9/v1", "http://localhost"))


@pytest.mark.parametrize("token", ["<토큰 — 게이트웨이가 요구할 때만>", "abc\ndef", "tok\r\nX-Evil: 1", "토큰"])
def test_a_token_that_cannot_be_a_header_value_is_not_usable_and_the_call_fails_as_config_not_a_crash(token: str) -> None:
    holder: list[RawServer] = []
    with serve_raw(reply_json(200, completion("{}"))) as server:
        holder.append(server)
        with pytest.raises(AiCallError) as caught:
            call(endpoint_for(server, token=token))

    assert is_usable_token(token) is False
    assert caught.value.code == "config" and str(caught.value) == "config" and caught.value.__suppress_context__  # 트레이스백에 헤더 값이 든 ValueError가 안 따라온다
    assert server.requests == []  # 보내기 전에 멈췄다


def test_a_usable_token_includes_empty() -> None:
    assert not is_usable_token("abc def")  # 헤더로는 가지만 빈칸이 든 토큰은 붙여 넣다 틀린 것이라 설정에서 거른다
    assert is_usable_token("") and is_usable_token("  ") and is_usable_token("tok-123_abc.DEF~")


def test_a_connect_timeout_is_a_connection_error_not_a_slow_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(self: http.client.HTTPConnection) -> None:
        raise TimeoutError("timed out")

    monkeypatch.setattr(http.client.HTTPConnection, "connect", refuse)

    with pytest.raises(AiCallError) as caught:
        call(AiEndpoint("d", "http://gw.example/v1", "m", TOKEN))

    assert caught.value.code == "connection"


def test_a_reply_cut_short_of_its_content_length_is_a_connection_error() -> None:
    def cut(conn, _request) -> None:  # noqa: ANN001 -- 시험용 가짜 서버의 손잡이
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 5000\r\nConnection: close\r\n\r\n" + b'{"choices": [')

    with serve_raw(cut) as server, pytest.raises(AiCallError) as caught:
        call(endpoint_for(server))

    assert caught.value.code == "connection"


def test_a_chunked_reply_cut_off_is_a_connection_error() -> None:
    def cut(conn, _request) -> None:  # noqa: ANN001
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\nd\r\n" + b'{"choices": [\r\n')

    with serve_raw(cut) as server, pytest.raises(AiCallError) as caught:
        call(endpoint_for(server))

    assert caught.value.code == "connection"


@pytest.mark.parametrize("close_header", [True, False])
def test_the_socket_is_closed_when_the_reply_trips_the_cap_midway(monkeypatch: pytest.MonkeyPatch, close_header: bool) -> None:
    monkeypatch.setattr(client, "MAX_REPLY_BYTES", 1000)
    closed = []

    def drip(conn, _request) -> None:  # noqa: ANN001
        extra = b"Connection: close\r\n" if close_header else b""
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 1000000\r\n" + extra + b"\r\n" + b"x" * 5000)
        conn.settimeout(5)
        try:
            while conn.recv(1024):
                pass
        except OSError:
            pass
        closed.append(True)

    with serve_raw(drip) as server, pytest.raises(AiCallError) as caught:
        call(endpoint_for(server))
        deadline = time.monotonic() + 2
        while not closed and time.monotonic() < deadline:
            time.sleep(0.02)

    assert caught.value.code == "bad_reply" and closed == [True]


@pytest.mark.parametrize(
    ("address", "expected"),
    [("8.8.8.8", True), ("1.1.1.1", True), ("2001:4860:4860::8888", True), ("::ffff:8.8.8.8", True), ("10.1.2.3", False), ("172.16.0.1", False), ("192.168.1.1", False), ("127.0.0.1", False), ("169.254.1.1", False),
     ("100.64.0.1", False), ("::1", False), ("fd00::1", False), ("fe80::1%en0", False), ("::ffff:10.0.0.1", False), ("gw.example", False), ("", False)],
)
def test_public_addresses_are_told_from_internal_ones(address: str, expected: bool) -> None:
    assert is_public_address(address) is expected


def test_a_public_peer_stops_the_call_before_any_text_is_sent_unless_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client, "is_public_address", lambda _address: True)  # 127.0.0.1을 공인 주소로 본 것으로
    with serve_raw(reply_json(200, completion('{"items": []}'))) as server:
        with pytest.raises(AiCallError) as caught:
            call(endpoint_for(server))
        stopped_requests = list(server.requests)
        monkeypatch.setattr(settings, "ai_allow_public_address", True)
        allowed = call(endpoint_for(server))

    assert caught.value.code == "public_address" and stopped_requests == []
    assert allowed.content == '{"items": []}'
