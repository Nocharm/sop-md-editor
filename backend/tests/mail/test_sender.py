"""보내기 — 가짜 SMTP에 진짜 소켓으로: 도착한 글 · 머리 · 다시 시도 · 영구 거절 · 로그."""

import asyncio
import logging
import re
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import clock
from app.db import SessionLocal
from app.mail import sender
from app.mail.models import MailOutbox
from app.settings import settings
from tests.documents import run_async
from tests.mail import FakeSmtp, make_all_due, queue_and_commit, read_outbox, run_round


def test_a_queued_mail_arrives_with_the_text_intact(client: TestClient, fake_smtp: FakeSmtp) -> None:
    body = "안녕하세요.\n\n검토를 부탁드립니다. ±0.5% 이내.\n.점으로 시작하는 줄\n..두 점\n마지막 줄"
    run_async(client, lambda: queue_and_commit("qa.member", subject="[검토 요청] 원료 칭량 Rev. 2", body=body))

    summary = run_async(client, run_round)

    (mail,) = fake_smtp.read_mails()
    row = run_async(client, read_outbox)[0]
    assert (summary.sent, summary.retried, summary.failed) == (1, 0, 0)
    assert mail.get_content().replace("\r\n", "\n").rstrip("\n") == body  # 전송 줄바꿈은 CRLF
    assert mail["Subject"] == "[검토 요청] 원료 칭량 Rev. 2"
    assert mail["To"] == "qa.member@mail.test"
    assert mail["From"] == "SOP Editor <noreply@mail.test>"
    assert mail.get_content_type() == "text/plain" and mail.get_content_charset() == "utf-8"
    assert (row.state, row.attempts, row.last_error, row.next_attempt_at) == ("sent", 1, None, None)
    assert row.sent_at is not None


def test_the_envelope_uses_the_bare_address_and_the_headers_name_the_mail_domain(client: TestClient, fake_smtp: FakeSmtp) -> None:
    run_async(client, lambda: queue_and_commit("qa.member"))

    run_async(client, run_round)

    (envelope,) = fake_smtp.read_envelopes()
    (mail,) = fake_smtp.read_mails()
    assert envelope == {"X-Envelope-From": ["<noreply@mail.test>"], "X-Envelope-To": ["<qa.member@mail.test>"]}
    assert re.fullmatch(r"<[^<>@]+@mail\.test>", mail["Message-ID"])
    assert mail["Auto-Submitted"] == "auto-generated"
    assert mail["Date"] is not None and mail["Date"].datetime.utcoffset() == timedelta(hours=9)


def test_a_subject_with_a_line_break_cannot_inject_a_header(client: TestClient, fake_smtp: FakeSmtp) -> None:
    run_async(client, lambda: queue_and_commit("qa.member", subject="Hello\r\nBcc: victim@evil.test\nX-Evil: 1"))

    run_async(client, run_round)

    (mail,) = fake_smtp.read_mails()
    assert mail["Bcc"] is None and mail["X-Evil"] is None
    assert mail["Subject"] == "Hello Bcc: victim@evil.test X-Evil: 1"
    assert fake_smtp.read_envelopes()[0]["X-Envelope-To"] == ["<qa.member@mail.test>"]


def test_the_line_separator_and_control_characters_become_spaces() -> None:
    assert sender.clean_header_value("a" + chr(0x2028) + "b\x00c\x7fd\x85e") == "a b c d e"


def test_a_recipient_the_server_rejects_for_good_fails_at_once(client: TestClient, fake_smtp: FakeSmtp) -> None:
    fake_smtp.state.reject.add("gone.user")
    run_async(client, lambda: queue_and_commit("gone.user"))

    summary = run_async(client, run_round)

    row = run_async(client, read_outbox)[0]
    assert (summary.failed, summary.retried) == (1, 0)
    assert (row.state, row.attempts, row.last_error, row.next_attempt_at) == ("failed", 1, "SMTPRecipientsRefused 550", None)
    assert fake_smtp.read_mails() == []


def test_a_temporary_failure_is_retried_later_and_fails_on_the_fifth(client: TestClient, fake_smtp: FakeSmtp) -> None:
    fake_smtp.state.tempfail.add("busy.user")
    run_async(client, lambda: queue_and_commit("busy.user"))
    waits = []

    for attempt in range(1, 5):
        summary = run_async(client, run_round)
        row = run_async(client, read_outbox)[0]
        assert (summary.retried, row.state, row.attempts, row.last_error) == (1, "queued", attempt, "SMTPRecipientsRefused 451")
        waits.append(round((clock.as_kst(row.next_attempt_at) - clock.now()).total_seconds() / 60))  # type: ignore[arg-type]
        assert run_async(client, run_round).sent == 0  # 아직 때가 아니다 — 건드리지 않는다
        run_async(client, make_all_due)
    final = run_async(client, run_round)

    row = run_async(client, read_outbox)[0]
    assert waits == [1, 5, 15, 60]
    assert (final.failed, row.state, row.attempts, row.next_attempt_at) == (1, "failed", 5, None)


def test_a_retry_that_works_marks_the_line_sent(client: TestClient, fake_smtp: FakeSmtp) -> None:
    fake_smtp.state.tempfail.add("busy.user")
    run_async(client, lambda: queue_and_commit("busy.user"))
    run_async(client, run_round)
    fake_smtp.state.tempfail.clear()
    run_async(client, make_all_due)

    run_async(client, run_round)

    row = run_async(client, read_outbox)[0]
    assert (row.state, row.attempts, row.last_error) == ("sent", 2, None)
    assert len(fake_smtp.read_mails()) == 1


def test_one_failing_mail_does_not_stop_the_rest_of_the_round(client: TestClient, fake_smtp: FakeSmtp) -> None:
    fake_smtp.state.reject.add("gone.user")
    for login in ("first.user", "gone.user", "last.user"):
        run_async(client, lambda login=login: queue_and_commit(login))

    summary = run_async(client, run_round)

    assert (summary.sent, summary.failed) == (2, 1)
    assert [mail["To"] for mail in fake_smtp.read_mails()] == ["first.user@mail.test", "last.user@mail.test"]
    assert fake_smtp.state.connections == 1  # 한 바퀴에 접속 하나를 다시 쓴다


def test_the_round_sends_oldest_first_up_to_the_limit(client: TestClient, fake_smtp: FakeSmtp) -> None:
    for number in range(5):
        run_async(client, lambda number=number: queue_and_commit(f"user{number}", subject=f"mail {number}"))

    async def limited() -> sender.RoundSummary:
        async with SessionLocal() as session:
            return await sender.send_due_mails(session, limit=3)

    summary = run_async(client, limited)

    assert summary.sent == 3
    assert [mail["Subject"] for mail in fake_smtp.read_mails()] == ["mail 0", "mail 1", "mail 2"]
    assert [row.state for row in run_async(client, read_outbox)] == ["sent"] * 3 + ["queued"] * 2


def test_skipped_and_failed_lines_are_never_picked(client: TestClient, fake_smtp: FakeSmtp) -> None:
    run_async(client, lambda: queue_and_commit("홍 길동"))  # bad_address → skipped

    assert run_async(client, run_round) == sender.RoundSummary()
    assert fake_smtp.read_mails() == []


def test_an_unreachable_server_fails_every_line_of_the_round_once(client: TestClient, fake_smtp: FakeSmtp, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "smtp_port", 1)  # 아무도 듣지 않는 포트
    for login in ("a.user", "b.user"):
        run_async(client, lambda login=login: queue_and_commit(login))

    summary = run_async(client, run_round)

    rows = run_async(client, read_outbox)
    assert (summary.retried, summary.sent) == (2, 0)
    assert [(row.state, row.attempts, row.last_error) for row in rows] == [("queued", 1, "ConnectionRefusedError")] * 2


def test_a_wrong_password_is_retried_and_the_right_one_logs_in(client: TestClient, fake_smtp: FakeSmtp, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_smtp.state.auth = ("relay-user", "right-password")
    monkeypatch.setattr(settings, "smtp_allow_plaintext_auth", True)  # 가짜 서버는 평문이다
    monkeypatch.setattr(settings, "smtp_username", "relay-user")
    monkeypatch.setattr(settings, "smtp_password", "wrong-password")
    run_async(client, lambda: queue_and_commit("qa.member"))

    run_async(client, run_round)

    row = run_async(client, read_outbox)[0]
    assert (row.state, row.last_error) == ("queued", "SMTPAuthenticationError 535")
    monkeypatch.setattr(settings, "smtp_password", "right-password")
    run_async(client, make_all_due)

    run_async(client, run_round)

    assert run_async(client, read_outbox)[0].state == "sent"


def test_logs_carry_no_address_password_subject_or_body(client: TestClient, fake_smtp: FakeSmtp, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)  # 운영 로그 수준 — DB 드라이버의 DEBUG 로그는 바인딩 값을 싣지만 켜 두는 곳이 없다(hide_parameters는 오류 메시지만 막는다)
    fake_smtp.state.auth = ("relay-user", "right-password")
    fake_smtp.state.reject.add("gone.user")
    monkeypatch.setattr(settings, "smtp_allow_plaintext_auth", True)
    monkeypatch.setattr(settings, "smtp_username", "relay-user")
    monkeypatch.setattr(settings, "smtp_password", "right-password")
    for login in ("qa.member", "gone.user"):
        run_async(client, lambda login=login: queue_and_commit(login, subject="Secret subject 가나다", body="Secret body 라마바"))
    run_async(client, run_round)
    monkeypatch.setattr(settings, "smtp_password", "wrong-password")
    run_async(client, lambda: queue_and_commit("late.user", subject="Secret subject 가나다", body="Secret body 라마바"))
    run_async(client, run_round)

    logged = "\n".join(record.getMessage() + " " + str(record.__dict__) for record in caplog.records)

    assert "mail sent" in logged and "mail failed" in logged
    for secret in ("qa.member", "gone.user", "late.user", "mail.test", "right-password", "wrong-password", "relay-user", "Secret subject", "Secret body"):
        assert secret not in logged


def test_a_line_without_an_address_fails_without_touching_smtp(client: TestClient, fake_smtp: FakeSmtp) -> None:
    async def corrupt() -> None:
        async with SessionLocal() as session:
            session.add(MailOutbox(kind="test", to_login="x", subject="s", body="b", state="queued", next_attempt_at=clock.now()))
            await session.commit()

    run_async(client, corrupt)

    summary = run_async(client, run_round)

    row = run_async(client, read_outbox)[0]
    assert (summary.failed, row.state, row.last_error) == (1, "failed", "no_address")
    assert fake_smtp.state.connections == 0


def test_classify_failure_keeps_only_the_class_and_the_code() -> None:
    import smtplib

    refused = smtplib.SMTPRecipientsRefused({"someone@secret.test": (550, b"5.1.1 <someone@secret.test> user unknown")})
    data_error = smtplib.SMTPDataError(554, b"rejected: secret words")

    assert sender.classify_failure(refused) == sender.SendFailure("SMTPRecipientsRefused 550", permanent=True)
    assert sender.classify_failure(data_error) == sender.SendFailure("SMTPDataError 554", permanent=False)
    assert sender.classify_failure(TimeoutError("secret.host timed out")) == sender.SendFailure("TimeoutError", permanent=False)
    assert sender.classify_failure(smtplib.SMTPRecipientsRefused({"a@b": (451, b"x")})).permanent is False


def test_the_loop_survives_a_failing_round_and_keeps_going(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    calls = []

    async def exploding(_session: object, *, limit: int = 0) -> None:
        calls.append(limit)
        raise RuntimeError("boom with secret@address.test")

    monkeypatch.setattr(sender, "send_due_mails", exploding)
    monkeypatch.setattr(sender, "LOOP_INTERVAL_SECONDS", 0.01)

    async def run() -> None:
        task = asyncio.create_task(sender.run_mail_loop())
        await asyncio.sleep(0.2)
        assert not task.done()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(run())

    assert len(calls) >= 2
    assert "RuntimeError" in caplog.text and "secret@address.test" not in caplog.text
