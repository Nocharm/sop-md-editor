"""Revision lifecycle tests — freeze (checks, stored PDF, one transaction), unfreeze, publish, the next revision and who sees which action."""

import hashlib
import itertools
import re
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db import SessionLocal
from app.dialect import parse_document
from app.documents import lifecycle, service
from app.documents.lifecycle import check_freeze_extras
from app.documents.models import Document, Revision
from app.pdf import service as pdf_service
from app.pdf.models import RevisionPdf
from app.pdf.typst_process import TypstFailed
from tests.documents import (
    DocIds,
    as_user,
    get_source,
    list_docs,
    list_events,
    list_snapshots,
    post_doc,
    put_source,
    run_async,
    save_and_read,
)
from tests.pdf import freeze_revision, read_pdf_pages, read_pdf_text

_DOC_NUMBERS = itertools.count(1)
FM_REV_3 = '---\ndoc_no: "SOP-QA-001"\ntitle: "칭량"\ntype: SOP\nlang: ko\nrev: "3"\n---\n\n# 1 목적\n'


def make_doc_no() -> str:
    """문서 번호는 문서마다 달라야 얼린다(doc_no_taken) — 같은 DB를 쓰는 시험끼리 겹치지 않게."""
    return f"SOP-LC-{next(_DOC_NUMBERS):04d}"


def build_clean_source(doc_no: str, *, rev: str = "1", body: str = "칭량은 ±0.5% 이내로 한다.\n") -> str:
    """SOP 기본 규칙(장 넷 · 머리 칸 · 번호)을 모두 지키는 원문 — 막는 검사가 없다."""
    return (
        f'---\ndoc_no: "{doc_no}"\ntitle: "원료 칭량"\ntype: SOP\nlang: ko\nrev: "{rev}"\ndept: ""\n---\n\n'
        "# 1 목적\n\n원료 칭량 절차를 정한다.\n\n# 2 적용 범위\n\n원료 칭량에 적용한다.\n\n"
        "# 3 책임\n\n품질 담당자가 확인한다.\n\n# 4 절차\n\n" + body
    )


def create_clean_revision(client: TestClient, login_id: str = "qa.member") -> tuple[DocIds, str]:
    ids = post_doc(client, login_id)
    doc_no = make_doc_no()
    save_and_read(client, ids, build_clean_source(doc_no), login_id)
    return ids, doc_no


def post_freeze(client: TestClient, revision_id: int, login_id: str) -> httpx2.Response:
    return client.post(f"/api/revisions/{revision_id}/freeze", headers=as_user(login_id))


def post_unfreeze(client: TestClient, revision_id: int, login_id: str, reason: str) -> httpx2.Response:
    return client.post(f"/api/revisions/{revision_id}/unfreeze", headers=as_user(login_id), json={"reason": reason})


def post_publish(client: TestClient, revision_id: int, login_id: str, approved_on: str, effective_on: str) -> httpx2.Response:
    body = {"approved_on": approved_on, "effective_on": effective_on}
    return client.post(f"/api/revisions/{revision_id}/publish", headers=as_user(login_id), json=body)


def post_next_revision(client: TestClient, document_id: int, login_id: str) -> httpx2.Response:
    return client.post(f"/api/documents/{document_id}/revisions", headers=as_user(login_id))


def get_revision(client: TestClient, revision_id: int, login_id: str = "prod.member") -> dict[str, Any]:
    response = client.get(f"/api/revisions/{revision_id}", headers=as_user(login_id))
    assert response.status_code == 200, response.text
    return response.json()


def get_pdf(client: TestClient, revision_id: int) -> httpx2.Response:
    return client.get(f"/api/revisions/{revision_id}/pdf", headers=as_user("prod.member"))


def read_code(response: httpx2.Response) -> tuple[int, str]:
    return response.status_code, response.json()["detail"]["code"]


def count_stored_pdfs(client: TestClient, revision_id: int) -> int:
    async def count() -> int:
        async with SessionLocal() as session:
            query = select(func.count()).select_from(RevisionPdf).where(RevisionPdf.revision_id == revision_id)
            return (await session.execute(query)).scalar_one()

    return run_async(client, count)


def freeze_and_publish(client: TestClient, ids: DocIds) -> None:
    assert post_freeze(client, ids.revision_id, "qa.member").status_code == 200
    assert post_publish(client, ids.revision_id, "qa.member", "2026-12-01", "2026-12-15").status_code == 200


def test_freeze_blocked_lists_issues(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    source = build_clean_source(make_doc_no(), rev="").replace("# 2 적용 범위\n\n원료 칭량에 적용한다.\n\n", "")
    save_and_read(client, ids, source + "\n# 5 기타\n\n덧붙인 장.\n")

    r = post_freeze(client, ids.revision_id, "qa.member")

    assert read_code(r) == (409, "checks_blocking")
    issues = r.json()["detail"]["issues"]
    assert {"lang": "ko", "code": "section_missing", "line": 0, "args": {"name": "적용 범위"}} in issues
    assert {"lang": "ko", "code": "freeze_rev", "line": 0, "args": {}} in issues
    assert all(set(issue) == {"lang", "code", "line", "args"} for issue in issues)
    assert "section_extra" not in {issue["code"] for issue in issues}  # 경고는 얼림을 막지 않는다
    assert get_revision(client, ids.revision_id)["state"] == "draft"
    assert [event["kind"] for event in list_events(client, ids)] == ["created"]
    assert count_stored_pdfs(client, ids.revision_id) == 0


def test_freeze_stores_pdf_and_locks(client: TestClient) -> None:
    ids, doc_no = create_clean_revision(client)

    r = post_freeze(client, ids.revision_id, "qa.member")

    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["state"], body["actions"]) == ("frozen", ["unfreeze", "publish"])
    assert body["frozen_at"] is not None and body["published_at"] is None
    pdf = get_pdf(client, ids.revision_id)
    text = read_pdf_text(pdf.content)
    assert pdf.status_code == 200 and "DRAFT" not in text and "원료 칭량" in text
    assert pdf.headers["content-disposition"] == f"attachment; filename*=UTF-8''{doc_no}_Rev1_ko.pdf"
    [freeze] = [event for event in list_events(client, ids) if event["kind"] == "freeze"]
    assert (freeze["actor"], freeze["payload"]) == ("qa.member", {"pdf_sha256": hashlib.sha256(pdf.content).hexdigest(), "open_thread_ids": []})
    snapshots = list_snapshots(client, ids)
    assert (snapshots[0]["reason"], snapshots[0]["version"]) == ("freeze", get_source(client, ids, "qa.member")["version"])
    saved = put_source(client, ids, "qa.member", build_clean_source(doc_no, body="바꾼 글\n"), base=snapshots[0]["version"])
    assert read_code(saved) == (409, "revision_not_draft")
    assert read_code(post_freeze(client, ids.revision_id, "qa.member")) == (409, "revision_not_draft")


def test_freeze_by_author_or_admin_only(client: TestClient, sysadmin: None) -> None:
    ids, _ = create_clean_revision(client)

    other = post_freeze(client, ids.revision_id, "prod.member")
    admin = post_freeze(client, ids.revision_id, "dev.admin")

    assert read_code(other) == (403, "not_allowed")
    assert admin.status_code == 200 and admin.json()["state"] == "frozen"
    assert read_code(post_freeze(client, 999999, "qa.member")) == (404, "revision_not_found")


def test_freeze_failure_keeps_the_draft(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    ids, _ = create_clean_revision(client)

    def fail(*_args: object, **_kwargs: object) -> bytes:
        raise TypstFailed("TypstError")

    monkeypatch.setattr(pdf_service, "build_pdf", fail)
    r = post_freeze(client, ids.revision_id, "qa.member")

    assert read_code(r) == (422, "pdf_failed")
    assert get_revision(client, ids.revision_id)["state"] == "draft"
    assert [event["kind"] for event in list_events(client, ids)] == ["created"]
    assert "freeze" not in {snapshot["reason"] for snapshot in list_snapshots(client, ids)}


def test_freeze_is_one_transaction(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """보관본을 두다 실패하면 바꾼 상태도 함께 되돌린다 — 얼린 판에는 늘 보관본이 있다."""
    ids, _ = create_clean_revision(client)

    async def fail_to_store(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("disk full")

    monkeypatch.setattr(lifecycle, "store_revision_pdf", fail_to_store)
    with pytest.raises(RuntimeError):
        post_freeze(client, ids.revision_id, "qa.member")

    assert get_revision(client, ids.revision_id)["state"] == "draft"
    assert [event["kind"] for event in list_events(client, ids)] == ["created"]
    assert count_stored_pdfs(client, ids.revision_id) == 0


def test_freeze_refuses_a_save_that_lands_mid_freeze(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """sqlite에는 FOR UPDATE가 없다 — 검사 · 조판 사이에 들어온 저장은 상태를 바꾸기 전 version 대조가 막는다(PG는 판 잠금이 저장을 기다리게 한다)."""
    ids, doc_no = create_clean_revision(client)
    typeset = lifecycle.typeset_revision

    async def save_then_typeset(*args: Any, **kwargs: Any) -> bytes:
        async with SessionLocal() as other:
            current = (await service.load_source(other, ids.revision_id, "ko")).version
            text = build_clean_source(doc_no, body="검사 뒤에 바꾼 글\n")
            await service.save_source(other, revision_id=ids.revision_id, lang="ko", actor="qa.member", source=text, base_version=current)
        return await typeset(*args, **kwargs)

    monkeypatch.setattr(lifecycle, "typeset_revision", save_then_typeset)
    r = post_freeze(client, ids.revision_id, "qa.member")

    assert read_code(r) == (409, "version_conflict")
    assert get_revision(client, ids.revision_id)["state"] == "draft"
    assert count_stored_pdfs(client, ids.revision_id) == 0


def test_freeze_extras() -> None:
    doc = Document(kind="SOP", title="칭량", created_by="qa.member")

    issues = check_freeze_extras({"ko": parse_document(FM_REV_3)}, document=doc, previous=Revision(rev_label="3"), taken_doc_nos={"SOP-QA-001"})
    blank = check_freeze_extras(
        {"ko": parse_document(FM_REV_3.replace('"SOP-QA-001"', '""').replace('"3"', '" "'))}, document=doc, previous=None, taken_doc_nos=set()
    )
    fresh = check_freeze_extras(
        {"ko": parse_document(FM_REV_3)}, document=doc, previous=Revision(rev_label="2"), taken_doc_nos={"SOP-QA-002"}
    )

    assert {i.code for i in issues} == {"rev_not_changed", "doc_no_taken"}
    assert sorted((i.code, i.severity, i.line, dict(i.args)) for i in issues) == [
        ("doc_no_taken", "block", 0, {"doc_no": "SOP-QA-001"}),
        ("rev_not_changed", "block", 0, {"rev": "3"}),
    ]
    assert {(i.code, i.severity, i.line) for i in blank} == {("freeze_doc_no", "block", 0), ("freeze_rev", "block", 0)}
    assert fresh == []


def test_freeze_extras_through_the_api(client: TestClient) -> None:
    """앞 판과 같은 Rev.와 다른 문서가 쓰는 문서 번호는 얼림을 막는다."""
    first, doc_no = create_clean_revision(client)
    freeze_and_publish(client, first)
    opened = post_next_revision(client, first.document_id, "qa.member").json()
    second = DocIds(first.document_id, opened["id"])
    save_and_read(client, second, build_clean_source(doc_no, rev="1"))  # 이어받은 번호를 사람이 앞 판의 것으로 되돌렸다

    same_rev = post_freeze(client, second.revision_id, "qa.member")
    save_and_read(client, second, build_clean_source(doc_no, rev="2"))
    raised = post_freeze(client, second.revision_id, "qa.member")
    twin = post_doc(client, "qa.member")
    save_and_read(client, twin, build_clean_source(doc_no))
    taken = post_freeze(client, twin.revision_id, "qa.member")

    assert read_code(same_rev) == (409, "checks_blocking")
    assert same_rev.json()["detail"]["issues"] == [{"lang": "ko", "code": "rev_not_changed", "line": 0, "args": {"rev": "1"}}]
    assert raised.status_code == 200 and raised.json()["rev"] == "2"
    assert read_code(taken) == (409, "checks_blocking")
    assert taken.json()["detail"]["issues"] == [{"lang": "ko", "code": "doc_no_taken", "line": 0, "args": {"doc_no": doc_no}}]


def test_actions_by_role(client: TestClient, sysadmin: None) -> None:
    ids, _ = create_clean_revision(client)

    def read_actions(revision_id: int, login_id: str) -> list[str]:
        return get_revision(client, revision_id, login_id)["actions"]

    assert [read_actions(ids.revision_id, who) for who in ("qa.member", "prod.member", "dev.admin")] == [["freeze"], [], ["freeze"]]
    assert post_freeze(client, ids.revision_id, "qa.member").status_code == 200
    frozen = [read_actions(ids.revision_id, who) for who in ("qa.member", "prod.member", "dev.admin")]
    assert frozen == [["unfreeze", "publish"], [], ["unfreeze", "publish"]]
    assert post_publish(client, ids.revision_id, "qa.member", "2026-12-01", "2026-12-15").status_code == 200
    assert [read_actions(ids.revision_id, who) for who in ("qa.member", "prod.member")] == [["open_next"], ["open_next"]]
    opened = post_next_revision(client, ids.document_id, "prod.member").json()
    assert [read_actions(ids.revision_id, who) for who in ("qa.member", "prod.member")] == [[], []]
    assert [read_actions(opened["id"], who) for who in ("prod.member", "qa.member", "dev.admin")] == [["freeze"], [], ["freeze"]]
    document = client.get(f"/api/documents/{ids.document_id}", headers=as_user("prod.member")).json()
    assert [(revision["seq"], revision["actions"]) for revision in document["revisions"]] == [(2, ["freeze"]), (1, [])]


def test_publish_dates(client: TestClient) -> None:
    ids, _ = create_clean_revision(client)

    draft = post_publish(client, ids.revision_id, "qa.member", "2026-12-01", "2026-12-15")
    assert post_freeze(client, ids.revision_id, "qa.member").status_code == 200
    reversed_dates = post_publish(client, ids.revision_id, "qa.member", "2026-12-15", "2026-12-01")
    not_a_date = post_publish(client, ids.revision_id, "qa.member", "2026-13-01", "2026-12-01")
    other = post_publish(client, ids.revision_id, "prod.member", "2026-12-01", "2026-12-15")
    done = post_publish(client, ids.revision_id, "qa.member", "2026-12-01", "2026-12-01")
    again = post_publish(client, ids.revision_id, "qa.member", "2026-12-01", "2026-12-15")

    assert read_code(draft) == (409, "not_frozen")
    assert read_code(reversed_dates) == (422, "dates_order")
    assert not_a_date.status_code == 422
    assert read_code(other) == (403, "not_allowed")
    assert done.status_code == 200, done.text
    body = done.json()
    assert (body["state"], body["approved_on"], body["effective_on"], body["actions"]) == ("published", "2026-12-01", "2026-12-01", ["open_next"])
    assert body["published_at"] is not None and body["frozen_at"] is not None
    [publish] = [event for event in list_events(client, ids) if event["kind"] == "publish"]
    assert publish["payload"] == {"approved_on": "2026-12-01", "effective_on": "2026-12-01"}
    assert read_code(again) == (409, "not_frozen")
    assert get_pdf(client, ids.revision_id).status_code == 200 and count_stored_pdfs(client, ids.revision_id) == 1


def test_open_next_copies_sources(client: TestClient) -> None:
    ids, _ = create_clean_revision(client)

    draft = post_next_revision(client, ids.document_id, "prod.member")
    assert post_freeze(client, ids.revision_id, "qa.member").status_code == 200
    frozen = post_next_revision(client, ids.document_id, "prod.member")
    assert post_publish(client, ids.revision_id, "qa.member", "2026-12-01", "2026-12-15").status_code == 200
    opened = post_next_revision(client, ids.document_id, "prod.member")
    again = post_next_revision(client, ids.document_id, "qa.member")

    assert read_code(draft) == (409, "revision_open") and read_code(frozen) == (409, "revision_open")
    assert opened.status_code == 201, opened.text
    body = opened.json()
    nxt = DocIds(ids.document_id, body["id"])
    active = client.get("/api/templates/SOP", headers=as_user("prod.member")).json()
    assert (body["seq"], body["state"], body["actions"], body["rule_set"]) == (2, "draft", ["freeze"], {"id": active["id"], "version": active["version"]})
    [source] = body["sources"]
    assert (source["lang"], source["version"], source["author_login"]) == ("ko", 1, "prod.member")
    copied = get_source(client, nxt, "prod.member")
    before = get_source(client, ids, "prod.member")["source"]
    assert copied["source"] == before.replace('rev: "1"', 'rev: "2"') != before and copied["can_write"] is True  # 글은 그대로, 번호만 다음 것
    assert body["rev"] == "2" and body["previous"] == {"id": ids.revision_id, "rev": "1", "langs": ["ko"]} and body["next_rev"] is None
    assert [snapshot["reason"] for snapshot in list_snapshots(client, nxt)] == ["created"]
    [created] = list_events(client, nxt)
    assert (created["kind"], created["actor"], created["payload"]) == ("created", "prod.member", {"from_revision": ids.revision_id})
    assert read_code(again) == (409, "revision_open")
    assert [row["revision"]["id"] for row in list_docs(client) if row["id"] == ids.document_id] == [nxt.revision_id]
    assert read_code(post_next_revision(client, 999999, "prod.member")) == (404, "document_not_found")


@pytest.mark.parametrize(
    ("rev", "suggested"),
    [("5.0", "6.0"), ("4", "5"), ("Ver. 1.1", "Ver. 2.0"), ("v09", "v10"), ("1.2.3", "2.0.0"), (" 3 ", "4"), ("", ""), (None, ""), ("A", ""), ("2차", ""), ("1-2", "")],
)
def test_the_next_rev_raises_the_first_number(rev: str | None, suggested: str) -> None:
    assert lifecycle.suggest_next_rev(rev) == suggested


def test_open_next_takes_the_rev_a_person_chose_and_refuses_the_published_one(client: TestClient) -> None:
    ids, _ = create_clean_revision(client)
    freeze_and_publish(client, ids)
    url = f"/api/documents/{ids.document_id}/revisions"

    offered = get_revision(client, ids.revision_id, "qa.member")["next_rev"]
    same = client.post(url, headers=as_user("qa.member"), json={"rev": " 1 "})
    opened = client.post(url, headers=as_user("qa.member"), json={"rev": '1.1 "초안"'})

    assert offered == "2"
    assert read_code(same) == (422, "next_rev_same")
    assert opened.status_code == 201 and opened.json()["rev"] == '1.1 "초안"'
    source = get_source(client, DocIds(ids.document_id, opened.json()["id"]), "qa.member")["source"]
    assert parse_document(source).front_matter["rev"] == '1.1 "초안"'


def test_unfreeze_requires_reason(client: TestClient) -> None:
    ids, doc_no = create_clean_revision(client)

    draft = post_unfreeze(client, ids.revision_id, "qa.member", "반려")
    assert post_freeze(client, ids.revision_id, "qa.member").status_code == 200
    [freeze] = [event for event in list_events(client, ids) if event["kind"] == "freeze"]
    empty = post_unfreeze(client, ids.revision_id, "qa.member", "")
    blank = post_unfreeze(client, ids.revision_id, "qa.member", "   ")
    too_long = post_unfreeze(client, ids.revision_id, "qa.member", "가" * 501)
    other = post_unfreeze(client, ids.revision_id, "prod.member", "반려")
    done = post_unfreeze(client, ids.revision_id, "qa.member", "  EQUIS 반려 — 3장 고침  ")

    assert read_code(draft) == (409, "not_frozen")
    assert [r.status_code for r in (empty, blank, too_long)] == [422, 422, 422]
    assert read_code(other) == (403, "not_allowed")
    assert done.status_code == 200, done.text
    assert (done.json()["state"], done.json()["frozen_at"], done.json()["actions"]) == ("draft", None, ["freeze"])
    assert count_stored_pdfs(client, ids.revision_id) == 0
    assert "DRAFT" in read_pdf_text(get_pdf(client, ids.revision_id).content)
    [unfreeze] = [event for event in list_events(client, ids) if event["kind"] == "unfreeze"]
    assert unfreeze["payload"] == {"reason": "EQUIS 반려 — 3장 고침", "pdf_sha256": freeze["payload"]["pdf_sha256"]}
    base = get_source(client, ids, "qa.member")["version"]
    assert put_source(client, ids, "qa.member", build_clean_source(doc_no, body="고친 글\n"), base=base).status_code == 200


def make_translated_pair(client: TestClient) -> tuple[DocIds, str]:
    """두 언어가 모두 템플릿을 지키는 판 — 영어 쪽은 복사본의 장 이름만 영어로 바꾼 것(D23)."""
    ids, _ = create_clean_revision(client)
    assert client.post(f"/api/revisions/{ids.revision_id}/sources", headers=as_user("qa.member"), json={"lang": "en"}).status_code == 201
    en = get_source(client, ids, "qa.member", "en")
    names = {"목적": "Purpose", "적용 범위": "Scope", "책임": "Responsibilities", "절차": "Procedures"}
    text = en["source"]
    for ko_name, en_name in names.items():
        text = text.replace(f" {ko_name} {{#", f" {en_name} {{#")
    response = put_source(client, ids, "qa.member", text, base=en["version"], lang="en")
    assert response.status_code == 200, response.text
    return ids, get_source(client, ids, "qa.member", "en")["source"]


def test_freeze_is_blocked_by_a_missing_pair(client: TestClient) -> None:
    ids, en = make_translated_pair(client)
    version = get_source(client, ids, "qa.member", "en")["version"]
    put_source(client, ids, "qa.member", en + "\nAn extra paragraph.\n", base=version, lang="en")

    r = post_freeze(client, ids.revision_id, "qa.member")

    assert read_code(r) == (409, "checks_blocking")
    missing = [issue for issue in r.json()["detail"]["issues"] if issue["code"] == "pair_missing"]
    assert [issue["lang"] for issue in missing] == ["ko"] and missing[0]["args"] == {"lang": "en", "text": "An extra paragraph."}
    assert get_revision(client, ids.revision_id)["state"] == "draft"


def test_pair_warnings_do_not_block_freeze(client: TestClient) -> None:
    ids, en = make_translated_pair(client)
    version = get_source(client, ids, "qa.member", "en")["version"]
    put_source(client, ids, "qa.member", en.replace("±0.5%", "±0.9%"), base=version, lang="en")

    r = post_freeze(client, ids.revision_id, "qa.member")

    assert r.status_code == 200, r.text


def test_freeze_two_languages_keeps_one_pdf(client: TestClient) -> None:
    """두 언어 판의 보관본은 한 파일(영어 세트 → 한국어 세트) — 행 하나, 사건의 sha256도 글 하나(D28)."""
    ids, en = make_translated_pair(client)
    doc_no = parse_document(en).front_matter["doc_no"]

    r = post_freeze(client, ids.revision_id, "qa.member")

    assert r.status_code == 200, r.text
    assert count_stored_pdfs(client, ids.revision_id) == 1
    [freeze] = [event for event in list_events(client, ids) if event["kind"] == "freeze"]
    digest = freeze["payload"]["pdf_sha256"]
    assert isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest)
    pdf = get_pdf(client, ids.revision_id)
    assert hashlib.sha256(pdf.content).hexdigest() == digest
    assert pdf.headers["content-disposition"] == f"attachment; filename*=UTF-8''{doc_no}_Rev1_en-ko.pdf"
    pages = read_pdf_pages(pdf.content)
    assert len(pages) == 2 and "Purpose" in pages[0] and "목적" not in pages[0] and "목적" in pages[1]
    assert post_unfreeze(client, ids.revision_id, "qa.member", "반려").status_code == 200
    assert count_stored_pdfs(client, ids.revision_id) == 0
    [unfreeze] = [event for event in list_events(client, ids) if event["kind"] == "unfreeze"]
    assert unfreeze["payload"] == {"reason": "반려", "pdf_sha256": digest}


def test_unfreeze_without_a_stored_pdf_records_null(client: TestClient) -> None:
    """얼림 API 전에 얼린 판처럼 보관본이 없으면 지운 것이 없다 — 사건의 pdf_sha256은 null."""
    ids, _ = create_clean_revision(client)
    freeze_revision(ids.revision_id)

    r = post_unfreeze(client, ids.revision_id, "qa.member", "반려")

    assert r.status_code == 200, r.text
    [unfreeze] = [event for event in list_events(client, ids) if event["kind"] == "unfreeze"]
    assert unfreeze["payload"] == {"reason": "반려", "pdf_sha256": None}
