"""AI 시험 고정물 — 설정을 끈 채로 시작해 시험이 켜고, 모델 쉼 · 진행 수 · 기록을 회차마다 비운다."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.ai import llm, usage
from app.settings import settings
from tests.ai import clear_calls
from tests.documents import run_async


@pytest.fixture(autouse=True)
def ai_clean(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """AI는 꺼진 채로 시작 — 시험이 필요한 줄만 켠다. 시험 안의 토큰 · 주소는 합성."""
    for name, value in (
        ("ai_enabled", False), ("ai_base_url", ""), ("ai_api_token", ""), ("ai_model", ""), ("ai_endpoints", ""),
        ("ai_timeout_seconds", 120), ("ai_max_tokens", 8000), ("ai_max_concurrency", 2),
    ):
        monkeypatch.setattr(settings, name, value)
    llm.reset_state()
    monkeypatch.setattr(usage, "_last_purge_at", None)
    run_async(client, clear_calls)
    yield
    llm.reset_state()
    run_async(client, clear_calls)
