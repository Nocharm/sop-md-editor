"""EQUIS 조회 시험 도우미 — HTTP 경계(client._urlopen)만 가짜로 바꾸고 나머지는 진짜 길로 돈다. 번호 · 이름 · 주소는 모두 합성이다."""

import itertools
import json
import threading
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

from app import clock
from app.db import SessionLocal
from app.documents.models import Document, Revision
from app.equis.models import EquisLookup
from app.equis.rules import read_number
from tests.documents import DocIds, post_doc, put_source
from tests.hr import FakeResponse

QUERY_URL = "http://n8n.test/webhook/secret-path"  # 가짜 주소 — 요청은 _urlopen 가짜가 받는다
SCHEMA, TABLE = "edw_test", "EQUIS_TEST_TABLE"
DOC_URL_BASE = "https://equis.test"
OWNER, AUTHOR = "Synthetic Owner", "가상 작성자"  # 표의 사람 이름 칸 — 어디에도 나오면 안 된다
SECRETS = ("n8n.test", "secret-path", SCHEMA, TABLE, "equis.test", OWNER, AUTHOR)

_NUMBERS = itertools.count(1)


def make_number() -> str:
    """시험마다 새 번호 — 같은 작업자의 DB에 앞 시험의 문서가 남아 있다."""
    return f"SOP-EQ-{next(_NUMBERS):04d}"


def make_raw(number: str, version: str, status: str, **columns: Any) -> dict[str, Any]:
    """EDW 행 하나 — 날짜는 표처럼 자정 Z, 사람 이름 칸도 함께 온다."""
    raw = {
        "DOC_DOCUMENT_NUMBER": number,
        "DOC_DOCUMENT_ID": "900001",
        "DOC_DOCUMENT_NAME": "Weighing of Raw Materials",
        "DOC_OWNING_DEPARTMENT": "QA Team 1",
        "DOC_VERSION": version,
        "DOC_DOCUMENT_STATUS": status,
        "DOC_LIFECYCLE": "Draft to Effective Lifecycle",
        "DOC_APPROVED_DATE_KST": "",
        "DOC_EFFECTIVE_DATE_KST": "",
        "DOC_OBSOLETE_DATE_KST": None,
        "DOC_WITHDRAWN_DATE_KST": None,
        "LATEST_VERSION__V": True,
        "DOC_OWNER": OWNER,
        "DOC_AUTHOR": AUTHOR,
    }
    raw.update(columns)
    return raw


def make_effective(number: str, version: str = "4.0", approved: str = "2025-02-20", effective: str = "2025-03-02", **columns: Any) -> dict[str, Any]:
    return make_raw(number, version, "Effective", DOC_APPROVED_DATE_KST=f"{approved}T00:00:00.000Z", DOC_EFFECTIVE_DATE_KST=f"{effective}T00:00:00.000Z", **columns)


@dataclass
class FakeEquis:
    """가짜 웹훅 — 물은 번호의 행을 {query, rows}로 답한다. 시험이 rows · replies · error · gate를 바꾼다."""

    rows: list[dict[str, Any]] = field(default_factory=list)
    replies: list[object] = field(default_factory=list)  # 있으면 행 대신 차례로 — bytes는 몸 그대로, 예외는 던지고, 그 밖은 JSON으로
    error: BaseException | None = None  # 있으면 모든 요청에서 던진다
    failing: set[str] = field(default_factory=set)  # 이 번호들만 실패한다
    gate: threading.Event | None = None  # 있으면 열릴 때까지 답하지 않는다(조회 도중을 잡는 시험)
    arrived: threading.Event = field(default_factory=threading.Event)  # 요청이 왔다
    requests: list[urllib.request.Request] = field(default_factory=list)
    threads: list[str] = field(default_factory=list)

    @property
    def bodies(self) -> list[dict[str, Any]]:
        return [json.loads(request.data) for request in self.requests]  # type: ignore[arg-type]

    @property
    def numbers(self) -> list[str]:
        """물은 번호를 차례로."""
        return [body["filters"][0]["value"] for body in self.bodies]

    def __call__(self, request: urllib.request.Request, timeout: float) -> FakeResponse:
        self.requests.append(request)
        self.threads.append(threading.current_thread().name)
        self.arrived.set()
        if self.gate is not None:
            self.gate.wait(5)
        number = json.loads(request.data)["filters"][0]["value"]  # type: ignore[arg-type]
        if self.error is not None or number in self.failing:
            raise self.error or ConnectionResetError()
        if self.replies:
            reply = self.replies.pop(0)
            if isinstance(reply, BaseException):
                raise reply
            return FakeResponse(reply if isinstance(reply, bytes) else json.dumps(reply).encode())
        rows = [row for row in self.rows if row["DOC_DOCUMENT_NUMBER"] == number]
        return FakeResponse(json.dumps({"query": build_query(number), "rows": rows}).encode())


def build_query(number: str) -> str:
    return f"SELECT TOP 500 * FROM [{SCHEMA}].[{TABLE}] WHERE [DOC_DOCUMENT_NUMBER] = N'{number}'"


def make_document(client: TestClient, number: str, rev: str = "5.0", login_id: str = "qa.member") -> DocIds:
    """머리에 문서 번호와 Rev.가 적힌 문서 하나."""
    ids = post_doc(client, login_id)
    source = f'---\ndoc_no: "{number}"\ntitle: "원료 칭량"\ntype: SOP\nlang: ko\nrev: "{rev}"\ndept: ""\n---\n\n# 1 목적\n\n원료를 칭량한다.\n'
    assert put_source(client, ids, login_id, source, base=1).status_code == 200
    return ids


async def set_state(revision_id: int, state: str) -> None:
    async with SessionLocal() as session:
        await session.execute(update(Revision).where(Revision.id == revision_id).values(state=state))
        await session.commit()


async def clear_lookups() -> None:
    async with SessionLocal() as session:
        await session.execute(delete(EquisLookup))
        await session.commit()


async def settle_documents() -> int:
    """지금 있는 문서(앞 시험이 남긴 것)의 번호를 모두 방금 물은 것으로 — 고리가 이 시험의 문서만 고르게. 넣은 줄 수를 돌려준다."""
    async with SessionLocal() as session:
        numbers = {number for doc_no in await session.scalars(select(Document.doc_no)) if (number := read_number(doc_no))}
        session.add_all(EquisLookup(doc_number=number, state="not_found", fetched_at=clock.now()) for number in numbers)
        await session.commit()
    return len(numbers)


async def read_lookup(number: str) -> EquisLookup | None:
    async with SessionLocal() as session:
        return await session.get(EquisLookup, number)


def age_lookup(number: str, age: timedelta) -> Callable[[], Any]:
    """받은 때 · 실패한 때를 그만큼 앞으로 — 기다리지 않고 묵은 결과를 만든다. run_async에 넘긴다."""

    async def work() -> None:
        async with SessionLocal() as session:
            lookup = await session.get_one(EquisLookup, number)

            def move(at: datetime | None) -> datetime | None:
                return None if at is None else clock.as_kst(at) - age

            lookup.fetched_at, lookup.failed_at = move(lookup.fetched_at), move(lookup.failed_at)
            await session.commit()

    return work


def read_logs(caplog: pytest.LogCaptureFixture) -> str:
    """로그 글과 함께 실린 칸(extra)까지 — 앱 로거의 것만."""
    return "\n".join(f"{record.getMessage()} {vars(record)}" for record in caplog.records if record.name.startswith("app."))
