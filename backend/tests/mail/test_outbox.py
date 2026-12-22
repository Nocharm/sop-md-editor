"""queue_mail — 꺼짐 · 주소 · dedupe · 경합 · commit은 부르는 쪽."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import clock
from app.db import SessionLocal
from app.mail import outbox
from app.mail.models import MailOutbox
from app.mail.outbox import queue_mail
from app.settings import settings
from tests.documents import run_async
from tests.mail import queue_and_commit, read_outbox


def test_mail_off_leaves_a_skipped_line(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "smtp_host", "")

    queued = run_async(client, lambda: queue_and_commit("qa.member", subject="Hello", body="Body"))

    row = run_async(client, read_outbox)[0]
    assert (queued.queued, queued.state) == (True, "skipped")
    assert (row.state, row.last_error, row.next_attempt_at, row.to_address, row.attempts) == ("skipped", "mail_off", None, None, 0)
    assert (row.kind, row.to_login, row.subject, row.body) == ("test", "qa.member", "Hello", "Body")


def test_a_configured_line_is_queued_with_its_address(client: TestClient, fake_smtp: object) -> None:
    run_async(client, lambda: queue_and_commit("qa.member"))

    row = run_async(client, read_outbox)[0]
    assert (row.state, row.to_address, row.last_error, row.attempts) == ("queued", "qa.member@mail.test", None, 0)
    assert row.next_attempt_at is not None


@pytest.mark.parametrize("login_id", ["홍 길동", "a@b", "a b", "a\nBcc: x@y"])
def test_an_unusable_login_id_is_skipped_as_bad_address(client: TestClient, fake_smtp: object, login_id: str) -> None:
    queued = run_async(client, lambda: queue_and_commit(login_id))

    row = run_async(client, read_outbox)[0]
    assert (queued.state, row.state, row.last_error, row.to_address) == ("skipped", "skipped", "bad_address", None)


def test_the_same_dedupe_key_is_not_queued_twice(client: TestClient, fake_smtp: object) -> None:
    first = run_async(client, lambda: queue_and_commit("qa.member", subject="first", dedupe_key="due:1:qa.member"))
    second = run_async(client, lambda: queue_and_commit("qa.member", subject="second", dedupe_key="due:1:qa.member"))
    other = run_async(client, lambda: queue_and_commit("qa.member", subject="third", dedupe_key="due:2:qa.member"))

    rows = run_async(client, read_outbox)
    assert (first.queued, second.queued, other.queued) == (True, False, True)
    assert second.id == first.id
    assert [row.subject for row in rows] == ["first", "third"]


def test_lines_without_a_key_never_collide(client: TestClient, fake_smtp: object) -> None:
    run_async(client, lambda: queue_and_commit("qa.member"))
    run_async(client, lambda: queue_and_commit("qa.member"))

    assert len(run_async(client, read_outbox)) == 2


def test_a_lost_race_on_the_key_returns_the_winner_and_keeps_the_callers_transaction(
    client: TestClient, fake_smtp: object, monkeypatch: pytest.MonkeyPatch
) -> None:
    winner = run_async(client, lambda: queue_and_commit("qa.member", subject="winner", dedupe_key="k"))
    real_find = outbox._find_by_dedupe_key
    calls = []

    async def find_blind_first(session: object, key: str) -> MailOutbox | None:
        calls.append(key)
        return None if len(calls) == 1 else await real_find(session, key)  # type: ignore[arg-type]

    monkeypatch.setattr(outbox, "_find_by_dedupe_key", find_blind_first)  # 먼저 조회한 뒤 다른 요청이 넣은 틈

    async def work() -> tuple[bool, int]:
        async with SessionLocal() as session:
            session.add(MailOutbox(kind="test", to_login="side", subject="s", body="b", state="skipped"))  # 부르는 쪽의 다른 쓰기
            loser = await queue_mail(session, kind="test", to_login="qa.member", subject="loser", body="b", dedupe_key="k")
            await session.commit()
            return loser.queued, loser.id

    queued, row_id = run_async(client, work)

    assert (queued, row_id) == (False, winner.id)
    assert sorted(row.subject for row in run_async(client, read_outbox)) == ["s", "winner"]


def test_queue_mail_does_not_commit(client: TestClient, fake_smtp: object) -> None:
    async def work() -> None:
        async with SessionLocal() as session:
            await queue_mail(session, kind="test", to_login="qa.member", subject="s", body="b", dedupe_key="roll")
            await queue_mail(session, kind="test", to_login="qa.member", subject="s", body="b")
            await session.rollback()

    run_async(client, work)

    assert run_async(client, read_outbox) == []


def test_the_subject_is_cut_to_the_column_length(client: TestClient, fake_smtp: object) -> None:
    run_async(client, lambda: queue_and_commit("qa.member", subject="x" * 500))

    assert len(run_async(client, read_outbox)[0].subject) == outbox.SUBJECT_MAX


def test_created_at_comes_from_the_app_clock(client: TestClient, fake_smtp: object) -> None:
    before = clock.now()
    run_async(client, lambda: queue_and_commit("qa.member"))

    async def read_created() -> object:
        async with SessionLocal() as session:
            return await session.scalar(select(MailOutbox.created_at))

    created = run_async(client, read_created)
    assert clock.as_kst(created).replace(microsecond=0) >= before.replace(microsecond=0)  # type: ignore[arg-type]
