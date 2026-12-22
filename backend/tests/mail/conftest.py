"""메일 시험 고정물 — 가짜 SMTP(진짜 소켓)와 시험마다 비우는 메일 줄 표."""

import asyncio
import threading
from collections.abc import Callable, Iterator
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


class _Launcher:
    """가짜 SMTP를 저마다 자기 스레드 · 이벤트 루프에 띄운다 — 앱 루프와 따로라 진짜 소켓으로 말한다."""

    def __init__(self, base: Path) -> None:
        self.base = base
        self.stops: list[Callable[[], None]] = []

    def launch(self, **state_fields: Any) -> FakeSmtp:
        state = FakeSmtpState(out_dir=self.base / f"mail{len(self.stops)}", **state_fields)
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

        async def shut_down() -> None:
            """서버를 닫고 아직 도는 접속 처리(늦은 응답을 기다리는 중 등)를 끊은 뒤 루프를 멈춘다 — 닫힌 루프에 코루틴이 남지 않게."""
            holder["server"].close()
            pending = [task for task in asyncio.all_tasks() if task is not asyncio.current_task()]
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            loop.stop()

        def stop() -> None:
            asyncio.run_coroutine_threadsafe(shut_down(), loop)
            thread.join(5)
            loop.close()

        self.stops.append(stop)
        return FakeSmtp(state, holder["port"])


@pytest.fixture
def smtp_launcher(tmp_path: Path) -> Iterator[_Launcher]:
    launcher = _Launcher(tmp_path)
    yield launcher
    for stop in launcher.stops:
        stop()


def point_settings_at(monkeypatch: pytest.MonkeyPatch, port: int) -> None:
    monkeypatch.setattr(settings, "smtp_host", "127.0.0.1")
    monkeypatch.setattr(settings, "smtp_port", port)
    monkeypatch.setattr(settings, "smtp_security", "none")
    monkeypatch.setattr(settings, "smtp_allow_plaintext_auth", False)
    monkeypatch.setattr(settings, "smtp_ca_file", "")
    monkeypatch.setattr(settings, "smtp_username", "")
    monkeypatch.setattr(settings, "smtp_password", "")
    monkeypatch.setattr(settings, "mail_from", MAIL_FROM)
    monkeypatch.setattr(settings, "mail_domain", MAIL_DOMAIN)
    monkeypatch.setattr(settings, "app_public_url", PUBLIC_URL)


@pytest.fixture
def fake_smtp(smtp_launcher: _Launcher, monkeypatch: pytest.MonkeyPatch) -> FakeSmtp:
    """가짜 SMTP를 빈 포트에 띄우고 메일 설정을 그쪽으로 — 시험이 state.reject 등으로 장면을 바꾼다."""
    server = smtp_launcher.launch()
    point_settings_at(monkeypatch, server.port)
    return server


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
