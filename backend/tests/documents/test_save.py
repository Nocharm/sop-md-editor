"""Source save tests — author-only optimistic saves, server block markers as UTF-16 edits, unstorable text, list caches."""

import json
import re
from collections.abc import Awaitable, Callable
from typing import TypeVar

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import SessionLocal
from app.documents import service
from app.documents.models import Revision, RevisionSource
from app.text_input import MAX_SOURCE_CHARS, has_unstorable_char
from tests.documents import (
    FRONT,
    SRC,
    DocIds,
    apply_utf16_edits,
    as_user,
    get_source,
    list_docs,
    post_doc,
    put_source,
    record_loop_use,
    save_and_read,
    source_url,
    utf16_len,
)

Result = TypeVar("Result")


def run_async(client: TestClient, work: Callable[[], Awaitable[Result]]) -> Result:
    return client.portal.call(work)  # type: ignore[union-attr]


def set_state(client: TestClient, ids: DocIds, state: str) -> None:
    async def update() -> None:
        async with SessionLocal() as session:
            await session.execute(text("UPDATE revisions SET state = :state WHERE id = :rid"), {"state": state, "rid": ids.revision_id})
            await session.commit()

    run_async(client, update)


def test_save_only_by_author(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")

    r = put_source(client, ids, "prod.member", SRC, base=1)

    assert r.status_code == 403 and r.json()["detail"]["code"] == "not_author"
    assert get_source(client, ids, "prod.member")["can_write"] is False
    assert get_source(client, ids, "qa.member")["version"] == 1


def test_save_conflict(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")

    assert put_source(client, ids, "qa.member", SRC, base=1).json()["version"] == 2
    r = put_source(client, ids, "qa.member", SRC + "늦게 온 글\n", base=1)

    assert r.status_code == 409 and r.json()["detail"] == {"code": "version_conflict", "current_version": 2}
    assert "늦게 온 글" not in get_source(client, ids, "qa.member")["source"]


def test_save_conflict_when_a_write_lands_after_the_read(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """sqlite에는 FOR UPDATE가 없다 — 읽은 뒤 끼어든 저장은 조건부 UPDATE(저장 차례 5)가 잡는다."""
    ids = post_doc(client, "qa.member")
    read_source = service._lock_source

    async def read_then_race(session: AsyncSession, revision_id: int, lang: service.Lang) -> tuple[Revision, RevisionSource]:
        revision, source = await read_source(session, revision_id, lang)
        await session.execute(text("UPDATE revision_sources SET version = version + 1 WHERE id = :id"), {"id": source.id})
        return revision, source

    monkeypatch.setattr(service, "_lock_source", read_then_race)
    r = put_source(client, ids, "qa.member", SRC, base=1)

    assert r.status_code == 409 and r.json()["detail"] == {"code": "version_conflict", "current_version": 2}
    assert get_source(client, ids, "qa.member")["version"] == 1


def test_save_refused_on_a_frozen_revision(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    set_state(client, ids, "frozen")

    r = put_source(client, ids, "qa.member", SRC, base=1)

    assert r.status_code == 409 and r.json()["detail"]["code"] == "revision_not_draft"
    assert get_source(client, ids, "qa.member")["can_write"] is False


def test_save_returns_utf16_id_edits(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    sent = FRONT + "😀 새 문단\n"

    response = put_source(client, ids, "qa.member", sent, base=1)

    edits = response.json()["id_edits"]
    assert set(response.json()) == {"version", "id_edits", "saved_at"} and set(edits[0]) == {"start", "end", "text"}
    assert apply_utf16_edits(sent, edits) == get_source(client, ids, "qa.member")["source"]
    assert edits[0]["start"] == utf16_len(sent.rstrip("\n"))


def test_save_marks_blocks_off_the_event_loop_and_still_returns_utf16_id_edits(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """50만 자 원문의 해석 · 표지 달기는 0.25초쯤 — 단일 워커의 이벤트 루프를 막지 않게 스레드 풀에서."""
    ids = post_doc(client, "qa.member")
    seen = record_loop_use(monkeypatch)
    sent = FRONT + "😀 새 문단\n"

    response = put_source(client, ids, "qa.member", sent, base=1)

    assert response.status_code == 200, response.text
    assert seen == {"parse_document": [False], "ensure_block_ids": [False], "apply_edits": [False]}
    edits = response.json()["id_edits"]
    assert apply_utf16_edits(sent, edits) == get_source(client, ids, "qa.member")["source"]
    assert edits[0]["start"] == utf16_len(sent.rstrip("\n"))


def test_save_normalizes_line_breaks(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")

    edits = put_source(client, ids, "qa.member", SRC.replace("\n", "\r\n"), base=1).json()["id_edits"]

    stored = get_source(client, ids, "qa.member")["source"]
    assert "\r" not in stored and apply_utf16_edits(SRC, edits) == stored


def test_save_dedupes_copied_ids(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")

    saved = save_and_read(client, ids, FRONT + "가 {#b-aaaa}\n\n가 {#b-aaaa}\n")

    markers = re.findall(r"\{#(b-[a-z0-9]+)\}", saved)
    assert saved.count("{#b-aaaa}") == 1 and len(markers) == len(set(markers))
    assert saved.startswith(FRONT + "가 {#b-aaaa}\n")


def test_save_rejects_unstorable(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    json_headers = {**as_user("qa.member"), "Content-Type": "application/json"}

    nul = put_source(client, ids, "qa.member", SRC + chr(0), base=1)
    # json.dumps는 짝 없는 서로게이트(U+D800)를 JSON 이스케이프로 쓴다 — 브라우저가 보낼 수 있는 꼴
    surrogate = client.put(source_url(ids), headers=json_headers, content=json.dumps({"source": SRC + chr(0xD800), "base_version": 1}))
    too_long = put_source(client, ids, "qa.member", "가" * (MAX_SOURCE_CHARS + 1), base=1)
    zero_base = put_source(client, ids, "qa.member", SRC, base=0)

    assert [r.status_code for r in (nul, surrogate, too_long, zero_base)] == [422, 422, 422, 422]
    assert get_source(client, ids, "qa.member")["version"] == 1
    assert has_unstorable_char(chr(0)) and has_unstorable_char("a" + chr(0xDC00)) and not has_unstorable_char("😀 가 ㎖")


def test_save_updates_list_caches(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    filled = SRC.replace('doc_no: ""', "doc_no: SOP-QA-001").replace('rev: ""', 'rev: "4"').replace('"원료 칭량"', '"원료 칭량 절차"')

    save_and_read(client, ids, filled)
    row = next(r for r in list_docs(client, q="sop-qa-001") if r["id"] == ids.document_id)
    save_and_read(client, ids, filled.replace("doc_no: SOP-QA-001", 'doc_no: ""').replace('"원료 칭량 절차"', '""'))
    cleared = next(r for r in list_docs(client) if r["id"] == ids.document_id)

    assert (row["doc_no"], row["title"], row["revision"]["rev"]) == ("SOP-QA-001", "원료 칭량 절차", "4")
    # 빈 제목은 목록 사본을 비우지 않는다 — 표의 제목 칸은 비울 수 없다
    assert (cleared["doc_no"], cleared["title"], cleared["revision"]["rev"]) == (None, "원료 칭량 절차", "4")


def test_save_on_an_older_revision_keeps_document_caches(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")

    async def add_next_revision() -> None:
        async with SessionLocal() as session:
            first = await session.get(Revision, ids.revision_id)
            assert first is not None
            newer = Revision(document_id=ids.document_id, seq=2, state="draft", rule_set_id=first.rule_set_id, created_by="qa.member")
            session.add(newer)
            await session.flush()
            session.add(RevisionSource(revision_id=newer.id, lang="ko", source=SRC, version=1, author_login="qa.member", updated_by="qa.member"))
            await session.commit()

    run_async(client, add_next_revision)
    save_and_read(client, ids, SRC.replace('doc_no: ""', "doc_no: SOP-OLD-9").replace('rev: ""', 'rev: "2"'))

    revision = client.get(f"/api/revisions/{ids.revision_id}", headers=as_user("qa.member")).json()
    assert revision["rev"] == "2" and revision["document"]["doc_no"] is None
