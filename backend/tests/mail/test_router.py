"""관리자 메일 API — 목록(본문 · 주소 없음) · 받는 사람과 문서 · 최근 7일의 수 · 빠진 env 이름 · 시험 메일 · 권한."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from app import clock
from app.db import SessionLocal
from app.mail.models import MailOutbox
from app.review.mail_texts import DocInfo, PersonNames, build_request_mail
from app.settings import settings
from tests.documents import as_user, run_async
from tests.equis import make_document, make_number
from tests.mail import FakeSmtp, queue_and_commit, read_outbox, run_round

ADMIN = as_user("dev.admin")


def test_non_admins_get_403_on_both_routes(client: TestClient, sysadmin: None) -> None:
    member = as_user("qa.member")

    assert client.get("/api/admin/mail", headers=member).status_code == 403
    assert client.post("/api/admin/mail/test", headers=member).status_code == 403


def test_list_shows_newest_first_without_bodies_or_addresses(client: TestClient, sysadmin: None, fake_smtp: FakeSmtp) -> None:
    for number in range(3):
        run_async(client, lambda number=number: queue_and_commit(f"user{number}", subject=f"mail {number}", body="Secret body"))
    run_async(client, run_round)

    response = client.get("/api/admin/mail", headers=ADMIN)

    data = response.json()
    assert response.status_code == 200
    assert (data["configured"], data["missing"], data["problems"]) == (True, [], [])
    assert [row["subject"] for row in data["mails"]] == ["mail 2", "mail 1", "mail 0"]
    first = data["mails"][0]
    assert set(first) == {"id", "kind", "to_login", "to", "subject", "about", "document", "state", "attempts", "last_error", "created_at", "sent_at", "next_attempt_at", "can_retry"}
    assert (first["to_login"], first["state"], first["attempts"]) == ("user2", "sent", 1)
    assert data["max_attempts"] == 5
    assert "Secret body" not in response.text and "@mail.test" not in response.text


def test_a_line_names_the_person_and_the_document_of_its_subject(client: TestClient, sysadmin: None, fake_smtp: FakeSmtp) -> None:
    number = make_number()
    document = make_document(client, number)

    def make_subject(doc_no: str | None) -> str:
        return build_request_mail(doc=DocInfo("보낼 때의 제목", doc_no, "1"), asker=PersonNames("a"), due_on=date(2026, 12, 30), message="", link=None).subject

    for login_id, doc_no in (("qa.member", number), ("not.in.hr", "SOP-GONE-1"), ("not.in.hr", None)):
        run_async(client, lambda login_id=login_id, doc_no=doc_no: queue_and_commit(login_id, subject=make_subject(doc_no)))

    unnumbered, gone, known = client.get("/api/admin/mail", headers=ADMIN).json()["mails"]

    assert (known["to"]["korean_name"], known["to"]["korean_dept"] != "") == ("품질담당", True)
    assert known["document"] == {"id": document.document_id, "doc_no": number, "title": "원료 칭량"}  # 지금 제목
    assert (gone["to"], gone["document"], gone["about"]) == ({"login_id": "not.in.hr", "name": "", "korean_name": "", "department": "", "korean_dept": ""}, None, "보낼 때의 제목 (SOP-GONE-1 Rev. 1)")
    assert (unnumbered["document"], unnumbered["about"]) == (None, "보낼 때의 제목 (Rev. 1)")


def test_the_week_counts_the_days_and_remembers_the_last_mail(client: TestClient, sysadmin: None, fake_smtp: FakeSmtp) -> None:
    moment = clock.now()

    def make_line(state: str, days_ago: int, *, sent: bool = False) -> MailOutbox:
        at = moment - timedelta(days=days_ago)
        return MailOutbox(kind="test", to_login="qa.member", subject="s", body="b", state=state, created_at=at, sent_at=at if sent else None)

    async def add(*lines: MailOutbox) -> None:
        async with SessionLocal() as session:
            session.add_all(lines)
            await session.commit()

    assert client.get("/api/admin/mail", headers=ADMIN).json()["week"] == {"sent": 0, "failed": 0, "daily": [0] * 7, "last_sent_at": None}
    run_async(client, lambda: add(make_line("sent", 7, sent=True), make_line("failed", 7)))
    old = client.get("/api/admin/mail", headers=ADMIN).json()["week"]
    run_async(client, lambda: add(make_line("sent", 6, sent=True), make_line("sent", 0, sent=True), make_line("sent", 0, sent=True), make_line("failed", 1), make_line("queued", 0), make_line("skipped", 0)))
    week = client.get("/api/admin/mail", headers=ADMIN).json()["week"]

    assert (old["sent"], old["failed"], old["last_sent_at"][:10]) == (0, 0, (moment - timedelta(days=7)).date().isoformat())
    assert (week["sent"], week["failed"], week["daily"]) == (3, 1, [1, 0, 0, 0, 0, 0, 2])
    assert week["last_sent_at"][:16] == moment.isoformat()[:16] and week["last_sent_at"].endswith("+09:00")


def test_list_limit_is_validated_and_applied(client: TestClient, sysadmin: None, fake_smtp: FakeSmtp) -> None:
    for number in range(3):
        run_async(client, lambda number=number: queue_and_commit(f"user{number}"))

    assert len(client.get("/api/admin/mail?limit=2", headers=ADMIN).json()["mails"]) == 2
    assert client.get("/api/admin/mail?limit=0", headers=ADMIN).status_code == 422
    assert client.get("/api/admin/mail?limit=201", headers=ADMIN).status_code == 422
    assert client.get("/api/admin/mail?limit=200", headers=ADMIN).status_code == 200


def test_missing_lists_only_env_names_when_mail_is_off(client: TestClient, sysadmin: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "mail_from", "noreply@mail.test")
    monkeypatch.setattr(settings, "mail_domain", "")
    monkeypatch.setattr(settings, "app_public_url", "http://app.test")
    monkeypatch.setattr(settings, "smtp_password", "pw-do-not-show")

    response = client.get("/api/admin/mail", headers=ADMIN)

    assert response.json()["configured"] is False
    assert response.json()["missing"] == ["SMTP_HOST", "MAIL_DOMAIN"]
    assert response.json()["problems"] == []
    assert "noreply" not in response.text and "pw-do-not-show" not in response.text


def test_test_mail_goes_to_the_calling_admin_and_is_delivered(client: TestClient, sysadmin: None, fake_smtp: FakeSmtp) -> None:
    response = client.post("/api/admin/mail/test", headers=ADMIN)

    assert response.status_code == 202
    assert response.json()["state"] == "queued"
    run_async(client, run_round)
    (mail,) = fake_smtp.read_mails()
    text = mail.get_content()
    assert mail["To"] == "dev.admin@mail.test"
    assert "테스트 메일" in text and "test mail" in text and "http://app.test:4000/" in text
    row = client.get("/api/admin/mail", headers=ADMIN).json()["mails"][0]
    assert (row["id"], row["kind"], row["to_login"], row["state"]) == (response.json()["id"], "test", "dev.admin", "sent")


def test_each_test_mail_press_queues_a_new_line(client: TestClient, sysadmin: None, fake_smtp: FakeSmtp) -> None:
    first = client.post("/api/admin/mail/test", headers=ADMIN).json()["id"]
    second = client.post("/api/admin/mail/test", headers=ADMIN).json()["id"]

    assert first != second


def test_test_mail_is_409_when_mail_is_off(client: TestClient, sysadmin: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "smtp_host", "")

    response = client.post("/api/admin/mail/test", headers=ADMIN)

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "mail_not_configured"
    assert client.get("/api/admin/mail", headers=ADMIN).json()["mails"] == []


def test_test_mail_for_an_unusable_login_id_reports_skipped(client: TestClient, monkeypatch: pytest.MonkeyPatch, fake_smtp: FakeSmtp) -> None:
    monkeypatch.setattr(settings, "app_sysadmins", "bad name")  # 공백은 메일 앞부분에 못 쓴다

    response = client.post("/api/admin/mail/test", headers=as_user("bad name"))

    assert (response.status_code, response.json()["state"]) == (202, "skipped")


def test_unusable_settings_are_listed_by_code_and_switch_mail_off(client: TestClient, sysadmin: None, fake_smtp: FakeSmtp, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "smtp_security", "ssl")
    monkeypatch.setattr(settings, "mail_from", "not an address")
    monkeypatch.setattr(settings, "smtp_password", "pw-do-not-show")

    listed = client.get("/api/admin/mail", headers=ADMIN)
    posted = client.post("/api/admin/mail/test", headers=ADMIN)

    assert (listed.json()["configured"], listed.json()["missing"], listed.json()["problems"]) == (False, [], ["bad_security", "mail_from_invalid"])
    assert "ssl" not in listed.text and "not an address" not in listed.text and "pw-do-not-show" not in listed.text
    assert (posted.status_code, posted.json()["detail"]["code"]) == (409, "mail_not_configured")


async def force_state(mail_id: int, state: str) -> None:
    async with SessionLocal() as session:
        await session.execute(update(MailOutbox).where(MailOutbox.id == mail_id).values(state=state, attempts=5, last_error="SMTPAuthenticationError 535", next_attempt_at=None, expires_at=clock.now() - timedelta(days=1)))
        await session.commit()


@pytest.mark.parametrize("state", ["failed", "skipped"])
def test_retry_puts_a_failed_or_skipped_line_back_in_the_queue_and_it_is_sent(client: TestClient, sysadmin: None, fake_smtp: FakeSmtp, state: str) -> None:
    mail_id = run_async(client, lambda: queue_and_commit("qa.member", subject="Review request")).id
    run_async(client, lambda: force_state(mail_id, state))

    response = client.post(f"/api/admin/mail/{mail_id}/retry", headers=ADMIN)

    assert (response.status_code, response.json()) == (202, {"id": mail_id, "state": "queued"})
    row = run_async(client, read_outbox)[0]
    assert (row.attempts, row.last_error, row.to_address) == (0, None, "qa.member@mail.test")
    assert clock.as_kst(row.expires_at) > clock.now() + timedelta(days=2)  # 묵은 기한이 다시 잡힌다
    run_async(client, run_round)
    assert run_async(client, read_outbox)[0].state == "sent"
    assert len(fake_smtp.read_mails()) == 1


def test_retry_of_a_line_queued_while_mail_was_off_works_once_it_is_on(client: TestClient, sysadmin: None, fake_smtp: FakeSmtp, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "smtp_host", "")
    mail_id = run_async(client, lambda: queue_and_commit("qa.member")).id
    assert run_async(client, read_outbox)[0].last_error == "mail_off"
    assert client.post(f"/api/admin/mail/{mail_id}/retry", headers=ADMIN).status_code == 409  # 아직 꺼져 있다
    monkeypatch.setattr(settings, "smtp_host", "127.0.0.1")

    response = client.post(f"/api/admin/mail/{mail_id}/retry", headers=ADMIN)

    assert response.json()["state"] == "queued"


def test_the_list_says_which_lines_can_be_sent_again(client: TestClient, sysadmin: None, fake_smtp: FakeSmtp) -> None:
    """The screen draws the button from this value alone, so it must agree with what retry takes."""
    ids = {state: run_async(client, lambda: queue_and_commit("a.user")).id for state in ("queued", "sent", "failed", "skipped")}
    for state, mail_id in ids.items():
        run_async(client, lambda mail_id=mail_id, state=state: force_state(mail_id, state))

    listed = {row["id"]: row["can_retry"] for row in client.get("/api/admin/mail", headers=ADMIN).json()["mails"]}

    assert {state: listed[mail_id] for state, mail_id in ids.items()} == {"queued": False, "sent": False, "failed": True, "skipped": True}


def test_retry_refuses_lines_that_are_not_failed_or_skipped(client: TestClient, sysadmin: None, fake_smtp: FakeSmtp) -> None:
    queued = run_async(client, lambda: queue_and_commit("a.user")).id
    sent = run_async(client, lambda: queue_and_commit("b.user")).id
    run_async(client, lambda: force_state(sent, "sent"))

    for mail_id, state in ((queued, "queued"), (sent, "sent")):
        response = client.post(f"/api/admin/mail/{mail_id}/retry", headers=ADMIN)
        assert (response.status_code, response.json()["detail"]) == (409, {"code": "mail_not_retryable", "state": state})


def test_retry_of_a_bad_address_stays_skipped(client: TestClient, sysadmin: None, fake_smtp: FakeSmtp) -> None:
    mail_id = run_async(client, lambda: queue_and_commit("bad name")).id

    response = client.post(f"/api/admin/mail/{mail_id}/retry", headers=ADMIN)

    assert (response.status_code, response.json()["state"]) == (202, "skipped")
    assert run_async(client, read_outbox)[0].last_error == "bad_address"


def test_retry_unknown_id_is_404_and_non_admins_get_403(client: TestClient, sysadmin: None, fake_smtp: FakeSmtp) -> None:
    assert client.post("/api/admin/mail/999999/retry", headers=ADMIN).json()["detail"]["code"] == "mail_not_found"
    assert client.post("/api/admin/mail/0/retry", headers=ADMIN).status_code == 422
    assert client.post("/api/admin/mail/1/retry", headers=as_user("qa.member")).status_code == 403
