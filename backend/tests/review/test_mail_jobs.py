"""Review mail jobs — the request mail per person, the digest window, the day-before reminder, the loop, and what the logs never hold."""

import logging
from collections.abc import Awaitable, Callable, Iterator
from datetime import datetime, time, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

from app import clock
from app.db import SessionLocal
from app.mail.models import MailOutbox
from app.models import Employee, UserPreference
from app.review import mail_jobs
from app.review.models import ReviewNotice, ReviewRoundReviewer
from app.settings import settings
from tests.documents import DocIds, as_user, post_doc, run_async, save_and_read
from tests.review import (
    AUTHOR,
    OTHER,
    REVIEW_SOURCE,
    REVIEWER,
    call_round,
    call_thread,
    comment,
    days_from_today,
    get_overview,
    make_review,
    suggest,
    write_source,
    open_round,
    patch_round,
    post_round,
    post_thread,
)

SECOND = "dev.admin"
Job = Callable[..., Awaitable[int]]


@pytest.fixture
def mail_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """설정만 켠다 — 보내기 고리는 기동 때 정해져 돌지 않는다."""
    for name, value in (("smtp_host", "127.0.0.1"), ("mail_from", "a@mail.test"), ("mail_domain", "mail.test"), ("app_public_url", "http://app.test")):
        monkeypatch.setattr(settings, name, value)


@pytest.fixture(autouse=True)
def clean_tables(client: TestClient) -> Iterator[None]:
    async def clear() -> None:
        async with SessionLocal() as session:
            await session.execute(delete(ReviewNotice))
            await session.execute(delete(MailOutbox))
            await session.execute(delete(UserPreference))
            await session.commit()

    run_async(client, clear)
    yield
    run_async(client, clear)


def run_job(client: TestClient, job: Job) -> int:
    async def run() -> int:
        async with SessionLocal() as session:
            return await job(session)

    return run_async(client, run)


def freeze_now(monkeypatch: pytest.MonkeyPatch, moment: datetime) -> None:
    monkeypatch.setattr(clock, "now", lambda: moment)


def list_mails(client: TestClient, ids: DocIds | None = None, *, kind: str | None = None, to: str | None = None) -> list[MailOutbox]:
    """그 판의 링크가 든 메일 줄(다른 시험의 차수에서 나온 줄은 거른다)."""

    async def read() -> list[MailOutbox]:
        async with SessionLocal() as session:
            return list(await session.scalars(select(MailOutbox).order_by(MailOutbox.id)))

    return [
        row
        for row in run_async(client, read)
        if (ids is None or f"/documents/{ids.document_id}/revisions/{ids.revision_id}" in row.body)
        and (kind is None or row.kind == kind)
        and (to is None or row.to_login == to)
    ]


def switch_mail(client: TestClient, login_id: str, **switches: bool) -> None:
    """그 사람이 설정에서 끄거나 켠다 — 멈춘 시계의 지금에."""
    response = client.patch("/api/me/preferences", headers=as_user(login_id), json=switches)
    assert response.status_code == 200, response.text


def list_notices(client: TestClient) -> list[ReviewNotice]:
    async def read() -> list[ReviewNotice]:
        async with SessionLocal() as session:
            return list(await session.scalars(select(ReviewNotice).order_by(ReviewNotice.id)))

    return run_async(client, read)


def read_requested(client: TestClient, round_id: int) -> dict[str, datetime | None]:
    async def read() -> dict[str, datetime | None]:
        async with SessionLocal() as session:
            rows = await session.scalars(select(ReviewRoundReviewer).where(ReviewRoundReviewer.round_id == round_id))
            return {row.login_id: row.requested_at for row in rows}

    return run_async(client, read)


def build_due_scene(client: TestClient, *, reviewers: tuple[str, ...] = (REVIEWER,)) -> tuple[DocIds, int, datetime, datetime]:
    """마감이 내일인 열린 차수 — (판, 차수 id, 오늘 08:59 KST, 오늘 09:01 KST). 부탁은 어제 일이라 뺄 까닭이 없다."""
    ids = post_doc(client, AUTHOR)
    save_and_read(client, ids, REVIEW_SOURCE)
    opened = open_round(client, ids.revision_id, reviewers=list(reviewers), due_on=days_from_today(1))
    today = clock.now().date()
    long_ago = clock.now() - timedelta(days=3)

    async def backdate() -> None:
        async with SessionLocal() as session:
            await session.execute(update(ReviewRoundReviewer).where(ReviewRoundReviewer.round_id == opened["id"]).values(requested_at=long_ago))
            await session.commit()

    run_async(client, backdate)
    return ids, opened["id"], datetime.combine(today, time(8, 59), tzinfo=clock.KST), datetime.combine(today, time(9, 1), tzinfo=clock.KST)


# ---- 요청 메일 ----


def test_a_request_goes_to_each_reviewer_and_marks_requested_at(client: TestClient, mail_on: None) -> None:
    ids = post_doc(client, AUTHOR)
    save_and_read(client, ids, REVIEW_SOURCE)

    opened = open_round(client, ids.revision_id, reviewers=[REVIEWER, SECOND], due_on=days_from_today(7), message="6.2절 위주로 봐 주세요.")

    mails = list_mails(client, ids, kind="review_request")
    assert sorted(mail.to_login for mail in mails) == [SECOND, REVIEWER]
    first = mails[0]
    assert (first.state, first.to_address) == ("queued", f"{first.to_login}@mail.test")
    assert first.dedupe_key is None
    assert first.subject.startswith("[Markdown] 검토 요청 · Review request: 원료 칭량")
    assert "검토 요청 - 요청자: 품질담당" in first.body and "6.2절 위주로 봐 주세요." in first.body
    assert f"열기: http://app.test/documents/{ids.document_id}/revisions/{ids.revision_id}/review\n" in first.body  # lang 없이
    assert "Review requested by QA Member" in first.body
    assert all(requested is not None for requested in read_requested(client, opened["id"]).values())


def test_nothing_is_asked_while_the_round_is_a_draft_then_everyone_on_send(client: TestClient, mail_on: None) -> None:
    ids = post_doc(client, AUTHOR)

    draft = post_round(client, ids.revision_id, send=False).json()
    assert list_mails(client, ids) == []
    call_round(client, draft["id"], "send")

    assert [mail.to_login for mail in list_mails(client, ids, kind="review_request")] == [REVIEWER]


def test_only_the_people_added_to_an_open_round_are_asked(client: TestClient, mail_on: None) -> None:
    ids = post_doc(client, AUTHOR)
    opened = open_round(client, ids.revision_id, reviewers=[REVIEWER])

    patch_round(client, opened["id"], reviewers=[REVIEWER, SECOND])
    patch_round(client, opened["id"], message="표만 봐 주세요")  # 사람이 안 늘면 메일도 없다

    assert [mail.to_login for mail in list_mails(client, ids, kind="review_request")] == [REVIEWER, SECOND]


def test_without_mail_the_request_line_is_skipped_and_requested_at_stays_empty(client: TestClient) -> None:
    ids = post_doc(client, AUTHOR)

    opened = open_round(client, ids.revision_id)

    (mail,) = list_mails(client, None, kind="review_request", to=REVIEWER)[-1:]
    assert (mail.state, mail.last_error) == ("skipped", "mail_off")
    assert read_requested(client, opened["id"]) == {REVIEWER: None}
    assert get_overview(client, ids.revision_id)["rounds"][0]["reviewers"][0]["requested_at"] is None  # 화면이 "링크를 직접 알리세요"를 보인다


def test_an_address_that_cannot_be_built_leaves_requested_at_empty(client: TestClient, mail_on: None) -> None:
    odd = "odd name"  # 빈칸이 든 id는 주소가 못 된다

    async def add() -> None:
        async with SessionLocal() as session:
            session.add(Employee(login_id=odd, name="Odd", korean_name="이상한", active=True, source="dev"))
            await session.commit()

    async def remove() -> None:
        async with SessionLocal() as session:
            await session.execute(delete(Employee).where(Employee.login_id == odd))
            await session.commit()

    run_async(client, add)
    try:
        ids = post_doc(client, AUTHOR)
        opened = open_round(client, ids.revision_id, reviewers=[odd, REVIEWER])

        requested = read_requested(client, opened["id"])
        assert requested[odd] is None and requested[REVIEWER] is not None
        assert [(mail.to_login, mail.state, mail.last_error) for mail in list_mails(client, ids)] == [(odd, "skipped", "bad_address"), (REVIEWER, "queued", None)]
    finally:
        run_async(client, remove)


# ---- 묶음 ----


def test_the_digest_waits_for_the_window_and_goes_once(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = make_review(client)
    comment(client, ids, "닦는 방법을 적어 주세요", quote="섞는다")
    base = clock.now()

    freeze_now(monkeypatch, base + timedelta(minutes=29))
    early = run_job(client, mail_jobs.send_review_digests)
    freeze_now(monkeypatch, base + timedelta(minutes=31))
    late = run_job(client, mail_jobs.send_review_digests)
    again = run_job(client, mail_jobs.send_review_digests)  # 두 번 돌려도 한 통

    assert (early, late, again) == (0, 1, 0)
    (mail,) = list_mails(client, ids, kind="review_digest")
    assert mail.to_login == AUTHOR
    assert mail.subject.startswith("[Markdown] 새 의견 1 (1 new): 원료 칭량")
    assert '생산담당 - "섞는다": 닦는 방법을 적어 주세요' in mail.body
    assert f"열기: http://app.test/documents/{ids.document_id}/revisions/{ids.revision_id}?lang=ko" in mail.body  # 작성자는 편집 화면
    assert "1 new comment" in mail.body
    assert all(notice.sent_at is not None for notice in list_notices(client))


def test_the_digest_takes_everything_waiting_even_what_is_newer_than_the_window(client: TestClient, mail_on: None) -> None:
    ids = make_review(client)
    comment(client, ids, "첫 의견")
    comment(client, ids, "방금 단 의견")

    async def age_the_first() -> None:
        async with SessionLocal() as session:
            first = (await session.scalars(select(ReviewNotice).order_by(ReviewNotice.id))).first()
            assert first is not None
            first.created_at = clock.now() - timedelta(minutes=31)  # 첫 줄만 창을 넘겼고 둘째는 방금이다
            await session.commit()

    run_async(client, age_the_first)

    run_job(client, mail_jobs.send_review_digests)

    (mail,) = list_mails(client, ids, kind="review_digest")
    assert "새 의견 2" in mail.subject and "문서 전체: 첫 의견" in mail.body and "문서 전체: 방금 단 의견" in mail.body


def test_several_documents_make_one_mail_with_a_link_for_each(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    first, second = make_review(client), make_review(client)
    comment(client, first, "첫 문서 의견")
    comment(client, second, "둘째 문서 의견")
    freeze_now(monkeypatch, clock.now() + timedelta(minutes=31))

    run_job(client, mail_jobs.send_review_digests)

    (mail,) = list_mails(client, kind="review_digest", to=AUTHOR)[-1:]
    assert mail.subject == "[Markdown] 새 의견 2 (2 new): 문서 2개 · 2 documents"
    for ids in (first, second):
        assert f"/documents/{ids.document_id}/revisions/{ids.revision_id}?lang=ko" in mail.body


def test_a_reviewer_is_linked_to_the_review_screen(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = make_review(client)
    thread = comment(client, ids, "질문")
    call_thread(client, thread["id"], "messages", AUTHOR, body="적겠습니다")
    freeze_now(monkeypatch, clock.now() + timedelta(minutes=31))

    run_job(client, mail_jobs.send_review_digests)

    (mail,) = list_mails(client, ids, kind="review_digest", to=REVIEWER)
    assert mail.subject.startswith("[Markdown] 답글 1 (1 reply): ")
    assert "품질담당 - 답글: 적겠습니다" in mail.body
    assert f"/documents/{ids.document_id}/revisions/{ids.revision_id}/review?lang=ko" in mail.body


def test_a_deleted_reply_is_not_mailed_and_an_authors_own_words_are_not_sent_back(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = make_review(client)
    thread = comment(client, ids, "질문", AUTHOR)  # 작성자가 쓴 의견 — 작성자에게는 알림이 없다
    reply = call_thread(client, thread["id"], "messages", AUTHOR, body="잘못 쓴 답글").json()
    deleted = client.delete(f"/api/review/messages/{reply['messages'][-1]['id']}", headers=as_user(AUTHOR))
    assert deleted.status_code == 200, deleted.text
    freeze_now(monkeypatch, clock.now() + timedelta(minutes=31))

    sent = run_job(client, mail_jobs.send_review_digests)

    assert list_notices(client) and all(notice.to_login == REVIEWER for notice in list_notices(client))  # 첫 의견의 알림만 남았다
    (mail,) = list_mails(client, ids, kind="review_digest")
    assert sent == 1 and mail.to_login == REVIEWER and "잘못 쓴 답글" not in mail.body


def test_a_person_who_left_is_not_mailed_but_the_line_is_closed(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    leaver = "left.digest"

    async def set_active(active: bool) -> None:
        async with SessionLocal() as session:
            if await session.get(Employee, leaver) is None:
                session.add(Employee(login_id=leaver, name="Leaver", korean_name="떠날이", active=True, source="dev"))
            await session.execute(update(Employee).where(Employee.login_id == leaver).values(active=active))
            await session.commit()

    async def remove() -> None:
        async with SessionLocal() as session:
            await session.execute(delete(Employee).where(Employee.login_id == leaver))
            await session.commit()

    run_async(client, lambda: set_active(True))
    try:
        ids = make_review(client, reviewers=(leaver,))
        thread = comment(client, ids, "질문", leaver)
        call_thread(client, thread["id"], "messages", AUTHOR, body="답")
        run_async(client, lambda: set_active(False))
        freeze_now(monkeypatch, clock.now() + timedelta(minutes=31))

        run_job(client, mail_jobs.send_review_digests)

        assert list_mails(client, ids, kind="review_digest", to=leaver) == []
        assert [notice.sent_at is not None for notice in list_notices(client) if notice.to_login == leaver] == [True]
        assert len(list_mails(client, ids, kind="review_digest", to=AUTHOR)) == 1
    finally:
        run_async(client, remove)


def test_one_persons_failure_does_not_lose_their_lines_or_stop_the_others(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    ids = make_review(client)
    thread = comment(client, ids, "질문")
    call_thread(client, thread["id"], "messages", AUTHOR, body="답")
    freeze_now(monkeypatch, clock.now() + timedelta(minutes=31))
    queue_mail = mail_jobs.queue_mail

    async def fail_for_the_first(session: Any, **fields: Any) -> Any:
        if fields["to_login"] == REVIEWER:  # 로그인 id 차례로 먼저 도는 사람이 실패해도 뒤 사람은 간다
            raise RuntimeError("secret body text 본문")
        return await queue_mail(session, **fields)

    monkeypatch.setattr(mail_jobs, "queue_mail", fail_for_the_first)
    with caplog.at_level(logging.INFO):
        sent = run_job(client, mail_jobs.send_review_digests)

    assert sent == 1 and len(list_mails(client, ids, kind="review_digest", to=AUTHOR)) == 1
    assert [notice.sent_at is None for notice in list_notices(client) if notice.to_login == REVIEWER] == [True]  # 줄이 안 사라졌다
    assert "RuntimeError" in caplog.text and "secret" not in caplog.text and "본문" not in caplog.text

    monkeypatch.setattr(mail_jobs, "queue_mail", queue_mail)
    assert run_job(client, mail_jobs.send_review_digests) == 1  # 다음 바퀴에 간다
    assert len(list_mails(client, ids, kind="review_digest", to=REVIEWER)) == 1


def test_the_logs_hold_no_words_or_addresses(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    ids = make_review(client)
    comment(client, ids, "아주 비밀스러운 의견")
    freeze_now(monkeypatch, clock.now() + timedelta(minutes=31))

    with caplog.at_level(logging.DEBUG, logger="app"):  # SQL 에코(aiosqlite)는 이 앱의 로그가 아니다
        run_job(client, mail_jobs.send_review_digests)

    app_logs = " ".join(record.getMessage() + str(record.__dict__) for record in caplog.records if record.name.startswith("app"))
    assert "비밀" not in app_logs and "@mail.test" not in app_logs and "원료 칭량" not in app_logs


# ---- 마감 전날 ----


def test_the_day_before_reminder_comes_at_nine_and_only_once(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    ids, _round_id, before, after = build_due_scene(client)

    freeze_now(monkeypatch, before)
    run_job(client, mail_jobs.send_review_due_mails)
    early = len(list_mails(client, ids, kind="review_due"))
    freeze_now(monkeypatch, after)
    run_job(client, mail_jobs.send_review_due_mails)
    first = len(list_mails(client, ids, kind="review_due"))
    run_job(client, mail_jobs.send_review_due_mails)
    second = len(list_mails(client, ids, kind="review_due"))

    assert (early, first, second) == (0, 1, 1)  # 다시 돌려도 한 통 — 다른 시험의 열린 차수가 같은 표에 있어 글 수 대신 이 판의 줄만 센다
    (mail,) = list_mails(client, ids, kind="review_due")
    assert mail.to_login == REVIEWER and mail.subject.startswith("[Markdown] 내일까지 검토 · Review due tomorrow: 원료 칭량")
    assert mail.dedupe_key is not None and mail.dedupe_key.startswith("review_due:") and mail.dedupe_key.endswith(f":{days_from_today(1)}")
    assert "Review due tomorrow - " in mail.body and f"/revisions/{ids.revision_id}/review\n" in mail.body
    end_of_due_day = datetime.combine(clock.now().date() + timedelta(days=2), time(0), tzinfo=clock.KST)
    assert abs((clock.as_kst(mail.expires_at) - end_of_due_day).total_seconds()) < 1  # 마감일이 끝나면 쓸모없다


def test_the_reminder_skips_who_finished_and_closed_rounds(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    ids, round_id, _before, after = build_due_scene(client, reviewers=(REVIEWER, SECOND))
    call_round(client, round_id, "done", REVIEWER)  # 끝낸 사람은 뺀다
    freeze_now(monkeypatch, after)

    run_job(client, mail_jobs.send_review_due_mails)

    assert [mail.to_login for mail in list_mails(client, ids, kind="review_due")] == [SECOND]


def test_a_round_closed_before_nine_sends_nothing(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    ids, round_id, _before, after = build_due_scene(client)
    call_round(client, round_id, "close")
    freeze_now(monkeypatch, after)

    run_job(client, mail_jobs.send_review_due_mails)

    assert list_mails(client, ids, kind="review_due") == []


def test_someone_asked_after_nine_is_left_out(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    ids, round_id, _before, after = build_due_scene(client, reviewers=(REVIEWER, SECOND, OTHER))
    requests = {SECOND: after - timedelta(minutes=30), OTHER: after - timedelta(seconds=30)}  # 08:31 은 받고 09:00:30 은 뺀다

    async def write_requests() -> None:
        async with SessionLocal() as session:
            for login_id, when in requests.items():
                await session.execute(update(ReviewRoundReviewer).where(ReviewRoundReviewer.login_id == login_id, ReviewRoundReviewer.round_id == round_id).values(requested_at=when))
            await session.commit()

    run_async(client, write_requests)
    freeze_now(monkeypatch, after)

    run_job(client, mail_jobs.send_review_due_mails)

    assert sorted(mail.to_login for mail in list_mails(client, ids, kind="review_due")) == sorted([REVIEWER, SECOND])


def test_a_server_that_was_down_at_nine_catches_up_until_the_end_of_the_due_day(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    ids, _round_id, _before, after = build_due_scene(client)
    due_day = after.date() + timedelta(days=1)

    freeze_now(monkeypatch, datetime.combine(due_day, time(14), tzinfo=clock.KST))  # 마감일 낮에 서버가 돌아왔다
    run_job(client, mail_jobs.send_review_due_mails)

    (mail,) = list_mails(client, ids, kind="review_due")
    assert mail.subject.startswith("[Markdown] 오늘까지 검토 · Review due today: ") and "Review due today - " in mail.body  # 내일이라고 쓰면 틀린다

    ids_late, _round_late, _b, _a = build_due_scene(client)
    freeze_now(monkeypatch, datetime.combine(due_day + timedelta(days=1), time(0, 1), tzinfo=clock.KST))  # 마감일이 끝난 뒤
    run_job(client, mail_jobs.send_review_due_mails)
    assert list_mails(client, ids_late, kind="review_due") == [] and len(list_mails(client, ids, kind="review_due")) == 1


def test_changing_the_due_date_earns_a_new_reminder(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    ids, round_id, _before, after = build_due_scene(client)
    freeze_now(monkeypatch, after)
    run_job(client, mail_jobs.send_review_due_mails)

    assert patch_round(client, round_id, due_on=days_from_today(2)).status_code == 200
    run_job(client, mail_jobs.send_review_due_mails)
    assert len(list_mails(client, ids, kind="review_due")) == 1  # 새 마감일의 전날은 아직 아니다
    freeze_now(monkeypatch, after + timedelta(days=1))
    run_job(client, mail_jobs.send_review_due_mails)

    keys = [mail.dedupe_key for mail in list_mails(client, ids, kind="review_due")]
    assert keys == [f"review_due:{round_id}:{REVIEWER}:{days_from_today(1)}", f"review_due:{round_id}:{REVIEWER}:{days_from_today(2)}"]


def test_a_round_that_ends_inactive_people_get_no_reminder(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    ids, _round_id, _before, after = build_due_scene(client)

    async def leave() -> None:
        async with SessionLocal() as session:
            await session.execute(update(Employee).where(Employee.login_id == REVIEWER).values(active=False))
            await session.commit()

    async def come_back() -> None:
        async with SessionLocal() as session:
            await session.execute(update(Employee).where(Employee.login_id == REVIEWER).values(active=True))
            await session.commit()

    run_async(client, leave)
    try:
        freeze_now(monkeypatch, after)
        run_job(client, mail_jobs.send_review_due_mails)
    finally:
        run_async(client, come_back)

    assert list_mails(client, ids, kind="review_due") == []


# ---- 정리 · 고리 ----


def test_sent_notices_older_than_thirty_days_are_deleted(client: TestClient, mail_on: None) -> None:
    ids = make_review(client)
    comment(client, ids, "하나")
    comment(client, ids, "둘")
    comment(client, ids, "셋")
    old, recent, unsent = [notice.id for notice in list_notices(client)]

    async def age() -> None:
        async with SessionLocal() as session:
            await session.execute(update(ReviewNotice).where(ReviewNotice.id == old).values(sent_at=clock.now() - timedelta(days=31)))
            await session.execute(update(ReviewNotice).where(ReviewNotice.id == recent).values(sent_at=clock.now() - timedelta(days=29)))
            await session.commit()

    run_async(client, age)

    deleted = run_job(client, mail_jobs.purge_sent_notices)

    assert deleted == 1 and [notice.id for notice in list_notices(client)] == [recent, unsent]


def test_one_job_dying_does_not_stop_the_round(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    ran: list[str] = []

    async def explode(_session: object) -> int:
        raise ValueError("secret 글")

    async def record(_session: object) -> int:
        ran.append("ran")
        return 0

    monkeypatch.setattr(mail_jobs, "send_review_digests", explode)
    monkeypatch.setattr(mail_jobs, "send_review_due_mails", record)
    monkeypatch.setattr(mail_jobs, "purge_sent_notices", record)

    with caplog.at_level(logging.INFO):
        run_async(client, mail_jobs.run_review_mail_round)

    assert ran == ["ran", "ran"]
    assert "ValueError" in caplog.text and "secret" not in caplog.text


def test_a_notice_is_not_queued_for_the_person_who_acted(client: TestClient, mail_on: None) -> None:
    ids = make_review(client)

    comment(client, ids, "작성자 자신의 의견", AUTHOR)

    assert [notice.to_login for notice in list_notices(client)] == [REVIEWER]  # 자기 알림은 없다


# ---- 고침 뒤 보강 ----


def test_an_author_without_a_directory_row_still_gets_the_digest(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    who = "contract.writer"  # 직원 표에 행이 없는 작성자 — 떠난 사람이 아니다
    ids = post_doc(client, who)
    save_and_read(client, ids, REVIEW_SOURCE, who)
    open_round(client, ids.revision_id, who)
    assert post_thread(client, ids, None, REVIEWER, body="의견").status_code == 201
    freeze_now(monkeypatch, clock.now() + timedelta(minutes=31))

    run_job(client, mail_jobs.send_review_digests)

    assert [mail.to_login for mail in list_mails(client, ids, kind="review_digest")] == [who]


def test_a_due_date_pulled_in_after_its_time_is_told_at_once_and_only_once(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = make_review(client, reviewers=(REVIEWER, SECOND))
    round_id = get_overview(client, ids.revision_id)["rounds"][0]["id"]
    ten = datetime.combine(clock.now().date(), time(10), tzinfo=clock.KST)
    freeze_now(monkeypatch, ten)
    call_round(client, round_id, "done", SECOND)  # 끝낸 사람에게는 가지 않는다

    assert patch_round(client, round_id, due_on=days_from_today(1)).status_code == 200  # 내일 마감 — 알림 때(오늘 09:00)가 이미 지났다
    for hours in range(30):
        freeze_now(monkeypatch, ten + timedelta(hours=hours, minutes=10))
        run_job(client, mail_jobs.send_review_due_mails)

    (mail,) = list_mails(client, ids, kind="review_due")
    assert mail.to_login == REVIEWER and mail.subject.startswith("[Markdown] 마감 변경, ") and "검토 마감 변경: " in mail.body


def test_a_due_date_changed_before_its_time_waits_for_the_loop(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = make_review(client)
    round_id = get_overview(client, ids.revision_id)["rounds"][0]["id"]
    freeze_now(monkeypatch, clock.now())

    assert patch_round(client, round_id, due_on=days_from_today(5)).status_code == 200  # 알림 때는 4일 뒤

    assert list_mails(client, ids, kind="review_due") == []


def test_notices_older_than_three_days_are_closed_without_a_mail(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = make_review(client)
    comment(client, ids, "오래된 의견")
    freeze_now(monkeypatch, clock.now() + timedelta(days=4))  # 메일을 껐다 켠 것처럼

    run_job(client, mail_jobs.send_review_digests)

    assert list_mails(client, ids, kind="review_digest") == []
    assert all(notice.sent_at is not None for notice in list_notices(client))


def test_handing_over_the_author_moves_the_waiting_notices(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = make_review(client)
    comment(client, ids, "넘기기 전의 의견")
    thread = comment(client, ids, "답이 올 의견", REVIEWER)
    call_thread(client, thread["id"], "messages", AUTHOR, body="답")  # 검토자에게 가는 답글 알림은 작성자와 상관없다

    handed = client.put(f"/api/revisions/{ids.revision_id}/sources/ko/author", headers=as_user(AUTHOR), json={"login_id": SECOND})
    assert handed.status_code == 200, handed.text

    assert sorted((notice.to_login, notice.kind) for notice in list_notices(client)) == sorted([(REVIEWER, "reply"), (SECOND, "new"), (SECOND, "new")])
    freeze_now(monkeypatch, clock.now() + timedelta(minutes=31))
    run_job(client, mail_jobs.send_review_digests)
    assert len(list_mails(client, ids, kind="review_digest", to=SECOND)) == 1 and list_mails(client, ids, kind="review_digest", to=AUTHOR) == []


def test_a_notice_for_the_new_author_from_their_own_hand_is_dropped_on_handover(client: TestClient, mail_on: None) -> None:
    ids = make_review(client, reviewers=(REVIEWER, SECOND))
    comment(client, ids, "둘째 검토자의 의견", SECOND)

    assert client.put(f"/api/revisions/{ids.revision_id}/sources/ko/author", headers=as_user(AUTHOR), json={"login_id": SECOND}).status_code == 200

    assert [(notice.to_login, notice.actor) for notice in list_notices(client)] == []  # 자기가 한 일의 알림은 자기에게 가지 않는다


def test_an_undo_task_is_mailed_apart_from_a_follow_up(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = make_review(client, two_langs=True)
    thread = suggest(client, ids, "±0.5%", "±0.3%")
    write_source(client, ids, thread["id"], "accept")  # 영어 작성자에게 따라 고칠 것
    [followed] = [item for item in client.get(f"/api/revisions/{ids.revision_id}/review/threads", headers=as_user(OTHER)).json()["threads"] if item["kind"] == "follow_up"]
    call_thread(client, followed["id"], "resolve", OTHER, applied=True)  # 따라 고쳤다
    write_source(client, ids, thread["id"], "unaccept")  # 받기를 취소 — 따라 고친 쪽은 되돌려야 한다
    freeze_now(monkeypatch, clock.now() + timedelta(minutes=31))

    run_job(client, mail_jobs.send_review_digests)

    (mail,) = list_mails(client, ids, kind="review_digest", to=OTHER)
    assert "함께 수정할 항목 1 · 되돌릴 항목 1 (1 follow-up, 1 to undo)" in mail.subject
    assert "품질담당 - 함께 수정할 항목:" in mail.body and '품질담당 - 되돌릴 항목(이미 수정했다면 되돌리기 필요): "±0.5%" → "±0.3%"' in mail.body
    assert "1 follow-up and 1 to undo" in mail.body


# ---- 사람마다 끈 메일(설정, S30)


def test_someone_who_turned_comment_mail_off_gets_no_digest_and_the_lines_are_closed(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = make_review(client)
    comment(client, ids, "끈 사람에게 온 의견")
    switch_mail(client, AUTHOR, is_comment_mail_on=False)
    base = clock.now()
    freeze_now(monkeypatch, base + timedelta(minutes=31))
    run_job(client, mail_jobs.send_review_digests)
    assert list_mails(client, ids, kind="review_digest") == []
    assert all(notice.sent_at is not None for notice in list_notices(client))

    switch_mail(client, AUTHOR, is_comment_mail_on=True)
    freeze_now(monkeypatch, base + timedelta(minutes=90))
    run_job(client, mail_jobs.send_review_digests)

    assert list_mails(client, ids, kind="review_digest") == []  # 다시 켜도 그동안의 것은 오지 않는다


def test_only_what_came_while_comment_mail_was_off_is_left_out(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = make_review(client)
    base = clock.now()
    for minute, step in enumerate(("끄기 전 의견", False, "꺼 둔 동안의 의견", True, "켠 뒤의 의견")):
        freeze_now(monkeypatch, base + timedelta(minutes=minute))
        if isinstance(step, bool):
            switch_mail(client, AUTHOR, is_comment_mail_on=step)
        else:
            comment(client, ids, step)
    ages = {notice.id: base + timedelta(minutes=minute) for notice, minute in zip(list_notices(client), (0, 2, 4), strict=True)}

    async def age() -> None:  # 알림 줄의 때는 진짜 시각으로 적힌다 — 멈춘 시계의 때로 맞춘다
        async with SessionLocal() as session:
            for notice_id, created_at in ages.items():
                await session.execute(update(ReviewNotice).where(ReviewNotice.id == notice_id).values(created_at=created_at))
            await session.commit()

    run_async(client, age)
    freeze_now(monkeypatch, base + timedelta(minutes=31))

    run_job(client, mail_jobs.send_review_digests)

    (mail,) = list_mails(client, ids, kind="review_digest")
    assert "끄기 전 의견" in mail.body and "켠 뒤의 의견" in mail.body and "꺼 둔 동안의 의견" not in mail.body
    assert all(notice.sent_at is not None for notice in list_notices(client))


def test_the_new_author_gets_what_waited_for_an_author_who_had_turned_it_off(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = make_review(client)
    switch_mail(client, AUTHOR, is_comment_mail_on=False)
    comment(client, ids, "넘기기 전의 의견")
    assert client.put(f"/api/revisions/{ids.revision_id}/sources/ko/author", headers=as_user(AUTHOR), json={"login_id": SECOND}).status_code == 200
    freeze_now(monkeypatch, clock.now() + timedelta(minutes=31))

    run_job(client, mail_jobs.send_review_digests)

    assert [mail.to_login for mail in list_mails(client, ids, kind="review_digest")] == [SECOND]


def test_someone_who_turned_due_mail_off_is_not_reminded_and_not_late_after_turning_it_on(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    ids, _round_id, before, after = build_due_scene(client, reviewers=(REVIEWER, SECOND))
    freeze_now(monkeypatch, before)
    switch_mail(client, REVIEWER, is_due_mail_on=False)
    freeze_now(monkeypatch, after)
    run_job(client, mail_jobs.send_review_due_mails)
    assert [mail.to_login for mail in list_mails(client, ids, kind="review_due")] == [SECOND]

    freeze_now(monkeypatch, after + timedelta(hours=5))
    switch_mail(client, REVIEWER, is_due_mail_on=True)
    for hours in (6, 20):
        freeze_now(monkeypatch, after + timedelta(hours=hours))
        run_job(client, mail_jobs.send_review_due_mails)

    assert [mail.to_login for mail in list_mails(client, ids, kind="review_due")] == [SECOND]  # 서버는 못 보낸 것을 마감일까지 따라잡지만, 그가 꺼 둔 동안의 것은 아니다


def test_due_mail_turned_on_again_before_its_time_comes_as_ever(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    ids, _round_id, before, after = build_due_scene(client)
    freeze_now(monkeypatch, before - timedelta(hours=2))
    switch_mail(client, REVIEWER, is_due_mail_on=False)
    freeze_now(monkeypatch, before)
    switch_mail(client, REVIEWER, is_due_mail_on=True)
    freeze_now(monkeypatch, after)

    run_job(client, mail_jobs.send_review_due_mails)

    assert [mail.to_login for mail in list_mails(client, ids, kind="review_due")] == [REVIEWER]


def test_a_due_date_pulled_in_is_not_told_to_someone_who_turned_due_mail_off(client: TestClient, mail_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    ids = make_review(client, reviewers=(REVIEWER, SECOND))
    round_id = get_overview(client, ids.revision_id)["rounds"][0]["id"]
    ten = datetime.combine(clock.now().date(), time(10), tzinfo=clock.KST)
    freeze_now(monkeypatch, ten)
    switch_mail(client, REVIEWER, is_due_mail_on=False)

    assert patch_round(client, round_id, due_on=days_from_today(1)).status_code == 200  # 알림 때(오늘 09:00)는 끄기도 전이다
    freeze_now(monkeypatch, ten + timedelta(hours=1))
    switch_mail(client, REVIEWER, is_due_mail_on=True)
    freeze_now(monkeypatch, ten + timedelta(hours=2))
    run_job(client, mail_jobs.send_review_due_mails)
    assert [mail.to_login for mail in list_mails(client, ids, kind="review_due")] == [SECOND]

    assert patch_round(client, round_id, due_on=days_from_today(0)).status_code == 200  # 켠 뒤에 또 바뀐 마감은 그 자리에서
    assert sorted(mail.to_login for mail in list_mails(client, ids, kind="review_due")) == sorted([SECOND, SECOND, REVIEWER])


def test_a_review_request_goes_out_whatever_was_turned_off(client: TestClient, mail_on: None) -> None:
    switch_mail(client, REVIEWER, is_comment_mail_on=False, is_due_mail_on=False)

    ids = make_review(client)

    assert [(mail.kind, mail.to_login, mail.state) for mail in list_mails(client, ids)] == [("review_request", REVIEWER, "queued")]
