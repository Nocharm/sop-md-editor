"""관리자 메일 API — 목록(본문 · 주소 없음) · 빠진 env 이름 · 시험 메일 · 권한."""

import pytest
from fastapi.testclient import TestClient

from app.settings import settings
from tests.documents import as_user, run_async
from tests.mail import FakeSmtp, queue_and_commit, run_round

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
    assert (data["configured"], data["missing"]) == (True, [])
    assert [row["subject"] for row in data["mails"]] == ["mail 2", "mail 1", "mail 0"]
    first = data["mails"][0]
    assert set(first) == {"id", "kind", "to_login", "subject", "state", "attempts", "last_error", "created_at", "sent_at", "next_attempt_at"}
    assert (first["to_login"], first["state"], first["attempts"]) == ("user2", "sent", 1)
    assert "Secret body" not in response.text and "@mail.test" not in response.text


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
    assert "noreply" not in response.text and "pw-do-not-show" not in response.text


def test_test_mail_goes_to_the_calling_admin_and_is_delivered(client: TestClient, sysadmin: None, fake_smtp: FakeSmtp) -> None:
    response = client.post("/api/admin/mail/test", headers=ADMIN)

    assert response.status_code == 202
    assert response.json()["state"] == "queued"
    run_async(client, run_round)
    (mail,) = fake_smtp.read_mails()
    text = mail.get_content()
    assert mail["To"] == "dev.admin@mail.test"
    assert "시험 메일" in text and "test mail" in text and "http://app.test:4000/" in text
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
