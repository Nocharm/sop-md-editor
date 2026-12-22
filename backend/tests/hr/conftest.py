"""HR 시험 고정물 — 가짜 웹훅을 끼우고 HR 행 · 기록 · 프로세스 안 상태를 회차마다 비운다."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.hr import client as hr_client
from app.hr import service
from app.settings import settings
from tests.documents import run_async
from tests.hr import HR_TOKEN, HR_URL, FakeHr, clear_hr_rows


@pytest.fixture
def hr(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeHr]:
    """설정된 HR(자동 맞추기는 꺼짐) + 가짜 웹훅 — 시험이 fake.employees · departments를 채운다."""
    fake = FakeHr()
    monkeypatch.setattr(hr_client, "_urlopen", fake)
    monkeypatch.setattr(settings, "n8n_hr_url", HR_URL)
    monkeypatch.setattr(settings, "n8n_hr_token", HR_TOKEN)
    monkeypatch.setattr(settings, "hr_sync_enabled", False)
    monkeypatch.setattr(settings, "hr_sync_delete_cap_pct", 20)
    service.reset_sync_state()
    run_async(client, clear_hr_rows)
    yield fake
    service.reset_sync_state()
    run_async(client, clear_hr_rows)
