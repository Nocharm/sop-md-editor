"""HR 웹훅 클라이언트 — 요청 꼴 · 행 읽기 · 실패 까닭(주소 · 키가 실리지 않는다) · 응답 상한. HTTP 경계만 가짜."""

import asyncio
import email.message
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from app.hr import client as hr_client
from app.hr.client import HrSourceError, fetch_all_employees, fetch_departments, fetch_employee_rows
from app.models import Department, Employee
from app.settings import settings
from tests.hr import HR_TOKEN, HR_URL, FakeHr, FakeResponse, department_row, employee_row


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeHr]:
    hr = FakeHr()
    monkeypatch.setattr(hr_client, "_urlopen", hr)
    monkeypatch.setattr(settings, "n8n_hr_url", HR_URL)
    monkeypatch.setattr(settings, "n8n_hr_token", HR_TOKEN)
    yield hr


def fail_with(monkeypatch: pytest.MonkeyPatch, error: BaseException) -> None:
    def raising(_request: urllib.request.Request, timeout: float) -> FakeResponse:
        raise error

    monkeypatch.setattr(hr_client, "_urlopen", raising)


def read_reason(work: Any) -> HrSourceError:
    with pytest.raises(HrSourceError) as caught:
        asyncio.run(work)
    return caught.value


def test_all_employees_request_is_a_json_post_with_the_api_key(fake: FakeHr) -> None:
    fake.employees = [employee_row("hr.a")]

    asyncio.run(fetch_all_employees())

    request = fake.requests[0]
    assert (request.get_method(), request.full_url) == ("POST", HR_URL)
    assert request.get_header("Content-type") == "application/json"
    assert request.get_header("X-api-key") == HR_TOKEN
    assert fake.bodies == [{"kind": "employees", "status": "all"}]


def test_employee_rows_are_read_and_bad_rows_counted(fake: FakeHr) -> None:
    fake.employees = [
        employee_row("hr.a", name="  Alpha  ", nameKo="", deptCode=None),
        "not an object",
        employee_row("", name="no id"),
        employee_row("x" * 101),
        {"loginId": 7},
    ]

    feed = asyncio.run(fetch_all_employees())

    assert (feed.count, feed.received, feed.skipped) == (5, 5, 4)
    row = feed.rows[0]
    assert (row.login_id, row.name, row.name_ko, row.dept_code, row.status) == ("hr.a", "Alpha", None, None, "active")


def test_department_level_must_be_an_integer(fake: FakeHr) -> None:
    fake.departments = [department_row("D1", level=2), department_row("D2", level=True), department_row("D3", level="3")]

    feed = asyncio.run(fetch_departments())

    assert [(row.dept_code, row.level) for row in feed.rows] == [("D1", 2), ("D2", None), ("D3", None)]
    assert fake.bodies == [{"kind": "departments"}]


def test_single_lookup_keeps_only_the_exact_login_id(monkeypatch: pytest.MonkeyPatch, fake: FakeHr) -> None:
    def answering(request: urllib.request.Request, timeout: float) -> FakeResponse:
        fake.requests.append(request)
        body = b'{"count": 2, "rows": [{"loginId": "hr.a"}, {"loginId": "hr.ab"}]}'
        return FakeResponse(body)

    monkeypatch.setattr(hr_client, "_urlopen", answering)

    rows = asyncio.run(fetch_employee_rows("hr.a"))

    assert [row.login_id for row in rows] == ["hr.a"]
    assert fake.bodies == [{"kind": "employees", "loginId": "hr.a"}]


def test_count_may_be_a_digit_string_or_missing(monkeypatch: pytest.MonkeyPatch, fake: FakeHr) -> None:
    fake.employees = [employee_row("hr.a")]
    fake.employee_count = "1"
    assert asyncio.run(fetch_all_employees()).count == 1

    monkeypatch.setattr(hr_client, "_urlopen", lambda _request, timeout: FakeResponse(b'{"rows": []}'))
    assert asyncio.run(fetch_all_employees()).count is None


def test_http_error_reason_is_the_status_only(monkeypatch: pytest.MonkeyPatch, fake: FakeHr) -> None:
    fail_with(monkeypatch, urllib.error.HTTPError(HR_URL, 500, "boom " + HR_TOKEN, email.message.Message(), None))

    error = read_reason(fetch_all_employees())

    assert error.reason == "HTTP 500"
    assert HR_URL not in str(error) and HR_TOKEN not in str(error)
    assert error.__cause__ is None and error.__suppress_context__  # 트레이스백에 주소가 든 urllib 예외를 싣지 않는다


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (urllib.error.URLError(ConnectionRefusedError(61, "refused")), "ConnectionRefusedError"),
        (urllib.error.URLError("no host " + HR_URL), "URLError"),
        (TimeoutError("timed out"), "TimeoutError"),
        (ConnectionResetError(), "ConnectionResetError"),
    ],
)
def test_transport_error_reason_is_the_class_name(
    monkeypatch: pytest.MonkeyPatch, fake: FakeHr, error: BaseException, reason: str
) -> None:
    fail_with(monkeypatch, error)

    assert read_reason(fetch_departments()).reason == reason


def test_a_slow_answer_times_out(monkeypatch: pytest.MonkeyPatch, fake: FakeHr) -> None:
    monkeypatch.setattr(hr_client, "HR_DEPARTMENTS_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(hr_client, "WAIT_MARGIN_SECONDS", 0.05)

    def sleeping(_request: urllib.request.Request, timeout: float) -> FakeResponse:
        time.sleep(0.25)
        return FakeResponse(b'{"count": 0, "rows": []}')

    monkeypatch.setattr(hr_client, "_urlopen", sleeping)

    assert read_reason(fetch_departments()).reason == "TimeoutError"


@pytest.mark.parametrize(
    "body",
    [b"{not json", b"[1, 2]", b'{"count": 1, "rows": {"loginId": "hr.a"}}', b'{"count": "many", "rows": []}', b"[" * 100_000],
)
def test_malformed_answer_is_bad_payload(monkeypatch: pytest.MonkeyPatch, fake: FakeHr, body: bytes) -> None:
    monkeypatch.setattr(hr_client, "_urlopen", lambda _request, timeout: FakeResponse(body))

    assert read_reason(fetch_all_employees()).reason == "bad_payload"


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://hr.test/x", "http://", "hr.test/webhook", "http://[bad/webhook"])
def test_only_http_urls_are_called(monkeypatch: pytest.MonkeyPatch, fake: FakeHr, url: str) -> None:
    monkeypatch.setattr(settings, "n8n_hr_url", url)

    assert read_reason(fetch_all_employees()).reason == "bad_url"
    assert fake.requests == []


def test_answer_over_the_size_cap_is_refused(monkeypatch: pytest.MonkeyPatch, fake: FakeHr) -> None:
    monkeypatch.setattr(hr_client, "MAX_RESPONSE_BYTES", 32)
    monkeypatch.setattr(hr_client, "READ_CHUNK_BYTES", 8)
    body = b'{"count": 0, "rows": [], "padding": "' + b"x" * 64 + b'"}'

    monkeypatch.setattr(hr_client, "_urlopen", lambda _request, timeout: FakeResponse(body, content_length=str(len(body))))
    assert read_reason(fetch_all_employees()).reason == "bad_payload"  # 머리의 길이로 바로

    monkeypatch.setattr(hr_client, "_urlopen", lambda _request, timeout: FakeResponse(body))
    assert read_reason(fetch_all_employees()).reason == "bad_payload"  # 머리 없이 읽다가


def test_key_length_limits_match_the_columns() -> None:
    assert hr_client.MAX_LOGIN_ID_CHARS == Employee.__table__.c.login_id.type.length
    assert hr_client.MAX_DEPT_CODE_CHARS == Department.__table__.c.dept_code.type.length


class _RedirectHandler(BaseHTTPRequestHandler):
    hits: list[str] = []

    def do_POST(self) -> None:  # 이름은 http.server가 부르는 꼴
        _RedirectHandler.hits.append(self.path)
        self.send_response(302)
        self.send_header("Location", "/elsewhere")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *_args: Any) -> None:
        pass  # 시험 출력에 요청 줄을 찍지 않는다


def test_redirects_are_not_followed(monkeypatch: pytest.MonkeyPatch) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _RedirectHandler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    _RedirectHandler.hits = []
    monkeypatch.setattr(settings, "n8n_hr_url", f"http://127.0.0.1:{server.server_port}/webhook/hr")
    monkeypatch.setattr(settings, "n8n_hr_token", HR_TOKEN)
    try:
        error = read_reason(fetch_departments())
    finally:
        server.shutdown()
        server.server_close()

    assert error.reason == "HTTP 302"
    assert _RedirectHandler.hits == ["/webhook/hr"]  # 키를 들고 다른 곳으로 가지 않았다


TRICKLE_BYTES = 40
TRICKLE_GAP_SECONDS = 0.1  # 바이트 사이 — 소켓 기한(recv 한 번마다)보다 짧아 소켓은 끊지 않는다


class _TrickleHandler(BaseHTTPRequestHandler):
    """머리는 바로, 몸은 조금씩 — Content-Length를 다 채우는 데 4초 걸리는 상대."""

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

    def log_message(self, *_args: Any) -> None:
        pass


def test_a_trickling_answer_stops_at_the_overall_deadline() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _TrickleHandler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/webhook/hr"
    started = time.monotonic()
    try:
        with pytest.raises(HrSourceError) as caught:
            hr_client._post_blocking(url, HR_TOKEN, {"kind": "departments"}, 0.3)
        elapsed = time.monotonic() - started
    finally:
        server.shutdown()
        server.server_close()

    assert caught.value.reason == "TimeoutError"
    # 덩이 하나(Content-Length까지)가 찰 때까지 recv를 거듭하면 4초 — 작업 스레드가 기한 뒤에도 남아 기본 executor를 잡는다
    assert elapsed < 2.0
