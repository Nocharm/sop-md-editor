"""lifespan — 메일이 설정됐을 때만 보내기 고리를 띄우고 내릴 때 끊는다."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from app import main
from app.settings import settings


@pytest.mark.parametrize(("host", "expect_loop"), [("relay.test", True), ("", False)])
def test_the_mail_loop_runs_only_when_mail_is_configured(monkeypatch: pytest.MonkeyPatch, host: str, expect_loop: bool) -> None:
    events: list[str] = []

    async def fake_loop() -> None:
        events.append("started")
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            events.append("cancelled")
            raise

    monkeypatch.setattr(main, "run_mail_loop", fake_loop)
    monkeypatch.setattr(main, "run_review_mail_loop", fake_loop)  # 검토 메일 고리도 같은 켜짐 조건
    monkeypatch.setattr(settings, "smtp_host", host)
    monkeypatch.setattr(settings, "mail_from", "noreply@mail.test")
    monkeypatch.setattr(settings, "mail_domain", "mail.test")
    monkeypatch.setattr(settings, "app_public_url", "http://app.test")

    with TestClient(main.app) as app_client:
        assert app_client.get("/api/health").status_code == 200

    assert events == (["started", "started", "cancelled", "cancelled"] if expect_loop else [])
