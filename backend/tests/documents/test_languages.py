"""Add-a-language tests — the second language is a copy of the source with its block markers, only on drafts, by an author or admin."""

from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.db import SessionLocal
from app.dialect import parse_document
from app.documents.models import Document
from tests.documents.test_lifecycle import post_next_revision
from tests.documents import SRC, apply_utf16_edits, as_user, get_source, list_docs, list_events, list_snapshots, post_doc, put_source, run_async

TABLE_SRC = (
    '---\ndoc_no: "SOP-LG-1"\ntitle: "원료 칭량"\ntype: SOP\nlang: ko\nrev: "1"\ndept: ""\n---\n\n'
    "# 목적\n\n칭량은 ±0.5% 이내로 한다.\n\n"
    "| 항목 | 값 |\n| --- | --- |\n| 온도 | 2–8 ℃ |\n\n"
    "마지막 문단 :icon[warning]\n"
)


def post_source(client: TestClient, revision_id: int, login_id: str, lang: str) -> Any:
    return client.post(f"/api/revisions/{revision_id}/sources", headers=as_user(login_id), json={"lang": lang})


def get_revision(client: TestClient, revision_id: int, login_id: str) -> dict[str, Any]:
    response = client.get(f"/api/revisions/{revision_id}", headers=as_user(login_id))
    assert response.status_code == 200, response.text
    return response.json()


def save_text(client: TestClient, ids: Any, source: str, *, lang: str = "ko", login_id: str = "qa.member") -> None:
    base = get_source(client, ids, login_id, lang)["version"]
    response = put_source(client, ids, login_id, source, base=base, lang=lang)
    assert response.status_code == 200, response.text


def test_add_language_copies_the_source_with_its_markers(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    save_text(client, ids, TABLE_SRC)
    ko = get_source(client, ids, "qa.member")

    response = post_source(client, ids.revision_id, "qa.member", "en")

    assert response.status_code == 201, response.text
    assert response.json()["lang"] == "en" and response.json()["author_login"] == "qa.member"
    en = get_source(client, ids, "qa.member", "en")
    assert [b.id for b in parse_document(en["source"]).blocks] == [b.id for b in parse_document(ko["source"]).blocks]
    en_parsed, ko_parsed = parse_document(en["source"]), parse_document(ko["source"])
    assert en_parsed.front_matter["lang"] == "en"
    assert {k: v for k, v in en_parsed.front_matter.items() if k != "lang"} == {k: v for k, v in ko_parsed.front_matter.items() if k != "lang"}
    assert en["source"].replace("lang: en", "lang: ko", 1) == ko["source"]
    en_snapshots = list_snapshots(client, ids, "en")
    assert [s["reason"] for s in en_snapshots] == ["created"]
    last = list_events(client, ids)[0]
    assert (last["kind"], last["payload"]) == ("language", {"lang": "en", "from_lang": "ko"})


def test_a_heading_stays_without_a_number_through_a_save_a_paste_and_the_second_language(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    head = TABLE_SRC.split("\n\n")[0]
    sent = f"{head}\n\n# 작업 지시 {{#b-h001 .no-number}}\n\n# 작업 지시 {{#b-h001 .no-number}}\n\n제목이던 글 {{#b-p001 .no-number}}\n"

    saved = put_source(client, ids, "qa.member", sent, base=get_source(client, ids, "qa.member")["version"]).json()
    ko = get_source(client, ids, "qa.member")["source"]
    post_source(client, ids.revision_id, "qa.member", "en")

    [pasted] = [block.id for block in parse_document(ko).blocks if block.id not in ("b-h001", "b-p001")]
    assert ko == f"{head}\n\n# 작업 지시 {{#b-h001 .no-number}}\n\n# 작업 지시 {{#{pasted} .no-number}}\n\n제목이던 글 {{#b-p001}}\n"
    assert apply_utf16_edits(sent, saved["id_edits"]) == ko  # the editor puts the same edits on what it sent
    assert get_source(client, ids, "qa.member", "en")["source"] == ko.replace("lang: ko", "lang: en", 1)


def test_add_language_rules(client: TestClient, sysadmin: None) -> None:
    ids = post_doc(client, "qa.member")

    same = post_source(client, ids.revision_id, "qa.member", "ko")
    other = post_source(client, ids.revision_id, "qa.other", "en")
    unknown = post_source(client, ids.revision_id, "qa.member", "fr")
    admin = post_source(client, ids.revision_id, "dev.admin", "en")

    assert same.status_code == 409 and same.json()["detail"]["code"] == "lang_exists"
    assert other.status_code == 403 and other.json()["detail"]["code"] == "not_allowed"
    assert unknown.status_code == 422
    assert admin.status_code == 201 and admin.json()["author_login"] == "dev.admin"

    frozen = post_doc(client, "qa.member", lang="en")

    async def freeze() -> None:
        async with SessionLocal() as session:
            await session.execute(text("UPDATE revisions SET state = 'frozen' WHERE id = :rid"), {"rid": frozen.revision_id})
            await session.commit()

    run_async(client, freeze)
    on_frozen = post_source(client, frozen.revision_id, "qa.member", "ko")
    assert on_frozen.status_code == 409 and on_frozen.json()["detail"]["code"] == "revision_not_draft"


def test_addable_langs_in_revision_out(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")

    assert get_revision(client, ids.revision_id, "qa.member")["addable_langs"] == ["en"]
    assert get_revision(client, ids.revision_id, "prod.member")["addable_langs"] == []
    doc = client.get(f"/api/documents/{ids.document_id}", headers=as_user("qa.member")).json()
    assert doc["revisions"][0]["addable_langs"] == ["en"]

    assert post_source(client, ids.revision_id, "qa.member", "en").status_code == 201
    assert get_revision(client, ids.revision_id, "qa.member")["addable_langs"] == []

    frozen = post_doc(client, "qa.member")

    async def freeze() -> None:
        async with SessionLocal() as session:
            await session.execute(text("UPDATE revisions SET state = 'frozen' WHERE id = :rid"), {"rid": frozen.revision_id})
            await session.commit()

    run_async(client, freeze)
    assert get_revision(client, frozen.revision_id, "qa.member")["addable_langs"] == []


def test_list_copy_follows_the_created_language(client: TestClient) -> None:
    ids = post_doc(client, "qa.member", title="원료 칭량")
    assert post_source(client, ids.revision_id, "qa.member", "en").status_code == 201
    en = get_source(client, ids, "qa.member", "en")["source"]

    save_text(client, ids, en.replace('title: "원료 칭량"', 'title: "Weighing"'), lang="en")

    row = next(r for r in list_docs(client) if r["id"] == ids.document_id)
    assert row["title"] == "원료 칭량"

    ko = get_source(client, ids, "qa.member")["source"]
    save_text(client, ids, ko.replace('title: "원료 칭량"', 'title: "칭량 절차"'))

    row = next(r for r in list_docs(client) if r["id"] == ids.document_id)
    assert row["title"] == "칭량 절차"

    async def read_created_lang() -> str:
        async with SessionLocal() as session:
            return (await session.execute(select(Document.created_lang).where(Document.id == ids.document_id))).scalar_one()

    assert run_async(client, read_created_lang) == "ko"


def test_open_next_copies_both_languages(client: TestClient) -> None:
    ids = post_doc(client, "qa.member")
    clean = SRC.replace('doc_no: ""', 'doc_no: "SOP-LG-NEXT"').replace('rev: ""', 'rev: "1"')
    save_text(client, ids, clean)
    assert post_source(client, ids.revision_id, "qa.member", "en").status_code == 201

    async def publish() -> None:  # 복사한 영어 원문은 장 이름 검사에 걸려 얼릴 수 없다(D23) — 다음 판 복사만 보려고 상태를 직접 바꾼다
        async with SessionLocal() as session:
            await session.execute(text("UPDATE revisions SET state = 'published' WHERE id = :rid"), {"rid": ids.revision_id})
            await session.commit()

    run_async(client, publish)

    response = post_next_revision(client, ids.document_id, "prod.member")

    assert response.status_code == 201, response.text
    new_ids = type(ids)(ids.document_id, response.json()["id"])
    for lang in ("ko", "en"):
        copy = get_source(client, new_ids, "prod.member", lang)
        assert copy["source"] == get_source(client, ids, "prod.member", lang)["source"].replace('rev: "1"', 'rev: "2"')  # 두 언어의 번호가 함께 오른다
        assert copy["author_login"] == "prod.member"
