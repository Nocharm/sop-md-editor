"""EQUIS 새로 고치기 고리 — 다시 물을 때 · 차례와 상한 · 세 번 실패하면 멈춤 · 켜졌을 때만 뜨고 내릴 때 끊긴다."""

import asyncio
import logging
import threading
import time
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app import main
from app.clock import KST, now
from app.db import SessionLocal
from app.equis import client as equis_client
from app.equis import refresh, service
from app.equis.models import EquisLookup
from app.equis.refresh import is_due, list_due_numbers, refresh_due_numbers
from app.settings import settings
from tests.documents import run_async
from tests.equis import (
    SECRETS,
    FakeEquis,
    age_lookup,
    make_document,
    make_effective,
    make_number,
    read_logs,
    read_lookup,
    set_state,
    settle_documents,
)

NOON = datetime(2026, 12, 23, 12, 0, tzinfo=KST)


def make_lookup(state: str, *, fetched: timedelta | None = None, failed: timedelta | None = None) -> EquisLookup:
    return EquisLookup(doc_number="X1", state=state, fetched_at=None if fetched is None else NOON - fetched, failed_at=None if failed is None else NOON - failed)


@pytest.mark.parametrize(
    ("lookup", "is_waiting", "expected"),
    [
        (None, False, True),
        (make_lookup("found", fetched=timedelta(hours=23, minutes=59)), False, False),
        (make_lookup("found", fetched=timedelta(hours=24, minutes=1)), False, True),
        (make_lookup("not_found", fetched=timedelta(hours=24, minutes=1)), False, True),
        (make_lookup("found", fetched=timedelta(minutes=59)), True, False),
        (make_lookup("found", fetched=timedelta(minutes=61)), True, True),
        (make_lookup("not_found", fetched=timedelta(minutes=61)), True, True),
        (make_lookup("found", fetched=timedelta(minutes=61)), False, False),
        (make_lookup("unavailable", failed=timedelta(minutes=9)), True, False),
        (make_lookup("unavailable", failed=timedelta(minutes=11)), False, True),
        (make_lookup("unavailable", fetched=timedelta(days=3), failed=timedelta(minutes=9)), True, False),
        (make_lookup("unavailable", fetched=timedelta(minutes=30), failed=timedelta(minutes=11)), False, True),
    ],
)
def test_when_a_number_is_asked_again(lookup: EquisLookup | None, is_waiting: bool, expected: bool) -> None:
    assert is_due(lookup, NOON, is_waiting=is_waiting) is expected


def list_due(client: TestClient) -> list[str]:
    async def work() -> list[str]:
        async with SessionLocal() as session:
            return await list_due_numbers(session, now())

    return run_async(client, work)


def test_waiting_documents_come_first_then_the_never_asked_then_the_oldest(client: TestClient, equis: FakeEquis) -> None:
    run_async(client, settle_documents)
    fresh, old, older, never, frozen, thawed = numbers = [make_number() for _ in range(6)]
    documents = {number: make_document(client, number) for number in numbers}
    make_document(client, "문서-002")
    for number, hours in ((fresh, 2), (old, 25), (older, 48), (frozen, 2), (thawed, 2)):
        run_async(client, lambda number=number: service.lookup_now(number))
        run_async(client, age_lookup(number, timedelta(hours=hours)))
    run_async(client, lambda: set_state(documents[frozen].revision_id, "frozen"))
    run_async(client, lambda: set_state(documents[thawed].revision_id, "published"))

    assert list_due(client) == [frozen, never, older, old]


def test_a_round_asks_at_most_twenty_one_at_a_time(client: TestClient, equis: FakeEquis, monkeypatch: pytest.MonkeyPatch) -> None:
    run_async(client, settle_documents)
    monkeypatch.setattr(refresh, "ROUND_LIMIT", 3)
    numbers = [make_number() for _ in range(4)]
    for number in numbers:
        make_document(client, number)
    at_once: list[int] = []
    answer = equis_client._urlopen

    def count_and_answer(request: object, timeout: float) -> object:
        at_once.append(len(service._running))
        return answer(request, timeout)  # type: ignore[operator]

    monkeypatch.setattr(equis_client, "_urlopen", count_and_answer)

    assert run_async(client, refresh_due_numbers) == 3
    assert len(equis.numbers) == 3 and set(equis.numbers) < set(numbers) and at_once == [1, 1, 1]
    assert run_async(client, refresh_due_numbers) == 1  # 남은 것은 다음 바퀴에
    assert run_async(client, refresh_due_numbers) == 0
    assert set(equis.numbers) == set(numbers)


def test_the_limit_and_the_pause_are_the_agreed_ones() -> None:
    assert (refresh.ROUND_LIMIT, refresh.ROUND_EVERY_SECONDS, refresh.MAX_FAILURES_IN_A_ROW) == (20, 300, 3)
    assert refresh.RETRY_FAILED_AFTER >= service.RECENT  # 더 짧으면 lookup_now가 받아 둔 실패를 돌려주고 묻지 않는다


def test_three_failures_in_a_row_end_the_round(client: TestClient, equis: FakeEquis, caplog: pytest.LogCaptureFixture) -> None:
    run_async(client, settle_documents)
    numbers = [make_number() for _ in range(5)]
    for number in numbers:
        make_document(client, number)
    equis.error = ConnectionRefusedError()

    with caplog.at_level(logging.DEBUG):
        assert run_async(client, refresh_due_numbers) == 3

    assert len(set(equis.numbers)) == 3
    logs = read_logs(caplog)
    assert "stopped after 3 failures in a row: 2 left" in logs
    assert not [secret for secret in (*SECRETS, *numbers) if secret in logs]


def test_a_success_between_failures_keeps_the_round_going(client: TestClient, equis: FakeEquis, monkeypatch: pytest.MonkeyPatch) -> None:
    run_async(client, settle_documents)
    numbers = [make_number() for _ in range(6)]
    for number in numbers:
        make_document(client, number)

    async def list_in_order(_session: object, _moment: datetime) -> list[str]:
        return numbers

    monkeypatch.setattr(refresh, "list_due_numbers", list_in_order)
    equis.failing = {numbers[0], numbers[1], numbers[3], numbers[4]}

    assert run_async(client, refresh_due_numbers) == 6


def test_a_round_that_breaks_does_not_end_the_loop(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    rounds: list[int] = []

    async def refresh_round() -> int:
        rounds.append(len(rounds))
        if len(rounds) == 1:
            raise RuntimeError("secret detail")
        return 2

    monkeypatch.setattr(refresh, "refresh_due_numbers", refresh_round)
    monkeypatch.setattr(refresh, "ROUND_EVERY_SECONDS", 0)

    async def run() -> None:
        task = asyncio.create_task(refresh.run_equis_refresh_loop())
        while len(rounds) < 3:
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(asyncio.wait_for(run(), 5))
    assert "EQUIS refresh failed: RuntimeError" in caplog.text and "secret detail" not in caplog.text


@pytest.mark.parametrize(("table", "expected"), [("edw_test.EQUIS_TEST_TABLE", ["started", "cancelled"]), ("NO_SCHEMA", []), ("", [])])
def test_the_app_starts_the_loop_only_when_the_lookup_is_on(monkeypatch: pytest.MonkeyPatch, webhook: FakeEquis, table: str, expected: list[str]) -> None:
    events: list[str] = []

    async def fake_loop() -> None:
        events.append("started")
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            events.append("cancelled")
            raise

    monkeypatch.setattr(main, "run_equis_refresh_loop", fake_loop)
    monkeypatch.setattr(settings, "equis_edw_table", table)

    with TestClient(main.app) as app_client:
        assert app_client.get("/api/health").status_code == 200

    assert events == expected


def test_the_app_stops_at_once_while_the_webhook_hangs(client: TestClient, equis: FakeEquis, caplog: pytest.LogCaptureFixture) -> None:
    run_async(client, settle_documents)
    number = make_number()
    make_document(client, number)
    equis.rows = [make_effective(number)]
    equis.gate = threading.Event()

    with caplog.at_level(logging.WARNING):
        with TestClient(main.app):
            assert equis.arrived.wait(5)  # 고리가 뜨자마자 물었고 웹훅은 답하지 않는다
            stopping = time.monotonic()
        assert time.monotonic() - stopping < 2

    assert equis.numbers == [number] and service._running == {}
    assert run_async(client, lambda: read_lookup(number)) is None  # 끊긴 조회는 결과를 남기지 않는다
    assert caplog.text == ""
