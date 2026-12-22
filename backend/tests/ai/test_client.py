"""app/ai/client.py — 진짜 소켓에서: 200 · 401 · 503 · 깨진 본문 · null · 잘림 · 상한 · 기한 · 취소하면 받는 쪽이 끊김을 봄 · 예외에 주소 · 토큰이 없음."""

import asyncio
import time

import pytest

from app.ai import client
from app.ai.client import AiCallError, AiEndpoint, call_chat, read_endpoints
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
