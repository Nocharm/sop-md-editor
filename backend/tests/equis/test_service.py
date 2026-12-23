"""EQUIS 조회 결과 — 답과 실패 적기 · 새 결과 다시 쓰기 · 같은 번호 함께 기다리기 · 한 질의로 읽기 · 관리 화면의 상태."""

import asyncio
import logging
import threading
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.clock import as_kst, now
from app.db import SessionLocal
from app.documents.models import Document
from app.equis import service
from app.equis.models import EquisLookup
from app.equis.rules import load_facts
from app.equis.service import RECENT, EquisStatus, find_newest_number, load_lookups, lookup_now, read_status
from tests.documents import run_async
from tests.equis import (
    AUTHOR,
    OWNER,
    SECRETS,
    FakeEquis,
    age_lookup,
    clear_lookups,
    make_document,
    make_effective,
    make_number,
    make_raw,
    read_logs,
    read_lookup,
)


def look_up(client: TestClient, number: str, *, fresh: bool = False) -> EquisLookup:
    return run_async(client, lambda: lookup_now(number, fresh=fresh))


async def load_status() -> EquisStatus:
    async with SessionLocal() as session:
        return await read_status(session)


def test_an_answer_is_stored_without_the_names(client: TestClient, equis: FakeEquis) -> None:
    number = make_number()
    equis.rows = [make_effective(number, "4.0"), make_raw(number, "5.0", "In Review")]

    returned = look_up(client, number)
    stored = run_async(client, lambda: read_lookup(number))

    assert stored is not None and (stored.state, stored.failed_at, stored.failure) == ("found", None, None)
    assert returned.facts == stored.facts and as_kst(stored.fetched_at) == returned.fetched_at  # type: ignore[arg-type]
    facts = load_facts(stored.facts)
    assert facts is not None and facts.current is not None and facts.current.version == "4.0"
    assert OWNER not in repr(stored.facts) and AUTHOR not in repr(stored.facts)


def test_a_number_equis_does_not_know_is_an_answer_too(client: TestClient, equis: FakeEquis) -> None:
    number = make_number()
    equis.rows = [make_effective(number)]
    look_up(client, number)
    equis.rows = []  # EQUIS에서 번호가 없어졌다

    gone = look_up(client, number, fresh=True)

    assert (gone.state, gone.facts, gone.failure) == ("not_found", None, None)
    assert gone.fetched_at is not None


def test_a_failed_lookup_keeps_the_facts_it_had(client: TestClient, equis: FakeEquis) -> None:
    number = make_number()
    equis.rows = [make_effective(number)]
    before = look_up(client, number)
    run_async(client, age_lookup(number, timedelta(hours=25)))
    equis.error = ConnectionRefusedError()

    failed = look_up(client, number)
    equis.error = None
    recovered = look_up(client, number, fresh=True)

    assert (failed.state, failed.failure, failed.facts) == ("unavailable", "ConnectionRefusedError", before.facts)
    assert as_kst(failed.fetched_at) == before.fetched_at - timedelta(hours=25)  # type: ignore[arg-type, operator]  # 보이는 값이 언제 것인지는 그대로다
    assert (recovered.state, recovered.failed_at, recovered.failure) == ("found", None, None)


def test_a_first_failure_has_no_facts(client: TestClient, equis: FakeEquis) -> None:
    equis.error = TimeoutError()

    failed = look_up(client, make_number())

    assert (failed.state, failed.facts, failed.fetched_at, failed.failure) == ("unavailable", None, None, "TimeoutError")


@pytest.mark.parametrize("is_failing", [False, True])
def test_a_result_younger_than_ten_minutes_is_used_again(client: TestClient, equis: FakeEquis, is_failing: bool) -> None:
    number = make_number()
    equis.error = ConnectionRefusedError() if is_failing else None
    look_up(client, number)
    asked = len(equis.requests)

    look_up(client, number)
    run_async(client, age_lookup(number, RECENT - timedelta(seconds=30)))
    look_up(client, number)
    assert len(equis.requests) == asked

    look_up(client, number, fresh=True)  # 사람이 다시 눌렀다
    assert len(equis.requests) == 2 * asked
    run_async(client, age_lookup(number, RECENT + timedelta(seconds=30)))
    look_up(client, number)
    assert len(equis.requests) == 3 * asked


def test_the_same_number_is_asked_once_however_many_wait(client: TestClient, equis: FakeEquis) -> None:
    number, other = make_number(), make_number()
    equis.rows = [make_effective(number)]
    equis.gate = threading.Event()

    async def work() -> list[EquisLookup]:
        first = asyncio.create_task(lookup_now(number))
        assert await asyncio.to_thread(equis.arrived.wait, 5)
        waiting = [first, asyncio.create_task(lookup_now(number)), asyncio.create_task(lookup_now(number, fresh=True)), asyncio.create_task(lookup_now(other))]
        await asyncio.sleep(0.05)
        assert equis.gate is not None
        equis.gate.set()
        return await asyncio.gather(*waiting)

    results = run_async(client, work)

    assert [result.state for result in results] == ["found", "found", "found", "not_found"]
    assert sorted(equis.numbers) == sorted([number, other])
    assert service._running == {}


def test_one_person_leaving_does_not_end_the_lookup_of_the_others(client: TestClient, equis: FakeEquis) -> None:
    number = make_number()
    equis.rows = [make_effective(number)]
    equis.gate = threading.Event()

    async def work() -> EquisLookup:
        first = asyncio.create_task(lookup_now(number))
        assert await asyncio.to_thread(equis.arrived.wait, 5)
        second = asyncio.create_task(lookup_now(number))
        await asyncio.sleep(0.05)
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        assert equis.gate is not None
        equis.gate.set()
        return await second

    assert run_async(client, work).state == "found"
    assert equis.numbers == [number]


def test_an_answer_that_breaks_the_rules_is_a_failure_with_its_class_name(
    client: TestClient, equis: FakeEquis, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    number = make_number()
    equis.rows = [make_effective(number)]

    def explode(_rows: Any) -> None:
        raise ZeroDivisionError(number + OWNER)

    monkeypatch.setattr(service, "build_facts", explode)

    with caplog.at_level(logging.DEBUG):
        failed = look_up(client, number)

    assert (failed.state, failed.failure) == ("unavailable", "ZeroDivisionError")
    assert not [secret for secret in (*SECRETS, number) if secret in read_logs(caplog)]


def test_a_failure_to_store_is_logged_by_class_name_only(client: TestClient, equis: FakeEquis, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    number = make_number()

    async def explode(_number: str, _facts: Any) -> EquisLookup:
        raise RuntimeError(number)

    monkeypatch.setattr(service, "_store_answer", explode)

    with caplog.at_level(logging.DEBUG), pytest.raises(RuntimeError):
        look_up(client, number)

    assert "RuntimeError" in read_logs(caplog) and number not in read_logs(caplog)
    assert service._running == {}


def test_logs_carry_no_address_no_name_and_no_number(client: TestClient, equis: FakeEquis, caplog: pytest.LogCaptureFixture) -> None:
    numbers = [make_number() for _ in range(3)]
    equis.rows = [make_effective(numbers[0]), make_raw(numbers[0], "A", "Draft")]

    with caplog.at_level(logging.DEBUG):
        look_up(client, numbers[0])
        look_up(client, numbers[1])
        equis.error = ConnectionRefusedError("http://n8n.test/webhook/secret-path")
        look_up(client, numbers[2])

    logs = read_logs(caplog)
    assert "ConnectionRefusedError" in logs and "received=2" in logs
    assert not [secret for secret in (*SECRETS, *numbers) if secret in logs]


def test_stopping_the_app_ends_a_running_lookup_without_a_result(client: TestClient, equis: FakeEquis) -> None:
    number = make_number()
    equis.gate = threading.Event()

    async def work() -> None:
        waiting = asyncio.create_task(lookup_now(number))
        assert await asyncio.to_thread(equis.arrived.wait, 5)
        await asyncio.wait_for(service.stop_lookups(), 1)
        with pytest.raises(asyncio.CancelledError):
            await waiting

    run_async(client, work)

    assert service._running == {}
    assert run_async(client, lambda: read_lookup(number)) is None


# --- 받아 둔 것 읽기 ---


def test_stored_results_are_read_by_clean_number_and_nothing_is_asked(client: TestClient, equis: FakeEquis) -> None:
    known, unknown = make_number(), make_number()
    look_up(client, known)
    equis.requests.clear()

    async def work() -> dict[str, EquisLookup]:
        async with SessionLocal() as session:
            return await load_lookups(session, [f" {known.lower()} ", known, unknown, None, "", "문서-001"])

    assert set(run_async(client, work)) == {known}
    assert equis.requests == []


# --- 관리 화면의 상태 ---


def test_the_status_counts_the_numbers_of_documents(client: TestClient, equis: FakeEquis) -> None:
    before = run_async(client, load_status).counts
    found, missing, failing, never, stray = (make_number() for _ in range(5))
    for number in (found, missing, failing, never):
        make_document(client, number)
    make_document(client, found)  # 같은 번호의 문서가 둘이어도 번호는 하나다
    equis.rows, equis.failing = [make_effective(found)], {failing}
    for number in (found, missing, failing, stray):
        look_up(client, number)

    after = run_async(client, load_status).counts

    assert {state: after[state] - before[state] for state in after} == {"found": 1, "not_found": 1, "unavailable": 1, "pending": 1, "current": 1, "in_progress": 0, "retired": 0}


def test_the_found_numbers_are_told_apart_by_where_they_stand(client: TestClient, equis: FakeEquis) -> None:
    before = run_async(client, load_status).counts
    in_use, first, both, retired = (make_number() for _ in range(4))
    equis.rows = [make_effective(in_use), make_raw(first, "0.1", "In Review"), make_effective(both), make_raw(both, "5.0", "In Review"), make_raw(retired, "4.0", "Obsolete")]
    for number in (in_use, first, both, retired):
        make_document(client, number)
        look_up(client, number)

    after = run_async(client, load_status).counts

    assert {state: after[state] - before[state] for state in ("found", "current", "in_progress", "retired")} == {"found": 4, "current": 2, "in_progress": 2, "retired": 1}  # 현행 위에 다음 버전이 올라가는 문서는 둘 다에 든다


def test_the_last_failure_is_shown_only_while_it_is_the_latest_result(client: TestClient, equis: FakeEquis) -> None:
    empty = run_async(client, load_status)
    failing, working = make_number(), make_number()
    equis.failing = {failing}
    look_up(client, failing)
    failed = run_async(client, load_status)
    look_up(client, working)
    recovered = run_async(client, load_status)

    assert (empty.last_success_at, empty.last_failure) == (None, None)
    assert failed.last_success_at is None and failed.last_failure is not None and failed.last_failure.reason == "ConnectionResetError"
    assert now() - failed.last_failure.at < timedelta(minutes=1)
    assert recovered.last_failure is None and recovered.last_success_at is not None


def test_the_newest_document_with_a_number_is_the_one_to_test_with(client: TestClient, equis: FakeEquis) -> None:
    number = make_number()
    make_document(client, number.lower())
    make_document(client, "문서-001")  # 물을 수 없는 번호

    async def work(has_numbers: bool) -> str | None:
        async with SessionLocal() as session:
            if not has_numbers:
                await session.execute(update(Document).values(doc_no=None))  # 되돌린다 — commit하지 않는다
            return await find_newest_number(session)

    assert run_async(client, lambda: work(True)) == number
    assert run_async(client, lambda: work(False)) is None
    run_async(client, clear_lookups)
