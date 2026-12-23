"""EQUIS 웹훅 클라이언트 — 요청 꼴 · 응답 꼴 · 거절 · 다시 하기 · 전체 기한. HTTP 경계만 가짜이고, 흘리는 응답과 다른 곳으로 보내는 응답은 진짜 HTTP로 본다."""

import asyncio
import email.message
import json
import logging
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from app.equis import client as equis_client
from app.equis.client import EquisUnavailable, fetch_rows
from app.settings import settings
from tests.equis import QUERY_URL, SCHEMA, SECRETS, TABLE, FakeEquis, build_query, make_effective, make_raw, read_logs
from tests.hr import FakeResponse

NUMBER = "SOP-EQ-0001"
FILTERED = build_query(NUMBER)


def fetch(number: str = NUMBER) -> list[str]:
    return [row.version_text for row in asyncio.run(fetch_rows(number))]


def read_failure(number: str = NUMBER) -> EquisUnavailable:
    with pytest.raises(EquisUnavailable) as caught:
        asyncio.run(fetch_rows(number))
    return caught.value


def test_the_request_asks_for_one_number_in_both_the_new_and_the_old_fields(webhook: FakeEquis) -> None:
    webhook.rows = [make_effective(NUMBER)]

    assert fetch() == ["4.0"]

    [request] = webhook.requests
    assert (request.get_method(), request.full_url, request.get_header("Content-type")) == ("POST", QUERY_URL, "application/json")
    assert webhook.bodies == [{
        "kind": "table_preview", "schema": SCHEMA, "table": TABLE, "limit": 500,
        "filters": [{"column": "DOC_DOCUMENT_NUMBER", "op": "eq", "value": NUMBER}],
        "filter_column": "DOC_DOCUMENT_NUMBER", "filter_value": NUMBER, "filter_mode": "exact",
    }]  # fmt: skip


@pytest.mark.parametrize(
    ("answer", "versions"),
    [
        ({"query": FILTERED, "rows": [make_raw(NUMBER, "3.0", "Superseded"), make_effective(NUMBER)]}, ["3.0", "4.0"]),
        ([{"query": FILTERED, "rows": [make_effective(NUMBER)]}], ["4.0"]),
        ({"rows": [make_effective(NUMBER)]}, ["4.0"]),
        ([make_raw(NUMBER, "3.0", "Superseded"), make_effective(NUMBER)], ["3.0", "4.0"]),
        ([make_effective(NUMBER)], ["4.0"]),
        ({"query": FILTERED, "rows": []}, []),
        ({"query": FILTERED, "rows": [{}]}, []),
        ([{}], []),
        ([], []),
    ],
)
def test_every_answer_shape_of_the_webhook_is_read(webhook: FakeEquis, answer: object, versions: list[str]) -> None:
    webhook.replies = [answer]

    assert fetch() == versions


@pytest.mark.parametrize(
    "answer",
    [
        {"query": "SELECT TOP 500 * FROM [x].[y]", "rows": [make_effective(NUMBER)]},
        {"query": "SELECT TOP 500 * FROM [x].[y]", "rows": []},
        {"query": FILTERED, "rows": [make_effective("SOP-ZZ-0009"), make_effective(NUMBER)]},
        [make_effective("SOP-ZZ-0009"), make_effective("SOP-ZZ-0010")],
    ],
)
def test_an_answer_that_was_not_filtered_is_never_read_as_not_in_equis(webhook: FakeEquis, answer: object) -> None:
    webhook.replies = [answer, answer]

    assert read_failure().reason == "not_filtered"


@pytest.mark.parametrize(
    "answer",
    [
        b"{not json", b"", b"[" * 100_000, "text", {"message": "Error in workflow"}, {"query": FILTERED, "rows": None}, {"query": FILTERED, "rows": {"a": 1}},
        {"query": FILTERED, "rows": [{"DOC_DOCUMENT_NUMBER": NUMBER}, {"other": "columns"}]},
    ],
)  # fmt: skip
def test_an_answer_we_cannot_read_is_bad_payload(webhook: FakeEquis, answer: object) -> None:
    webhook.replies = [answer, answer]

    assert read_failure().reason == "bad_payload"


def test_rows_we_cannot_read_are_skipped_and_only_counted_in_the_log(webhook: FakeEquis, caplog: pytest.LogCaptureFixture) -> None:
    webhook.rows = [make_effective(NUMBER), make_raw(NUMBER, "A", "Draft")]

    with caplog.at_level(logging.DEBUG):
        assert fetch() == ["4.0"]

    assert "received=2 read=1" in caplog.text
    assert not [secret for secret in (*SECRETS, NUMBER) if secret in read_logs(caplog)]


@pytest.mark.parametrize("number", ["", "sop-eq-0001", " SOP-EQ-0001", "SOP'; DROP TABLE X--", "문서-001", "A" * 101])
def test_only_a_clean_document_number_leaves_the_server(webhook: FakeEquis, number: str) -> None:
    assert read_failure(number).reason == "bad_number"
    assert webhook.requests == []


@pytest.mark.parametrize(("name", "value"), [("n8n_query_url", ""), ("n8n_query_url", "file:///etc/passwd"), ("equis_edw_table", "NO_SCHEMA")])
def test_nothing_is_sent_when_the_lookup_is_off(webhook: FakeEquis, monkeypatch: pytest.MonkeyPatch, name: str, value: str) -> None:
    monkeypatch.setattr(settings, name, value)

    assert read_failure().reason == "not_configured"
    assert webhook.requests == []


def test_an_http_error_is_its_status_only(webhook: FakeEquis) -> None:
    webhook.error = urllib.error.HTTPError(QUERY_URL, 503, "boom " + QUERY_URL, email.message.Message(), None)

    error = read_failure()

    assert (error.reason, str(error)) == ("HTTP 503", "HTTP 503")
    assert error.__cause__ is None and error.__suppress_context__  # 트레이스백에 주소가 든 urllib 예외를 싣지 않는다


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (urllib.error.URLError(ConnectionRefusedError(61, "refused")), "ConnectionRefusedError"),
        (urllib.error.URLError("no host " + QUERY_URL), "URLError"),
        (TimeoutError("timed out"), "TimeoutError"),
        (ConnectionResetError(), "ConnectionResetError"),
    ],
)
def test_a_transport_error_is_its_class_name(webhook: FakeEquis, error: BaseException, reason: str) -> None:
    webhook.error = error

    assert read_failure().reason == reason


def test_one_failure_is_tried_again(webhook: FakeEquis) -> None:
    webhook.replies = [ConnectionResetError(), {"query": FILTERED, "rows": [make_effective(NUMBER)]}]

    assert fetch() == ["4.0"]
    assert webhook.numbers == [NUMBER, NUMBER]


def test_two_failures_end_the_lookup_with_the_last_reason(webhook: FakeEquis, caplog: pytest.LogCaptureFixture) -> None:
    webhook.replies = [ConnectionResetError(), {"message": "Error in workflow"}, {"query": FILTERED, "rows": []}]

    with caplog.at_level(logging.DEBUG):
        assert read_failure().reason == "bad_payload"

    assert len(webhook.requests) == 2
    assert "ConnectionResetError" in caplog.text and not [secret for secret in (*SECRETS, NUMBER) if secret in read_logs(caplog)]


def test_a_slow_failure_leaves_no_time_to_try_again(webhook: FakeEquis, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(equis_client, "EQUIS_TIMEOUT_SECONDS", 1.1)

    def answer_late(request: urllib.request.Request, timeout: float) -> FakeResponse:
        time.sleep(0.2)
        return webhook(request, timeout)

    monkeypatch.setattr(equis_client, "_urlopen", answer_late)
    webhook.error = ConnectionResetError()

    assert read_failure().reason == "ConnectionResetError"
    assert len(webhook.requests) == 1  # 기한은 조회 하나의 것 — 다시 하기가 기다림을 두 배로 만들지 않는다


def test_a_webhook_that_hangs_frees_the_person_waiting(webhook: FakeEquis, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(equis_client, "EQUIS_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(equis_client, "WAIT_MARGIN_SECONDS", 0.05)
    webhook.gate = threading.Event()
    started = time.monotonic()
    try:
        assert read_failure().reason == "TimeoutError"
        assert time.monotonic() - started < 1.0
    finally:
        webhook.gate.set()


def test_waiting_for_the_webhook_uses_threads_of_its_own(webhook: FakeEquis) -> None:
    fetch()

    assert all(name.startswith("equis") for name in webhook.threads)  # asyncio의 기본 스레드는 PDF 조판과 함께 쓴다 — 다 차면 확정이 기다린다


def test_an_answer_over_the_size_cap_is_refused(webhook: FakeEquis, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(equis_client, "MAX_RESPONSE_BYTES", 32)
    monkeypatch.setattr(equis_client, "READ_CHUNK_BYTES", 8)
    body = json.dumps({"query": FILTERED, "rows": []}).encode()

    monkeypatch.setattr(equis_client, "_urlopen", lambda _request, timeout: FakeResponse(body, content_length=str(len(body))))
    assert read_failure().reason == "bad_payload"  # 머리의 길이로 바로

    monkeypatch.setattr(equis_client, "_urlopen", lambda _request, timeout: FakeResponse(body))
    assert read_failure().reason == "bad_payload"  # 머리 없이 읽다가


@contextmanager
def serve(handler: type[BaseHTTPRequestHandler]) -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/webhook/query"
    finally:
        server.shutdown()
        server.server_close()


class _QuietHandler(BaseHTTPRequestHandler):
    hits: list[str] = []

    def log_message(self, *_args: Any) -> None:
        pass  # 시험 출력에 요청 줄을 찍지 않는다


class _RedirectHandler(_QuietHandler):
    def do_POST(self) -> None:  # 이름은 http.server가 부르는 꼴
        self.hits.append(self.path)
        self.send_response(302)
        self.send_header("Location", "/elsewhere")
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_GET = do_POST


def test_redirects_are_not_followed(monkeypatch: pytest.MonkeyPatch, webhook: FakeEquis) -> None:
    monkeypatch.setattr(equis_client, "_urlopen", equis_client._OPENER.open)
    _QuietHandler.hits.clear()
    with serve(_RedirectHandler) as url:
        monkeypatch.setattr(settings, "n8n_query_url", url)

        assert read_failure().reason == "HTTP 302"

    assert set(_QuietHandler.hits) == {"/webhook/query"}


TRICKLE_BYTES = 40
TRICKLE_GAP_SECONDS = 0.1  # 바이트 사이 — 소켓 기한(recv 한 번마다)보다 짧아 소켓은 끊지 않는다


class _TrickleHandler(_QuietHandler):
    """머리는 바로, 몸은 조금씩 — 다 받으려면 4초 걸리는 상대."""

    def do_POST(self) -> None:  # 이름은 http.server가 부르는 꼴
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(TRICKLE_BYTES))
        self.end_headers()
        try:
            for _ in range(TRICKLE_BYTES):
                self.wfile.write(b" ")
                time.sleep(TRICKLE_GAP_SECONDS)
        except OSError:
            pass  # 클라이언트가 기한에 끊었다


def test_a_trickling_answer_stops_at_the_overall_deadline(webhook: FakeEquis, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(equis_client, "_urlopen", equis_client._OPENER.open)
    with serve(_TrickleHandler) as url:
        monkeypatch.setattr(settings, "n8n_query_url", url)
        started = time.monotonic()
        with pytest.raises(EquisUnavailable) as caught:
            equis_client._fetch_blocking(NUMBER, 0.3)
        elapsed = time.monotonic() - started

    assert caught.value.reason == "TimeoutError"
    assert elapsed < 2.0  # 스레드가 기한 뒤에도 남아 자리를 잡지 않는다
