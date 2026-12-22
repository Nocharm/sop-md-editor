"""보내기를 깨는 장면들 — 쓰기가 막힌 DB · 보내는 중 취소 · 느린 응답 · 끊긴 접속 · 묵은 줄 · 한글 제목 · 이벤트 루프."""

import asyncio
import email
import io
import logging
import random
import time
from datetime import timedelta
from email.generator import BytesGenerator
from email.header import decode_header, make_header

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text, update

from app import clock
from app.db import SessionLocal
from app.mail import sender
from app.mail.models import MailOutbox
from app.mail.outbox import queue_mail
from tests.documents import run_async
from tests.mail import FakeSmtp, make_all_due, queue_and_commit, read_outbox, run_round


async def run_sql(statement: str) -> None:
    async with SessionLocal() as session:
        await session.execute(text(statement))
        await session.commit()


def test_a_database_that_refuses_writes_sends_nothing_not_the_same_mail_every_round(client: TestClient, fake_smtp: FakeSmtp) -> None:
    for login in ("qa.member", "second.user"):
        run_async(client, lambda login=login: queue_and_commit(login))
    run_async(client, lambda: run_sql("CREATE TRIGGER no_update BEFORE UPDATE ON mail_outbox BEGIN SELECT RAISE(ABORT, 'disk full'); END"))
    try:
        for _ in range(6):
            run_async(client, sender.run_mail_round)  # 15초 고리가 부르는 바로 그것 — 예외를 삼키고 다음 바퀴로 간다
    finally:
        run_async(client, lambda: run_sql("DROP TRIGGER no_update"))

    assert fake_smtp.read_mails() == []  # 보낼 자격(attempts + 1)을 못 사면 보내지 않는다
    assert [(row.state, row.attempts) for row in run_async(client, read_outbox)] == [("queued", 0)] * 2


def test_when_only_the_result_cannot_be_written_the_mail_goes_out_at_most_five_times(client: TestClient, fake_smtp: FakeSmtp) -> None:
    run_async(client, lambda: queue_and_commit("qa.member"))
    run_async(client, lambda: run_sql("CREATE TRIGGER no_sent BEFORE UPDATE ON mail_outbox WHEN NEW.state = 'sent' BEGIN SELECT RAISE(ABORT, 'disk full'); END"))
    try:
        for _ in range(8):
            run_async(client, sender.run_mail_round)
            run_async(client, make_all_due)  # 시각을 기다리지 않고 매 바퀴 보낼 때가 된 것으로
    finally:
        run_async(client, lambda: run_sql("DROP TRIGGER no_sent"))

    row = run_async(client, read_outbox)[0]
    assert len(fake_smtp.read_mails()) == sender.MAX_ATTEMPTS  # 무한이 아니다
    assert (row.state, row.attempts) == ("failed", sender.MAX_ATTEMPTS)


def test_the_right_to_send_is_bought_before_sending_so_a_restart_does_not_resend_at_once(client: TestClient, fake_smtp: FakeSmtp) -> None:
    run_async(client, lambda: queue_and_commit("qa.member"))
    run_async(client, lambda: run_sql("CREATE TRIGGER no_sent BEFORE UPDATE ON mail_outbox WHEN NEW.state = 'sent' BEGIN SELECT RAISE(ABORT, 'x'); END"))
    try:
        run_async(client, sender.run_mail_round)
        second = run_async(client, sender.run_mail_round)  # 결과를 못 적었어도 다음 시각 전에는 다시 안 나간다
    finally:
        run_async(client, lambda: run_sql("DROP TRIGGER no_sent"))

    row = run_async(client, read_outbox)[0]
    assert second is None
    assert len(fake_smtp.read_mails()) == 1
    assert (row.state, row.attempts) == ("queued", 1)
    assert clock.as_kst(row.next_attempt_at) > clock.now()  # type: ignore[arg-type]


def test_a_queued_line_that_used_up_its_attempts_is_failed_not_sent(client: TestClient, fake_smtp: FakeSmtp) -> None:
    run_async(client, lambda: queue_and_commit("qa.member"))
    run_async(client, lambda: run_sql("UPDATE mail_outbox SET attempts = 5"))

    run_async(client, run_round)

    row = run_async(client, read_outbox)[0]
    assert fake_smtp.read_mails() == []
    assert (row.state, row.last_error, row.next_attempt_at) == ("failed", "attempts_exhausted", None)


def test_a_stale_line_is_skipped_as_expired_and_the_default_is_three_days(client: TestClient, fake_smtp: FakeSmtp) -> None:
    async def work() -> None:
        async with SessionLocal() as session:
            await queue_mail(session, kind="test", to_login="old.user", subject="s", body="b")
            await queue_mail(session, kind="test", to_login="short.user", subject="s", body="b", expires_in=timedelta(minutes=10))
            await queue_mail(session, kind="test", to_login="fresh.user", subject="s", body="b")
            await session.execute(update(MailOutbox).where(MailOutbox.to_login == "old.user").values(expires_at=clock.now() - timedelta(seconds=1)))
            await session.commit()

    run_async(client, work)
    rows = {row.to_login: row for row in run_async(client, read_outbox)}
    assert round((clock.as_kst(rows["fresh.user"].expires_at) - clock.as_kst(rows["fresh.user"].created_at)).total_seconds() / 86400) == 3
    assert round((clock.as_kst(rows["short.user"].expires_at) - clock.as_kst(rows["short.user"].created_at)).total_seconds() / 60) == 10

    summary = run_async(client, run_round)

    rows = {row.to_login: row for row in run_async(client, read_outbox)}
    assert (summary.skipped, summary.sent) == (1, 2)
    assert (rows["old.user"].state, rows["old.user"].last_error, rows["old.user"].attempts) == ("skipped", "expired", 0)
    assert sorted(mail["To"] for mail in fake_smtp.read_mails()) == ["fresh.user@mail.test", "short.user@mail.test"]


def test_cancelling_while_a_mail_is_in_flight_still_records_it_and_does_not_resend(client: TestClient, fake_smtp: FakeSmtp) -> None:
    fake_smtp.state.data_delay = 0.6
    run_async(client, lambda: queue_and_commit("qa.member"))

    async def work() -> None:
        task = asyncio.create_task(sender.run_mail_loop())
        assert await asyncio.to_thread(fake_smtp.state.body_received.wait, 5)  # 릴레이가 본문을 다 받았고 250은 오는 중
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 5)

    run_async(client, work)

    assert [(row.state, row.attempts) for row in run_async(client, read_outbox)] == [("sent", 1)]
    fake_smtp.state.data_delay = 0
    run_async(client, run_round)  # 다음 기동
    assert len(fake_smtp.read_mails()) == 1


def test_cancelling_between_data_and_354_does_not_write_quit_into_the_mail(client: TestClient, fake_smtp: FakeSmtp) -> None:
    fake_smtp.state.ready_delay = 0.5
    run_async(client, lambda: queue_and_commit("qa.member", body="the whole body"))

    async def work() -> None:
        task = asyncio.create_task(sender.run_mail_loop())
        assert await asyncio.to_thread(fake_smtp.state.data_command.wait, 5)  # 본문을 보내기 전 — 이때 끝내면 QUIT이 본문 자리에 들어가던 장면
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 5)

    run_async(client, work)

    (raw,) = fake_smtp.read_raw()
    assert b"QUIT" not in raw and raw.rstrip().endswith(b"the whole body")
    assert [row.state for row in run_async(client, read_outbox)] == ["sent"]


def test_the_wait_after_the_body_is_minutes_not_the_connect_timeout(
    client: TestClient, fake_smtp: FakeSmtp, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sender, "SMTP_TIMEOUT_SECONDS", 0.3)  # 접속 · 인사 기한보다 늦게 와도 본문 뒤 응답이다
    fake_smtp.state.data_delay = 0.8
    run_async(client, lambda: queue_and_commit("qa.member"))

    run_async(client, run_round)

    assert [(row.state, row.attempts) for row in run_async(client, read_outbox)] == [("sent", 1)]
    assert len(fake_smtp.read_mails()) == 1


def test_a_reply_slower_than_the_data_timeout_is_retried_with_the_same_message_id(
    client: TestClient, fake_smtp: FakeSmtp, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sender, "SMTP_DATA_TIMEOUT_SECONDS", 0.3)
    fake_smtp.state.data_delay = 0.8
    run_async(client, lambda: queue_and_commit("qa.member"))

    run_async(client, run_round)
    first = run_async(client, read_outbox)[0]
    run_async(client, make_all_due)
    run_async(client, run_round)

    ids = [mail["Message-ID"] for mail in fake_smtp.read_mails()]
    assert (first.state, first.last_error) == ("queued", "SMTPServerDisconnected")  # 결과를 모르니 다시 — 받은 쪽이 같은 메일로 알아본다
    assert len(ids) == 2 and ids[0] == ids[1]


def test_message_id_is_fixed_per_line_and_differs_between_lines(client: TestClient, fake_smtp: FakeSmtp) -> None:
    run_async(client, lambda: queue_and_commit("a.user", dedupe_key=None))
    run_async(client, lambda: queue_and_commit("b.user"))
    first, second = run_async(client, read_outbox)

    assert sender.build_message(first)["Message-ID"] == sender.build_message(first)["Message-ID"]
    assert sender.build_message(first)["Message-ID"] != sender.build_message(second)["Message-ID"]
    assert sender.build_message(first)["Message-ID"].endswith("@mail.test>")


def test_each_line_is_committed_as_soon_as_it_is_sent(client: TestClient, fake_smtp: FakeSmtp) -> None:
    fake_smtp.state.data_delay = 0.4
    for login in ("a.user", "b.user", "c.user"):
        run_async(client, lambda login=login: queue_and_commit(login))

    async def work() -> list[tuple[str, str, int]]:
        task = asyncio.create_task(run_round())
        while fake_smtp.state.count < 3:  # 셋째 메일의 본문이 릴레이에 닿았고 최종 응답을 기다리는 중
            await asyncio.sleep(0.01)
        midway = [(row.to_login, row.state, row.attempts) for row in await read_outbox()]
        await task
        return midway

    midway = run_async(client, work)

    assert midway == [("a.user", "sent", 1), ("b.user", "sent", 1), ("c.user", "queued", 1)]


def test_the_event_loop_keeps_running_while_the_relay_is_slow(client: TestClient, fake_smtp: FakeSmtp) -> None:
    fake_smtp.state.data_delay = 0.6
    run_async(client, lambda: queue_and_commit("qa.member"))

    async def work() -> float:
        gaps: list[float] = []
        stop = asyncio.Event()

        async def ticker() -> None:
            last = time.monotonic()
            while not stop.is_set():
                await asyncio.sleep(0.01)
                now = time.monotonic()
                gaps.append(now - last)
                last = now

        tick = asyncio.create_task(ticker())
        started = time.monotonic()
        await run_round()
        elapsed = time.monotonic() - started
        stop.set()
        await tick
        assert elapsed >= 0.5  # 정말 느린 응답을 기다렸다
        return max(gaps)

    assert run_async(client, work) < 0.25  # 기다리는 동안 다른 일이 돌았다(루프가 막혔다면 0.6 가까이)


def test_a_connection_the_relay_dropped_is_replaced_without_charging_the_next_mail(client: TestClient, fake_smtp: FakeSmtp) -> None:
    fake_smtp.state.drop_after = 2  # 접속당 둘만 받고 말없이 끊는 릴레이
    for number in range(5):
        run_async(client, lambda number=number: queue_and_commit(f"user{number}"))

    summary = run_async(client, run_round)

    assert (summary.sent, summary.retried, summary.failed) == (5, 0, 0)
    assert [row.attempts for row in run_async(client, read_outbox)] == [1] * 5
    assert fake_smtp.state.connections == 3


def test_a_421_on_a_reused_connection_opens_a_new_one_and_charges_nobody_twice(client: TestClient, fake_smtp: FakeSmtp) -> None:
    fake_smtp.state.busy_after = 1
    for number in range(4):
        run_async(client, lambda number=number: queue_and_commit(f"user{number}"))

    summary = run_async(client, run_round)

    assert (summary.sent, summary.retried, summary.failed) == (4, 0, 0)
    assert [row.attempts for row in run_async(client, read_outbox)] == [1] * 4
    assert len(fake_smtp.read_mails()) == 4


@pytest.mark.parametrize(
    ("reply", "outcome"),
    [
        ("550 5.1.1 <x> user unknown", "failed"),  # 5.1.x — 받는 사람 주소가 없다
        ("554 5.7.1 Relay access denied", "queued"),  # 허용 IP · 정책 — 설정을 고치면 풀린다
        ("550 mailbox unavailable", "queued"),  # 향상 코드가 없으면 단정하지 않는다
        ("451 4.3.0 try later", "queued"),
    ],
)
def test_only_an_unknown_mailbox_fails_at_once(client: TestClient, fake_smtp: FakeSmtp, reply: str, outcome: str) -> None:
    fake_smtp.state.rcpt_replies["x.user"] = reply
    run_async(client, lambda: queue_and_commit("x.user"))

    run_async(client, run_round)

    assert run_async(client, read_outbox)[0].state == outcome


def test_failures_and_retries_are_warnings_and_successes_are_info(
    client: TestClient, fake_smtp: FakeSmtp, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    fake_smtp.state.reject.add("gone.user")
    fake_smtp.state.tempfail.add("busy.user")
    for login in ("ok.user", "gone.user", "busy.user"):
        run_async(client, lambda login=login: queue_and_commit(login))

    run_async(client, run_round)

    levels = {record.getMessage().split(":")[0]: record.levelname for record in caplog.records if record.name == "app.mail.sender"}
    assert levels == {"mail sent": "INFO", "mail failed": "WARNING", "mail retried": "WARNING"}


def test_korean_subjects_with_spaces_survive_folding(client: TestClient) -> None:
    words = ["검토", "요청", "원료", "칭량", "세척", "밸리데이션", "표준작업지침서", "공정", "기록", "관리", "Rev.", "SOP-QA-001", "(마감", "12-30)", "/", "·", "-"]
    generator = random.Random(3)
    subjects = [" ".join(generator.choice(words) for _ in range(generator.randint(2, 30)))[:290].strip() for _ in range(300)]
    subjects.append("[SOP MD Editor] 검토 요청 - SOP-QA-001 원료 칭량 및 혼합 공정 표준작업지침서 Rev. 12 (마감 12-30)")

    for subject in subjects:
        row = MailOutbox(id=7, kind="test", to_login="a", to_address="a@mail.test", subject=subject, body="본문", created_at=clock.now())
        wire = io.BytesIO()
        BytesGenerator(wire).flatten(sender.build_message(row), linesep="\r\n")
        parsed = email.message_from_bytes(wire.getvalue())
        assert str(make_header(decode_header(parsed["Subject"]))) == subject
        assert max(len(line) for line in wire.getvalue().split(b"\r\n")) <= 998


def test_the_body_arrives_intact_in_quoted_printable(client: TestClient, fake_smtp: FakeSmtp) -> None:
    body = "첫 줄\n" + "긴 한글 줄 " * 40 + "\n.점 시작\n끝에 공백 \n=등호 포함 ±0.5%\n"
    run_async(client, lambda: queue_and_commit("qa.member", body=body))

    run_async(client, run_round)

    (mail,) = fake_smtp.read_mails()
    assert mail["Content-Transfer-Encoding"] == "quoted-printable"
    assert mail.get_content().replace("\r\n", "\n") == body
    assert max(len(line) for line in fake_smtp.read_raw()[0].split(b"\r\n")) <= 998
