"""사용량 시험 고정물 — 빈 표와 빈 기억에서 멈춘 시계로 시작한다."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app import clock
from app.usage import counter as usage_counter
from tests.documents import run_async
from tests.usage import FakeClock, add_people, clear_usage, remove_people


@pytest.fixture
def usage_clock(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeClock]:
    """오늘 15시에 멈춘 시계 — 날은 진짜 오늘이다(문서는 진짜 시각으로 만들어진다)."""
    fake = FakeClock(clock.now().replace(hour=15, minute=0, second=0, microsecond=0))
    monkeypatch.setattr(clock, "now", fake)
    monkeypatch.setattr(usage_counter, "counter", usage_counter.UseCounter())
    run_async(client, clear_usage)
    yield fake
    run_async(client, clear_usage)


@pytest.fixture
def people(client: TestClient) -> Iterator[None]:
    run_async(client, add_people)
    yield
    run_async(client, remove_people)
