"""Document API tests — create from the template skeleton, list, read documents and revisions, table constraints."""

from collections.abc import Awaitable, Callable
from typing import TypeVar

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.db import SessionLocal
from app.dialect import ensure_block_ids, parse_document
from app.documents.models import Document, Revision, RevisionEvent, RevisionSource, SourceSnapshot
from tests.documents import SRC, as_user, get_source, list_docs, post_doc, put_source

Result = TypeVar("Result")


def run_async(client: TestClient, work: Callable[[], Awaitable[Result]]) -> Result:
    return client.portal.call(work)  # type: ignore[union-attr]


def test_create_document_from_skeleton(client: TestClient) -> None:
    ids = post_doc(client, "qa.member", kind="SOP", lang="ko", title="원료 칭량", dept_code="TEAM-QA1")

    src = get_source(client, ids, "qa.member")

    assert (src["version"], src["author_login"], src["can_write"]) == (1, "qa.member", True)
    parsed = parse_document(src["source"])
    assert parsed.front_matter["title"] == "원료 칭량" and ensure_block_ids(parsed) == []
    assert (parsed.front_matter["type"], parsed.front_matter["lang"], parsed.front_matter["dept"]) == ("SOP", "ko", "품질보증1팀")
    assert list_docs(client)[0]["revision"]["state"] == "draft"


def test_create_document_with_a_number_and_a_rev(client: TestClient) -> None:
    body = {"kind": "SOP", "lang": "ko", "title": "원료 칭량", "doc_no": ' SOP-"7"-001 ', "rev": "5.0"}
    created = client.post("/api/documents", headers=as_user("qa.member"), json=body)
    assert created.status_code == 201, created.text

    [row] = [row for row in list_docs(client) if row["id"] == created.json()["document_id"]]
    assert (row["doc_no"], row["revision"]["rev"]) == ('SOP-"7"-001', "5.0")  # 글자 그대로 — 따옴표가 머리를 깨지 않는다
    source = client.get(f"/api/revisions/{created.json()['revision_id']}/sources/ko", headers=as_user("qa.member")).json()["source"]
    assert ensure_block_ids(parse_document(source)) == [] and parse_document(source).issues == ()


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_create_in_each_language(client: TestClient, lang: str) -> None:
    ids = post_doc(client, "qa.lead", kind="WI", lang=lang, title="작업 지시", dept_code="TEAM-QA1")

    parsed = parse_document(get_source(client, ids, "qa.lead", lang)["source"])

    assert (parsed.front_matter["lang"], parsed.front_matter["type"]) == (lang, "WI")
    assert parsed.front_matter["dept"] == {"ko": "품질보증1팀", "en": "QA Team 1"}[lang]
    assert parsed.blocks and all(block.id for block in parsed.blocks)


def test_create_rejects_unknown_kind_and_department(client: TestClient) -> None:
    body = {"kind": "SOP", "lang": "ko", "title": "원료 칭량"}

    kind = client.post("/api/documents", headers=as_user("qa.member"), json={**body, "kind": "NOPE"})
    dept = client.post("/api/documents", headers=as_user("qa.member"), json={**body, "dept_code": "TEAM-NOPE"})
    lang = client.post("/api/documents", headers=as_user("qa.member"), json={**body, "lang": "ja"})

    assert kind.status_code == 422 and kind.json()["detail"]["code"] == "kind_unknown"
    assert dept.status_code == 422 and dept.json()["detail"]["code"] == "unknown_department"
    assert lang.status_code == 422


def test_list_row_shape_and_filters(client: TestClient) -> None:
    ids = post_doc(client, "qa.member", kind="WI", lang="en", title="Line clearance 7f3")

    rows = list_docs(client, q="CLEARANCE 7F3")
    by_kind = list_docs(client, kind="SOP")

    assert [row["id"] for row in rows] == [ids.document_id]
    row = rows[0]
    assert set(row) == {"id", "doc_no", "title", "kind", "dept_code", "revision", "equis"}
    assert (row["title"], row["kind"], row["doc_no"], row["dept_code"]) == ("Line clearance 7f3", "WI", None, None)
    assert set(row["revision"]) == {"id", "seq", "state", "rev", "authors", "updated_at", "is_imported_draft"}
    assert (row["revision"]["id"], row["revision"]["seq"], row["revision"]["rev"]) == (ids.revision_id, 1, None)
    assert row["revision"]["authors"] == [{"lang": "en", "login_id": "qa.member", "name": "품질담당"}]
    assert ids.document_id not in {r["id"] for r in by_kind} and all(r["kind"] == "SOP" for r in by_kind)
    assert list_docs(client, q="%") == []


def test_document_and_revision_reads(client: TestClient) -> None:
    ids = post_doc(client, "qa.member", title="원료 보관")

    document = client.get(f"/api/documents/{ids.document_id}", headers=as_user("prod.member")).json()
    revision = client.get(f"/api/revisions/{ids.revision_id}", headers=as_user("prod.member")).json()

    assert (document["id"], document["title"], document["kind"], document["doc_no"]) == (ids.document_id, "원료 보관", "SOP", None)
    assert document["revisions"] == [revision]
    assert revision["document"] == {"id": ids.document_id, "doc_no": None, "title": "원료 보관", "kind": "SOP"}
    assert (revision["id"], revision["seq"], revision["state"], revision["rev"]) == (ids.revision_id, 1, "draft", None)
    assert revision["rule_set"]["version"] >= 1 and isinstance(revision["rule_set"]["id"], int)
    assert [revision[key] for key in ("frozen_at", "published_at", "approved_on", "effective_on")] == [None] * 4
    [source] = revision["sources"]
    assert set(source) == {"lang", "version", "author_login", "author_name", "updated_at", "updated_by"}
    assert (source["lang"], source["version"], source["author_login"], source["author_name"]) == ("ko", 1, "qa.member", "품질담당")


def test_unknown_ids_are_404(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    missing = {
        "/api/documents/999999": "document_not_found",
        "/api/revisions/999999": "revision_not_found",
        "/api/revisions/999999/sources/ko": "revision_not_found",
        f"/api/revisions/{ids.revision_id}/sources/en": "source_not_found",
        "/api/snapshots/999999": "snapshot_not_found",
    }

    found = {url: client.get(url, headers=as_user("qa.member")) for url in missing}

    assert {url: (r.status_code, r.json()["detail"]["code"]) for url, r in found.items()} == {
        url: (404, code) for url, code in missing.items()
    }


def test_validation_error_hides_input(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")

    long_title = client.post("/api/documents", headers=as_user("qa.member"), json={"kind": "SOP", "lang": "ko", "title": "가" * 400})
    bad_save = put_source(client, ids, "qa.member", SRC + chr(0), base=1)

    for response in (long_title, bad_save):
        assert response.status_code == 422
        assert all(set(item) == {"type", "loc", "msg"} for item in response.json()["detail"])
        assert "가가가" not in response.text and "칭량" not in response.text


def test_text_inputs_reject_unstorable(client: TestClient) -> None:
    """DB까지 가는 글 칸은 모두 StoredText — Postgres는 NUL을 받지 못해 422가 아니면 500이 난다(sqlite는 받아 준다)."""
    ids = post_doc(client, "qa.member")
    body = {"kind": "SOP", "lang": "ko", "title": "원료 칭량"}
    nul = chr(0)

    responses = [
        client.get("/api/documents", params={"q": "a" + nul}, headers=as_user("qa.member")),
        client.get("/api/documents", params={"kind": "SOP" + nul}, headers=as_user("qa.member")),
        client.post("/api/documents", headers=as_user("qa.member"), json={**body, "kind": "SOP" + nul}),
        client.post("/api/documents", headers=as_user("qa.member"), json={**body, "dept_code": "TEAM-QA1" + nul}),
        client.put(f"/api/revisions/{ids.revision_id}/sources/ko/author", headers=as_user("qa.member"), json={"login_id": "qa.lead" + nul}),
    ]

    assert [r.status_code for r in responses] == [422] * 5


def test_migrated_tables_enforce_checks_and_cascade(client: TestClient) -> None:
    """compare_metadata는 CHECK 제약 차이를 못 본다 — 마이그레이션된 DB에 직접 부딪쳐 본다."""
    ids = post_doc(client, "qa.member")
    assert put_source(client, ids, "qa.member", SRC, base=1).status_code == 200
    bad_values = [
        "UPDATE revisions SET state = 'review' WHERE id = :rid",
        "UPDATE revision_sources SET lang = 'ja' WHERE revision_id = :rid",
        "UPDATE revision_events SET kind = 'edit' WHERE revision_id = :rid",
        "UPDATE source_snapshots SET reason = 'manual' WHERE source_id IN (SELECT id FROM revision_sources WHERE revision_id = :rid)",
    ]

    async def try_update(statement: str) -> str:
        async with SessionLocal() as session:
            try:
                await session.execute(text(statement), {"rid": ids.revision_id})
            except IntegrityError:
                return "rejected"
            finally:
                await session.rollback()
        return "accepted"

    async def count_rows() -> tuple[int, int, int, int]:
        async with SessionLocal() as session:
            source_ids = select(RevisionSource.id).where(RevisionSource.revision_id == ids.revision_id)
            queries = (
                select(func.count()).select_from(Revision).where(Revision.document_id == ids.document_id),
                select(func.count()).select_from(RevisionSource).where(RevisionSource.revision_id == ids.revision_id),
                select(func.count()).select_from(SourceSnapshot).where(SourceSnapshot.source_id.in_(source_ids)),
                select(func.count()).select_from(RevisionEvent).where(RevisionEvent.revision_id == ids.revision_id),
            )
            counts = [(await session.execute(query)).scalar_one() for query in queries]
            return counts[0], counts[1], counts[2], counts[3]

    async def delete_document() -> bool:
        async with SessionLocal() as session:
            await session.execute(text("DELETE FROM documents WHERE id = :id"), {"id": ids.document_id})
            await session.commit()
            return await session.get(Document, ids.document_id) is None

    assert [run_async(client, lambda s=statement: try_update(s)) for statement in bad_values] == ["rejected"] * 4
    assert run_async(client, count_rows) == (1, 1, 2, 1)
    assert run_async(client, delete_document) and run_async(client, count_rows) == (0, 0, 0, 0)
