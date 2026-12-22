"""HR 밤 맞추기 시각 — 기동 뒤 첫 회차(따라잡기 · 06:30)와 관리 화면의 다음 시각."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.clock import KST
from app.hr import scheduler
from app.hr.scheduler import CATCH_UP_GRACE_SECONDS, FirstRun, get_first_run
from app.settings import settings
from tests.documents import run_async
from tests.hr import FakeHr, read_runs

NOON = datetime(2026, 12, 22, 12, 0, tzinfo=KST)
UNTIL_NEXT_FROM_NOON = 18.5 * 3600  # 12:00 → 다음 날 06:30


def test_never_synced_waits_for_the_next_0630() -> None:
    assert get_first_run(None, NOON) == FirstRun(UNTIL_NEXT_FROM_NOON, "schedule")


def test_a_recent_success_waits_for_the_next_0630() -> None:
    assert get_first_run(NOON - timedelta(hours=23), NOON) == FirstRun(UNTIL_NEXT_FROM_NOON, "schedule")


def test_an_old_success_catches_up_after_the_grace() -> None:
    assert get_first_run(NOON - timedelta(hours=25), NOON) == FirstRun(CATCH_UP_GRACE_SECONDS, "catch_up")


def test_catch_up_yields_to_a_closer_0630() -> None:
    moment = datetime(2026, 12, 22, 6, 28, tzinfo=KST)

    assert get_first_run(moment - timedelta(days=3), moment) == FirstRun(120.0, "schedule")


def test_exactly_at_0630_means_tomorrow() -> None:
    moment = datetime(2026, 12, 22, 6, 30, tzinfo=KST)

    assert get_first_run(None, moment).delay_seconds == 24 * 3600


def test_utc_moments_are_read_in_kst() -> None:
    moment = datetime(2026, 12, 21, 21, 0, tzinfo=UTC)  # = 12-22 06:00 KST (Postgres가 돌려주는 꼴)

    assert get_first_run(None, moment).delay_seconds == 30 * 60


def test_next_run_is_shown_only_when_auto_sync_is_on(monkeypatch: pytest.MonkeyPatch, hr: FakeHr) -> None:
    assert scheduler.get_next_run_at() is None  # 설정은 있지만 켜지 않았다

    monkeypatch.setattr(settings, "hr_sync_enabled", True)
    next_run = scheduler.get_next_run_at()

    assert next_run is not None and (next_run.astimezone(KST).hour, next_run.astimezone(KST).minute) == (6, 30)
    monkeypatch.setattr(settings, "n8n_hr_token", "")
    assert scheduler.get_next_run_at() is None  # 켜도 키가 없으면 돌지 않는다


def test_a_failed_scheduled_run_is_recorded_and_does_not_raise(client: TestClient, hr: FakeHr) -> None:
    hr.error = ConnectionRefusedError()

    run_async(client, lambda: scheduler.run_scheduled_sync("schedule"))

    last = run_async(client, read_runs)[-1]
    assert (last.trigger, last.outcome, last.detail) == ("schedule", "failure", "source_failed: ConnectionRefusedError")
