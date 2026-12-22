"""Review mail end to end — send a round, let the review loop's jobs queue the digest, and read the .eml files the fake SMTP received."""

from collections.abc import Iterator
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app import clock
from app.db import SessionLocal
from app.review import mail_jobs
from app.review.models import ReviewNotice
from tests.documents import run_async
from tests.mail import FakeSmtp, make_all_due, run_round
from tests.review import AUTHOR, REVIEWER, comment, make_review


@pytest.fixture(autouse=True)
def clean_notices(client: TestClient) -> Iterator[None]:
    async def clear() -> None:
        async with SessionLocal() as session:
            await session.execute(delete(ReviewNotice))
            await session.commit()

    run_async(client, clear)
    yield
    run_async(client, clear)


def run_review_jobs(client: TestClient, monkeypatch: pytest.MonkeyPatch, *, minutes: int) -> None:
    """검토 메일 일을 minutes분 뒤의 시계로 한 번 — 시계는 그 안에서만 바꾼다."""

    async def run() -> None:
        async with SessionLocal() as session:
            await mail_jobs.send_review_digests(session)

    later = clock.now() + timedelta(minutes=minutes)
    with monkeypatch.context() as patch:
        patch.setattr(clock, "now", lambda: later)
        run_async(client, run)


def test_a_sent_round_and_its_digest_arrive_as_readable_mails(client: TestClient, fake_smtp: FakeSmtp, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = make_review(client)
    comment(client, ids, "닦는 방법을 적어 주세요", quote="섞는다")

    run_review_jobs(client, monkeypatch, minutes=31)
    run_async(client, make_all_due)
    run_async(client, run_round)

    mails = {mail["To"]: mail for mail in fake_smtp.read_mails()}
    request_text, digest_text = (mails[f"{login}@mail.test"].get_content().replace("\r\n", "\n") for login in (REVIEWER, AUTHOR))  # 전송 중에는 CRLF
    request, digest = mails[f"{REVIEWER}@mail.test"], mails[f"{AUTHOR}@mail.test"]
    assert request["Subject"].startswith("[SOP] 검토 부탁: 원료 칭량 · ") and request["Subject"].endswith("까지")
    review_link = f"http://app.test:4000/documents/{ids.document_id}/revisions/{ids.revision_id}/review?lang=ko"
    assert f"열기: {review_link}" in request_text and "\n--\nQA Member asked you to review this document." in request_text
    assert digest["Subject"] == "[SOP] 새 의견 1: 원료 칭량"
    assert '생산담당 — "섞는다": 닦는 방법을 적어 주세요' in digest_text
    assert f"열기: http://app.test:4000/documents/{ids.document_id}/revisions/{ids.revision_id}?lang=ko" in digest_text
