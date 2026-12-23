"""EQUIS 조회 클라이언트 — 사내 n8n 질의 웹훅(db-viewer의 table_preview)으로 EDW의 EQUIS 문서 표에서 문서 번호 하나의 행을 읽는다. 표준 라이브러리만.

POST JSON 한 번에 번호 하나, 인증 헤더 없음. 웹훅은 표의 모든 칸을 돌려준다 — 쓰는 칸만 남기는 것은 rules.parse_row이고, 받은 행은 이 모듈 밖으로 나가지 않는다.
실패는 모두 EquisUnavailable(reason) 하나이고 reason은 "HTTP <상태>" · 예외 클래스 이름 · "bad_payload" · "not_filtered" · "not_configured" · "bad_number"뿐이다(관리자가 볼 뜻은 docs/deploy/setup-once.md A11 — 코드를 더하면 그 표도) —
주소 · 표 이름 · 번호 · 응답 글은 예외에도 로그에도 싣지 않는다(urllib 예외 글과 트레이스백에는 주소가 실린다 — 그래서 from None).
"""
# 출처: app/hr/client.py의 꼴(프록시 · 3xx 따라가기 없음, 응답 상한, 전체 기한)에 sop-archivist v1-final backend/app/equis/client.py의 요청 · 응답 꼴 (2026-12-23)

import asyncio
import json
import logging
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
from typing import Any

from app.equis.rules import EquisRow, parse_row, read_number
from app.settings import settings

logger = logging.getLogger(__name__)

EQUIS_TIMEOUT_SECONDS = 10.0  # 조회 하나의 전체 기한(다시 하기까지) — 사람이 화면에서 기다린다
WAIT_MARGIN_SECONDS = 1.0  # 스레드가 제 기한으로 끝낼 틈 — 넘기면 부르는 쪽이 먼저 TimeoutError로 풀린다
ATTEMPTS = 2  # 한 번 더 — 접속이 끊기거나 워크플로가 한 번 넘어진 것은 곧 풀린다
MIN_RETRY_SECONDS = 1.0  # 남은 시간이 이보다 적으면 다시 하지 않는다 — 앞의 까닭이 TimeoutError로 덮인다
ROW_LIMIT = 500  # 번호 하나의 버전 수보다 한참 위 — 꽉 차 오면 잘린 것이라 경고를 남긴다
# 응답 상한(바이트) — 한 번호의 행은 수백 KB 안이다. JSON은 풀면 바이트의 약 25배까지 커져, HR 피드(16 MiB)와 겹쳐도 backend 메모리(compose 1G)의 절반 안에
# 들게 잡았다(tests/test_deploy_config.py가 대조한다)
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
READ_CHUNK_BYTES = 64 * 1024
MAX_THREADS = 4  # 한꺼번에 웹훅을 기다리는 스레드
# 따로 둔 스레드 — asyncio의 기본 스레드는 PDF 조판과 함께 쓰므로, 웹훅이 답하지 않을 때 확정(조판)이 차례를 기다리게 된다
_EXECUTOR = ThreadPoolExecutor(max_workers=MAX_THREADS, thread_name_prefix="equis")


class EquisUnavailable(Exception):
    """EQUIS를 읽지 못했다 — reason은 위의 짧은 코드 하나."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """3xx를 따라가지 않는다 — 설정에 적은 웹훅 말고는 묻지 않는다. 3xx는 HTTPError("HTTP 30x")로 끝난다."""

    def redirect_request(self, *_args: Any, **_kwargs: Any) -> None:
        return None


# 프록시를 쓰지 않는다(빈 ProxyHandler) — 같은 사내망의 n8n이다
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
# HTTP 경계 — 시험이 이 이름을 바꿔 끼운다(요청 객체 · 기한을 받아 응답을 돌려준다)
_urlopen = _OPENER.open


def _build_payload(number: str) -> dict[str, Any]:
    schema, _, table = settings.equis_edw_table.strip().partition(".")
    return {
        "kind": "table_preview",
        "schema": schema,
        "table": table,
        "limit": ROW_LIMIT,
        "filters": [{"column": "DOC_DOCUMENT_NUMBER", "op": "eq", "value": number}],
        # filters를 모르는 옛 워크플로는 조건 하나를 이 세 칸으로 받는다
        "filter_column": "DOC_DOCUMENT_NUMBER",
        "filter_value": number,
        "filter_mode": "exact",
    }


def _read_capped(response: Any, deadline: float) -> bytes:
    """응답 몸을 상한까지 — 넘으면 bad_payload, 전체 기한을 넘기면 TimeoutError. read1은 recv 한 번이면 돌아와, 조금씩 흘리는 상대도 기한에 끊는다."""
    length = response.headers.get("Content-Length")
    if length is not None and length.strip().isdigit() and int(length) > MAX_RESPONSE_BYTES:
        raise EquisUnavailable("bad_payload")
    chunks: list[bytes] = []
    total = 0
    while chunk := response.read1(READ_CHUNK_BYTES):
        total += len(chunk)
        if total > MAX_RESPONSE_BYTES:
            raise EquisUnavailable("bad_payload")
        if time.monotonic() > deadline:
            raise TimeoutError
        chunks.append(chunk)
    return b"".join(chunks)


def _post_blocking(url: str, body: bytes, deadline: float) -> object:
    """스레드에서 — POST 한 번, 응답을 상한까지 읽어 JSON으로 푼다."""
    request = urllib.request.Request(url, data=body, method="POST", headers={"Content-Type": "application/json", "Accept": "application/json"})
    try:
        with _urlopen(request, timeout=deadline - time.monotonic()) as response:
            answer = _read_capped(response, deadline)
    except urllib.error.HTTPError as exc:  # URLError의 하위 — 먼저 잡는다
        exc.close()
        raise EquisUnavailable(f"HTTP {exc.code}") from None
    except urllib.error.URLError as exc:  # 까닭(연결 거절 · 기한 · 이름 풀기 실패)을 안에 싸서 온다
        raise EquisUnavailable(type(exc.reason).__name__ if isinstance(exc.reason, BaseException) else "URLError") from None
    except (OSError, HTTPException, ValueError) as exc:  # TimeoutError · ConnectionResetError · IncompleteRead …
        raise EquisUnavailable(type(exc).__name__) from None
    try:
        return json.loads(answer)
    except (ValueError, RecursionError):  # 깨진 JSON · 너무 깊은 중첩
        raise EquisUnavailable("bad_payload") from None


def _read_raw_rows(answer: object) -> list[object]:
    """응답 → 행 목록. {query, rows} · 그것을 배열로 한 겹 싼 것 · 행 배열을 받는다(0건은 빈 객체 하나로도 온다)."""
    envelope = answer[0] if isinstance(answer, list) and len(answer) == 1 else answer
    if isinstance(envelope, dict) and "rows" in envelope:
        query = envelope.get("query")
        # 조건을 모르는 옛 워크플로는 표의 앞 행들을 그대로 준다 — 그것으로 "EQUIS에 없음"이라고 하면 안 된다
        if isinstance(query, str) and "WHERE" not in query.upper():
            raise EquisUnavailable("not_filtered")
        answer = envelope["rows"]
    if not isinstance(answer, list):  # {"message": …} — 워크플로가 행 대신 제 상태를 돌려줬다
        raise EquisUnavailable("bad_payload")
    return [row for row in answer if row]


def _parse_rows(raw_rows: list[object], number: str) -> list[EquisRow]:
    rows = [row for row in map(parse_row, raw_rows) if row is not None]
    if any(row.number != number for row in rows):  # 물은 번호와 똑같은 행만 와야 한다 — query를 싣지 않는 응답은 이것으로 안다
        raise EquisUnavailable("not_filtered")
    if raw_rows and not rows:  # 행은 왔는데 하나도 읽지 못했다 — 없는 문서가 아니다
        raise EquisUnavailable("bad_payload")
    if len(raw_rows) >= ROW_LIMIT or len(rows) != len(raw_rows):
        logger.warning("EQUIS rows were cut or skipped: received=%d read=%d", len(raw_rows), len(rows), extra={"received": len(raw_rows), "read": len(rows)})
    return rows


def _fetch_blocking(number: str, timeout: float) -> list[EquisRow]:
    """스레드에서 — 묻고, 안 되면 남은 시간 안에서 한 번 더."""
    url, body = settings.n8n_query_url.strip(), json.dumps(_build_payload(number)).encode("utf-8")
    deadline = time.monotonic() + timeout
    attempt = 1
    while True:
        try:
            return _parse_rows(_read_raw_rows(_post_blocking(url, body, deadline)), number)
        except EquisUnavailable as exc:
            if attempt >= ATTEMPTS or deadline - time.monotonic() < MIN_RETRY_SECONDS:
                raise
            logger.info("EQUIS lookup attempt %d failed: %s", attempt, exc.reason, extra={"attempt": attempt, "reason": exc.reason})
            attempt += 1


async def fetch_rows(number: str) -> list[EquisRow]:
    """문서 번호 하나의 행들(버전마다 하나) — EQUIS에 없으면 빈 목록, 읽지 못했으면 EquisUnavailable."""
    if not settings.is_equis_configured():
        raise EquisUnavailable("not_configured")
    if read_number(number) != number:  # 부르는 쪽이 이미 다듬었다 — 웹훅이 값을 SQL에 넣으므로 나가는 문에서 한 번 더 본다
        raise EquisUnavailable("bad_number")
    work = asyncio.get_running_loop().run_in_executor(_EXECUTOR, _fetch_blocking, number, EQUIS_TIMEOUT_SECONDS)
    try:
        return await asyncio.wait_for(work, EQUIS_TIMEOUT_SECONDS + WAIT_MARGIN_SECONDS)
    except TimeoutError:
        raise EquisUnavailable("TimeoutError") from None
