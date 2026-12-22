"""메일 시험 고정물 — 가짜 SMTP(진짜 소켓)와 시험마다 비우는 메일 줄 표."""

import asyncio
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.db import SessionLocal
from app.mail.models import MailOutbox
from app.settings import settings
from scripts.fake_smtp_server import FakeSmtpState, start_server
from tests.documents import run_async
from tests.mail import MAIL_DOMAIN, MAIL_FROM, PUBLIC_URL, FakeSmtp


@pytest.fixture
def fake_smtp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeSmtp]:
    """가짜 SMTP를 빈 포트에 띄우고 메일 설정을 그쪽으로 — 시험이 state.reject 등으로 장면을 바꾼다."""
    state = FakeSmtpState(out_dir=tmp_path / "mail")
    loop = asyncio.new_event_loop()
    started = threading.Event()
    holder: dict[str, Any] = {}

    def run() -> None:
        asyncio.set_event_loop(loop)
        server = loop.run_until_complete(start_server(state, "127.0.0.1", 0))
        holder["server"] = server
        holder["port"] = server.sockets[0].getsockname()[1]
        started.set()
        loop.run_forever()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    assert started.wait(5), "fake SMTP did not start"
    monkeypatch.setattr(settings, "smtp_host", "127.0.0.1")
    monkeypatch.setattr(settings, "smtp_port", holder["port"])
    monkeypatch.setattr(settings, "smtp_starttls", False)
    monkeypatch.setattr(settings, "smtp_username", "")
    monkeypatch.setattr(settings, "smtp_password", "")
    monkeypatch.setattr(settings, "mail_from", MAIL_FROM)
    monkeypatch.setattr(settings, "mail_domain", MAIL_DOMAIN)
    monkeypatch.setattr(settings, "app_public_url", PUBLIC_URL)
    yield FakeSmtp(state, holder["port"])
    loop.call_soon_threadsafe(holder["server"].close)
    loop.call_soon_threadsafe(loop.stop)
    thread.join(5)
    loop.close()


async def _clear_outbox() -> None:
    async with SessionLocal() as session:
        await session.execute(delete(MailOutbox))
        await session.commit()


@pytest.fixture(autouse=True)
def clean_outbox(client: TestClient) -> Iterator[None]:
    """메일 줄은 시험마다 비운다(표가 세션 DB에 남는다)."""
    run_async(client, _clear_outbox)
    yield
    run_async(client, _clear_outbox)
