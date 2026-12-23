"""오래 멈춘 문서 — 마지막 판이 초안이고 30일 동안 저장도 사건도 의견도 없는 것. 오래된 것부터 열까지, 수는 모두."""

from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.db import SessionLocal
from app.documents.models import RevisionEvent, RevisionSource
from app.review.models import ReviewMessage, ReviewThread
from tests.documents import DocIds, run_async
from tests.usage import OUTSIDER, WRITER, FakeClock, make_document, read_usage, set_revision


@pytest.fixture(autouse=True)
def as_administrator(sysadmin: None, people: None) -> None:
    """이 파일은 모두 관리자가 USE-DIV의 문서를 보는 것이다."""


def read_stuck(client: TestClient, dept: str = "USE-DIV") -> dict[str, Any]:
    return read_usage(client, dept=dept)["stuck"]


def list_stuck_ids(client: TestClient) -> set[int]:
    return {each["document"]["id"] for each in read_stuck(client)["documents"]}


def test_a_draft_is_stuck_from_the_thirtieth_day_the_longest_first(client: TestClient, usage_clock: FakeClock) -> None:
    now = usage_clock.at
    make_document(client, now - timedelta(days=29))
    recent = make_document(client, now - timedelta(days=30) + timedelta(hours=8))  # 30일 전 밤 — 시각이 아니라 날로 센다
    old = make_document(client, now - timedelta(days=34))
    stuck = read_stuck(client)
    assert stuck["count"] == 2
    assert [(each["document"]["id"], each["revision_id"], each["days"]) for each in stuck["documents"]] == [(old.document_id, old.revision_id, 34), (recent.document_id, recent.revision_id, 30)]
    assert stuck["documents"][0]["document"] == {"id": old.document_id, "doc_no": None, "title": "원료 칭량", "kind": "SOP"}


def test_confirmed_and_published_documents_are_not_waiting_for_anybody(client: TestClient, usage_clock: FakeClock) -> None:
    for state in ("frozen", "published"):
        set_revision(client, make_document(client, usage_clock.at - timedelta(days=60)), state=state)
    assert read_stuck(client) == {"count": 0, "documents": []}


def test_a_save_an_event_or_a_comment_is_a_touch(client: TestClient, usage_clock: FakeClock) -> None:
    long_ago, lately = usage_clock.at - timedelta(days=60), usage_clock.at - timedelta(days=3)
    saved, unfrozen, asked, answered, settled, silent = (make_document(client, long_ago) for _ in range(6))

    async def set_time(table: Any, ids: DocIds, **values: datetime) -> None:
        async with SessionLocal() as session:
            await session.execute(update(table).where(table.revision_id == ids.revision_id).values(**values))
            await session.commit()

    async def add_thread(ids: DocIds, *, at: datetime, reply_at: datetime, closed_at: datetime | None = None) -> None:
        async with SessionLocal() as session:
            thread = ReviewThread(revision_id=ids.revision_id, lang="ko", kind="comment", created_by=WRITER, created_at=at, closed_at=closed_at)
            session.add(thread)
            await session.flush()
            session.add(ReviewMessage(thread_id=thread.id, author=WRITER, body="언제 끝나나요?", created_at=reply_at))
            await session.commit()

    run_async(client, lambda: set_time(RevisionSource, saved, updated_at=lately))
    run_async(client, lambda: set_time(RevisionEvent, unfrozen, at=lately))
    run_async(client, lambda: add_thread(asked, at=lately, reply_at=long_ago))
    run_async(client, lambda: add_thread(answered, at=long_ago, reply_at=lately))
    run_async(client, lambda: add_thread(settled, at=long_ago, reply_at=long_ago, closed_at=lately))
    run_async(client, lambda: add_thread(silent, at=long_ago, reply_at=long_ago))
    assert list_stuck_ids(client) == {silent.document_id}


def test_the_list_stops_at_ten_and_the_count_does_not(client: TestClient, usage_clock: FakeClock) -> None:
    made = [make_document(client, usage_clock.at - timedelta(days=40 + index)) for index in range(12)]
    stuck = read_stuck(client)
    assert stuck["count"] == 12
    assert [each["document"]["id"] for each in stuck["documents"]] == [ids.document_id for ids in reversed(made)][:10]


def test_the_department_is_that_of_the_document(client: TestClient, usage_clock: FakeClock) -> None:
    ids = make_document(client, usage_clock.at - timedelta(days=40), login_id=OUTSIDER, dept_code="USE-TEAM")
    assert list_stuck_ids(client) == {ids.document_id}
    assert read_stuck(client, dept="USE-OTHER")["count"] == 0
