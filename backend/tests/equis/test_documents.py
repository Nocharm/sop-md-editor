"""문서 API가 싣는 EQUIS 정보 — 목록 · 문서 · 판의 equis와 판정 equis_match. 받아 둔 것만 읽고, EQUIS가 죽어도 저장 · 확정 · 발행은 그대로다."""

import threading
import time
from collections.abc import Callable, Iterator
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from app.db import engine
from app.equis import service
from tests.documents import DocIds, as_user, list_docs, put_source, run_async
from tests.documents.test_lifecycle import build_clean_source, post_freeze, post_next_revision, post_publish
from tests.equis import DOC_URL_BASE, FakeEquis, make_document, make_effective, make_number, make_raw

USER = as_user("qa.member")


def look_up(client: TestClient, number: str) -> None:
    response = client.get("/api/equis/lookup", params={"number": number, "fresh": "true"}, headers=USER)
    assert response.status_code == 200, response.text


def find_row(client: TestClient, ids: DocIds) -> dict[str, Any]:
    [row] = [row for row in list_docs(client) if row["id"] == ids.document_id]
    return row


def get_document(client: TestClient, ids: DocIds) -> dict[str, Any]:
    return client.get(f"/api/documents/{ids.document_id}", headers=USER).json()


def get_revision(client: TestClient, revision_id: int) -> dict[str, Any]:
    return client.get(f"/api/revisions/{revision_id}", headers=USER).json()


@pytest.fixture
def equis_reads() -> Iterator[Callable[[], int]]:
    """그사이 받아 둔 줄의 표를 읽은 질의 수 — 부를 때마다 0부터 다시 센다."""
    statements: list[str] = []

    def record(_conn: object, _cursor: object, statement: str, *_rest: Any) -> None:
        if "equis_lookups" in statement:
            statements.append(statement)

    def take() -> int:
        count = len(statements)
        statements.clear()
        return count

    event.listen(engine.sync_engine, "before_cursor_execute", record)
    yield take
    event.remove(engine.sync_engine, "before_cursor_execute", record)


def test_a_number_not_asked_yet_is_pending_everywhere(client: TestClient, equis: FakeEquis) -> None:
    number = make_number()
    ids = make_document(client, f" {number.lower()} ")

    document = get_document(client, ids)

    pending = {"number": number, "state": "pending", "title": "", "department": "", "current": None, "next": None, "retired": None, "url": None, "checked_at": None}
    assert find_row(client, ids)["equis"] == document["equis"] == document["revisions"][0]["equis"] == pending
    assert document["revisions"][0]["equis_match"] is None
    assert equis.requests == []  # 화면을 여는 것은 묻는 일이 아니다


def test_a_stored_answer_is_on_the_list_the_document_and_the_revision(client: TestClient, equis: FakeEquis) -> None:
    number = make_number()
    ids = make_document(client, number, rev="Rev. 5.0")
    equis.rows = [make_effective(number, "4.0"), make_raw(number, "5.0", "Authorized", DOC_APPROVED_DATE_KST="2026-12-23T00:00:00.000Z")]
    look_up(client, number)

    row, document = find_row(client, ids), get_document(client, ids)

    info = row["equis"]
    assert document["equis"] == document["revisions"][0]["equis"] == get_revision(client, ids.revision_id)["equis"] == info
    assert {key: value for key, value in info.items() if key != "checked_at"} == {
        "number": number, "state": "found", "title": "Weighing of Raw Materials", "department": "QA Team 1",
        "current": {"version": "4.0", "status": "Effective", "approved_on": "2025-02-20", "effective_on": "2025-03-02"},
        "next": {"version": "5.0", "status": "Authorized"}, "retired": None, "url": f"{DOC_URL_BASE}/ui/#doc_info/900001",
    }  # fmt: skip
    assert document["revisions"][0]["equis_match"] == {"state": "in_progress", "version": "5.0", "status": "Authorized", "approved_on": "2026-12-23", "effective_on": None}


def test_each_revision_is_matched_by_its_own_rev(client: TestClient, equis: FakeEquis) -> None:
    number = make_number()
    ids = make_document(client, number)
    source = client.get(f"/api/revisions/{ids.revision_id}/sources/ko", headers=USER).json()
    assert put_source(client, ids, "qa.member", build_clean_source(number, rev="4.0"), base=source["version"]).status_code == 200
    assert post_freeze(client, ids.revision_id, "qa.member").status_code == 200
    assert post_publish(client, ids.revision_id, "qa.member", "2025-02-20", "2025-03-02").status_code == 200
    opened = post_next_revision(client, ids.document_id, "qa.member").json()
    equis.rows = [make_effective(number, "4.0")]
    look_up(client, number)

    def list_matches() -> list[tuple[str, Any]]:
        return [(revision["rev"], revision["equis_match"]) for revision in get_document(client, ids)["revisions"]]

    before = list_matches()
    equis.rows = [make_effective(number, "4.0", DOC_DOCUMENT_STATUS="Superseded"), make_effective(number, "5.0", "2026-12-23", "2027-01-04")]
    look_up(client, number)

    assert before == [("5.0", None), ("4.0", {"state": "current", "version": "4.0", "status": "Effective", "approved_on": "2025-02-20", "effective_on": "2025-03-02"})]
    assert list_matches() == [("5.0", {"state": "current", "version": "5.0", "status": "Effective", "approved_on": "2026-12-23", "effective_on": "2027-01-04"}), ("4.0", None)]
    assert get_revision(client, opened["id"])["equis_match"] == list_matches()[0][1]


def test_a_failed_refresh_still_matches_by_the_facts_we_have(client: TestClient, equis: FakeEquis) -> None:
    number = make_number()
    ids = make_document(client, number, rev="4")
    equis.rows = [make_effective(number, "4.0")]
    look_up(client, number)
    equis.error = ConnectionRefusedError()
    look_up(client, number)

    revision = get_revision(client, ids.revision_id)

    assert (revision["equis"]["state"], revision["equis"]["current"]["version"]) == ("unavailable", "4.0")
    assert revision["equis_match"] == {"state": "current", "version": "4.0", "status": "Effective", "approved_on": "2025-02-20", "effective_on": "2025-03-02"}


@pytest.mark.parametrize("number", ["", "문서-003"])
def test_a_document_without_a_number_to_ask_has_no_equis(client: TestClient, equis: FakeEquis, number: str) -> None:
    ids = make_document(client, number)

    document = get_document(client, ids)

    assert find_row(client, ids)["equis"] is document["equis"] is document["revisions"][0]["equis"] is document["revisions"][0]["equis_match"] is None


def test_off_means_null_and_no_extra_query(client: TestClient, equis: FakeEquis, equis_reads: Callable[[], int], request: pytest.FixtureRequest) -> None:
    number = make_number()
    ids = make_document(client, number, rev="4.0")
    equis.rows = [make_effective(number, "4.0")]
    look_up(client, number)
    request.getfixturevalue("equis_off")
    equis_reads()

    row, document = find_row(client, ids), get_document(client, ids)

    assert row["equis"] is document["equis"] is document["revisions"][0]["equis"] is document["revisions"][0]["equis_match"] is None
    assert equis_reads() == 0


def test_the_list_reads_every_result_in_one_query(client: TestClient, equis: FakeEquis, equis_reads: Callable[[], int]) -> None:
    numbers = [make_number() for _ in range(4)]
    documents = [make_document(client, number) for number in numbers]
    equis.rows = [make_effective(number) for number in numbers[:3]]
    for number in numbers[:3]:
        look_up(client, number)
    equis.requests.clear()
    equis_reads()

    rows = {row["id"]: row["equis"]["state"] for row in list_docs(client) if row["equis"]}

    assert equis_reads() == 1
    assert [rows[ids.document_id] for ids in documents] == ["found", "found", "found", "pending"]
    assert get_document(client, documents[0])["equis"]["state"] == "found" and equis_reads() == 1
    assert equis.requests == []


def test_reading_documents_does_not_wait_for_a_hanging_webhook(client: TestClient, equis: FakeEquis) -> None:
    number = make_number()
    ids = make_document(client, number)
    equis.gate = threading.Event()
    waiting = threading.Thread(target=look_up, args=(client, number))
    waiting.start()
    assert equis.arrived.wait(5)
    started = time.monotonic()

    states = [find_row(client, ids)["equis"]["state"], get_document(client, ids)["equis"]["state"]]

    assert states == ["pending", "pending"] and time.monotonic() - started < 2
    equis.gate.set()
    waiting.join(5)
    assert find_row(client, ids)["equis"]["state"] == "not_found"


def test_saving_confirming_and_publishing_never_ask_equis(client: TestClient, equis: FakeEquis) -> None:
    number = make_number()
    ids = make_document(client, number)
    equis.error = ConnectionRefusedError()
    version = client.get(f"/api/revisions/{ids.revision_id}/sources/ko", headers=USER).json()["version"]

    responses: list[httpx2.Response] = [
        put_source(client, ids, "qa.member", build_clean_source(number, rev="5.0"), base=version),
        post_freeze(client, ids.revision_id, "qa.member"),
        post_publish(client, ids.revision_id, "qa.member", "2026-12-23", "2027-01-04"),
        post_next_revision(client, ids.document_id, "qa.member"),
    ]

    assert [response.status_code for response in responses] == [200, 200, 200, 201]
    assert responses[2].json()["equis"]["state"] == "pending"
    assert equis.requests == [] and service._running == {}


def test_a_stored_line_we_can_no_longer_read_does_not_break_the_list(client: TestClient, equis: FakeEquis, monkeypatch: pytest.MonkeyPatch) -> None:
    number = make_number()
    ids = make_document(client, number)
    equis.rows = [make_effective(number)]
    monkeypatch.setattr(service, "dump_facts", lambda _facts: {"shape": "of another version"})
    look_up(client, number)

    row = find_row(client, ids)

    assert (row["equis"]["state"], row["equis"]["title"], row["equis"]["current"]) == ("found", "", None)
    run_async(client, service.stop_lookups)
