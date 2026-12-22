"""n8n HR 웹훅 클라이언트 — 요청 셋(직원 전부 · 부서 · 한 사람)과 응답 행 읽기, 표준 라이브러리만(설계 S1 · S2).

계약(sop-archivist와 같은 웹훅): POST JSON + 헤더 X-API-Key, 응답 {count, rows}. 부분 검색은 없다 — 한 사람은 loginId가 똑같은 행만.
실패는 모두 HrSourceError(reason) 하나이고 reason은 "HTTP <상태>" · 예외 클래스 이름 · "bad_payload" · "bad_url"뿐이다 — 웹훅 주소 · 키 ·
응답 글은 예외 · 로그 · 기록 어디에도 싣지 않는다(urllib 예외 글과 트레이스백에는 주소가 실린다 — 그래서 from None).
"""
# 출처: sop-archivist backend/app/hr/client.py (2026-12-22 복사 후 수정 — httpx2 대신 urllib, 조직 단계 없음, 응답 상한)

import asyncio
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from http.client import HTTPException
from typing import Any, Generic, TypeVar

from app.settings import settings

HR_ALL_TIMEOUT_SECONDS = 180.0  # 직원 전부 — sop-archivist 기준 약 6,000명 · 3MB · 몇 초, 웹훅 계약의 상한
HR_DEPARTMENTS_TIMEOUT_SECONDS = 60.0
HR_SINGLE_TIMEOUT_SECONDS = 10.0  # 로그인 길(/api/me) — 넘으면 이름만 빈 채 응답한다
WAIT_MARGIN_SECONDS = 1.0  # 스레드가 제 기한으로 끝낼 틈 — 넘기면 부르는 쪽이 먼저 TimeoutError로 풀린다
# 응답 상한(바이트) — 넘으면 bad_payload. 응답은 지키는 문보다 먼저 풀리고, 풀면 행이 작을수록 커져 바이트의 약 16 ~ 25배라(작은 행
# 16 MiB → 행 객체까지 RSS +253 MiB, 64 MiB → 1.6 GiB 실측) backend 메모리 상한(compose 1G)의 절반 안에 들게 — 전 직원 응답(약 3 MB)의
# 다섯 배. 올리려면 backend 메모리도 함께(tests/test_deploy_config.py가 대조한다)
MAX_RESPONSE_BYTES = 16 * 1024 * 1024
READ_CHUNK_BYTES = 256 * 1024
MAX_LOGIN_ID_CHARS = 100  # employees.login_id String(100) — 넘는 행은 읽지 않은 행으로 센다(tests/hr/test_client.py가 대조)
MAX_DEPT_CODE_CHARS = 100  # departments.dept_code String(100)
ALLOWED_SCHEMES = ("http", "https")  # file: · ftp: 같은 다른 urllib 처리기는 열지 않는다


class HrSourceError(Exception):
    """HR 원천 실패 — reason은 위 넷 가운데 하나(주소 · 키 · 응답 글 없음)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class HrEmployeeRow:
    login_id: str
    status: str | None  # None = 피드에 없음 → 있는 행은 저장된 재직 여부를 지키고, 새 행은 재직(plan.read_employee_values)
    name: str | None  # None = 피드에 없거나 빈 칸 → 저장된 값을 지킨다
    name_ko: str | None
    dept_code: str | None
    department: str | None
    department_ko: str | None


@dataclass(frozen=True)
class HrDepartmentRow:
    dept_code: str
    name: str | None
    name_ko: str | None
    parent_dept_code: str | None  # None = 꼭대기 — has_parent_field일 때만 쓴다
    level: int | None
    has_parent_field: bool  # parentDeptCode가 글이나 null로 왔다 — 키가 없거나 다른 꼴이면 저장된 상위 부서를 지킨다


RowT = TypeVar("RowT")


@dataclass(frozen=True)
class HrFeed(Generic[RowT]):
    count: int | None  # 응답 머리의 count — 없으면 None(개수 문을 걸 수 없다)
    received: int  # 받은 행 수(못 읽은 행 포함) — count와 견준다
    rows: list[RowT]  # 읽은 행, 피드 차례
    skipped: int  # 못 읽은 행(객체가 아님 · 키 없음 · 키가 너무 김)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """3xx를 따라가지 않는다 — 따라가면 X-API-Key가 다른 곳으로 갈 수 있다. 3xx는 HTTPError("HTTP 30x")로 끝난다."""

    def redirect_request(self, *_args: Any, **_kwargs: Any) -> None:
        return None


# 프록시를 쓰지 않는다(빈 ProxyHandler) — 같은 사내망의 n8n이고, 컨테이너에 env 프록시가 들어와도 키를 프록시로 보내지 않는다
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
# HTTP 경계 — 시험이 이 이름을 바꿔 끼운다(요청 객체 · 기한을 받아 응답을 돌려준다)
_urlopen = _OPENER.open


def _clean(value: object) -> str | None:
    """글 칸 — 글이 아니거나 공백뿐이면 None(loginId 밖의 칸은 모두 null일 수 있는 계약)."""
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    return stripped or None


def parse_employee_row(row: object) -> HrEmployeeRow | None:
    """직원 행 — 객체가 아니거나 loginId가 없거나 너무 길면 None(부르는 쪽이 건너뛴 행으로 센다)."""
    if not isinstance(row, dict):
        return None
    login_id = _clean(row.get("loginId"))
    if login_id is None or len(login_id) > MAX_LOGIN_ID_CHARS:
        return None
    return HrEmployeeRow(
        login_id=login_id,
        status=_clean(row.get("status")),
        name=_clean(row.get("name")),
        name_ko=_clean(row.get("nameKo")),
        dept_code=_clean(row.get("deptCode")),
        department=_clean(row.get("department")),
        department_ko=_clean(row.get("departmentKo")),
    )


def parse_department_row(row: object) -> HrDepartmentRow | None:
    """부서 행 — deptCode가 없거나 너무 길면 None. level은 정수일 때만(참 · 거짓 · 글은 None).

    상위 부서는 "키 없음"과 "null"을 가른다 — null(빈 글)은 HR에서 꼭대기라는 뜻이고, 키가 없거나 글이 아닌 값은 피드가
    말하지 않은 것이다(키를 빠뜨리거나 이름을 바꾼 피드 하나가 모든 부서를 꼭대기로 올리지 않게, 설계 S6).
    """
    if not isinstance(row, dict):
        return None
    dept_code = _clean(row.get("deptCode"))
    if dept_code is None or len(dept_code) > MAX_DEPT_CODE_CHARS:
        return None
    level = row.get("level")
    parent = row.get("parentDeptCode")
    return HrDepartmentRow(
        dept_code=dept_code,
        name=_clean(row.get("name")),
        name_ko=_clean(row.get("nameKo")),
        parent_dept_code=_clean(parent),
        level=level if isinstance(level, int) and not isinstance(level, bool) else None,
        has_parent_field="parentDeptCode" in row and (parent is None or isinstance(parent, str)),
    )


def _read_count(body: dict[str, Any]) -> int | None:
    raw = body.get("count")
    if raw is None:
        return None
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    if isinstance(raw, str) and raw.strip().isdigit():
        return int(raw.strip())
    raise HrSourceError("bad_payload")


def read_feed(body: dict[str, Any], parse: Callable[[object], RowT | None]) -> HrFeed[RowT]:
    """응답 {count, rows} → 피드. rows가 없으면 빈 목록(빈 피드 문이 막는다), 목록이 아니면 bad_payload."""
    raw_rows = body.get("rows")
    if raw_rows is None:
        raw_rows = []
    if not isinstance(raw_rows, list):
        raise HrSourceError("bad_payload")
    parsed = [parse(row) for row in raw_rows]
    rows = [row for row in parsed if row is not None]
    return HrFeed(count=_read_count(body), received=len(raw_rows), rows=rows, skipped=len(raw_rows) - len(rows))


def _read_capped(response: Any, deadline: float) -> bytes:
    """응답 몸을 상한까지 — 넘으면 bad_payload, 전체 기한을 넘기면 TimeoutError(소켓 기한은 recv 한 번마다라 느린 응답을 못 막는다).

    read1은 recv 한 번이면 돌아온다 — read(n)는 n바이트(또는 Content-Length)가 찰 때까지 recv를 거듭해, 조금씩 흘리는 상대에게는
    기한을 덩이 사이에서만 보게 되고 작업 스레드가 기한 뒤에도 남아 PDF · 백업과 함께 쓰는 기본 executor를 잡는다.
    """
    length = response.headers.get("Content-Length")
    if length is not None and length.strip().isdigit() and int(length) > MAX_RESPONSE_BYTES:
        raise HrSourceError("bad_payload")
    chunks: list[bytes] = []
    total = 0
    while chunk := response.read1(READ_CHUNK_BYTES):
        total += len(chunk)
        if total > MAX_RESPONSE_BYTES:
            raise HrSourceError("bad_payload")
        if time.monotonic() > deadline:
            raise TimeoutError
        chunks.append(chunk)
    return b"".join(chunks)


def _name_url_error(exc: urllib.error.URLError) -> str:
    """URLError는 까닭(연결 거절 · 기한 · 이름 풀기 실패)을 안에 싸서 온다 — 그 클래스 이름이 더 말해 준다."""
    return type(exc.reason).__name__ if isinstance(exc.reason, BaseException) else "URLError"


def _post_blocking(url: str, token: str, payload: dict[str, str], timeout: float) -> object:
    """스레드에서 — POST JSON, 응답을 상한까지 읽어 JSON으로 푼다."""
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json", "X-API-Key": token},
    )
    deadline = time.monotonic() + timeout
    try:
        with _urlopen(request, timeout=timeout) as response:
            body = _read_capped(response, deadline)
    except urllib.error.HTTPError as exc:  # URLError의 하위 — 먼저 잡는다
        exc.close()
        raise HrSourceError(f"HTTP {exc.code}") from None
    except urllib.error.URLError as exc:
        raise HrSourceError(_name_url_error(exc)) from None
    except (OSError, HTTPException, ValueError) as exc:  # TimeoutError · ConnectionResetError · IncompleteRead · 이름 풀기 UnicodeError …
        raise HrSourceError(type(exc).__name__) from None
    try:
        return json.loads(body)
    except (ValueError, RecursionError):  # 깨진 JSON · 너무 깊은 중첩
        raise HrSourceError("bad_payload") from None


async def post_hr(payload: dict[str, str], timeout: float) -> dict[str, Any]:
    """웹훅 한 번 — 응답 JSON 객체. 주소는 http · https만, 그 밖은 bad_url(요청을 보내지 않는다)."""
    url, token = settings.n8n_hr_url.strip(), settings.n8n_hr_token.strip()
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:  # "http://[bad/…" 같은 꼴 — 예외 글에 주소가 실리고, 그대로 올리면 로그인 길이 500이 된다
        raise HrSourceError("bad_url") from None
    if parts.scheme not in ALLOWED_SCHEMES or not parts.netloc:
        raise HrSourceError("bad_url")
    try:
        # 스레드는 소켓 기한까지 남을 수 있지만, 부르는 쪽(로그인 길)은 이 기한 뒤에 풀린다
        body = await asyncio.wait_for(asyncio.to_thread(_post_blocking, url, token, payload, timeout), timeout + WAIT_MARGIN_SECONDS)
    except TimeoutError:
        raise HrSourceError("TimeoutError") from None
    if not isinstance(body, dict):
        raise HrSourceError("bad_payload")
    return body


async def fetch_all_employees() -> HrFeed[HrEmployeeRow]:
    """직원 전부(떠난 사람 포함, status=all) — count와 행 수 대조 · 빈 피드는 서비스의 지키는 문이 본다."""
    return read_feed(await post_hr({"kind": "employees", "status": "all"}, HR_ALL_TIMEOUT_SECONDS), parse_employee_row)


async def fetch_departments() -> HrFeed[HrDepartmentRow]:
    return read_feed(await post_hr({"kind": "departments"}, HR_DEPARTMENTS_TIMEOUT_SECONDS), parse_department_row)


async def fetch_employee_rows(login_id: str) -> list[HrEmployeeRow]:
    """한 사람 — loginId가 똑같은 행만(비슷한 id가 섞여 와도 버린다). 여럿이면 고르는 것은 서비스(재직 행 먼저)."""
    feed = read_feed(await post_hr({"kind": "employees", "loginId": login_id}, HR_SINGLE_TIMEOUT_SECONDS), parse_employee_row)
    return [row for row in feed.rows if row.login_id == login_id]
