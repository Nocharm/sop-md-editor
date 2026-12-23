"""대조 끝(D66) — 들여온 초안은 작성자가 원래 Word와 대조를 끝내야 얼릴 수 있고, 발행할 때 원래 Word를 지운다(D67). 확인 목록의 자리와 상태."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.documents import lifecycle
from app.imports.models import WordImport, WordImportImage
from tests.documents import DocIds, as_user, get_source, list_docs, list_events, put_source, run_async
from tests.documents.test_lifecycle import post_freeze, post_next_revision, post_publish, read_code
from tests.imports import (
    build_korean_docx,
    build_two_language_docx,
    call,
    confirm,
    create_document,
    get_revision,
    icon_line,
    make_emf,
    make_imported,
    make_picture,
    picture_line,
    read_import,
    read_versions,
    refuse_code,
)


def add_language(client: TestClient, ids: DocIds, lang: str, login_id: str = "qa.member") -> None:
    response = client.post(f"/api/revisions/{ids.revision_id}/sources", headers=as_user(login_id), json={"lang": lang})
    assert response.status_code == 201, response.text


def hand_over(client: TestClient, ids: DocIds, lang: str, to_login: str) -> None:
    response = client.put(f"/api/revisions/{ids.revision_id}/sources/{lang}/author", headers=as_user("qa.member"), json={"login_id": to_login})
    assert response.status_code == 200, response.text


def read_file_state(client: TestClient, import_id: int) -> dict[str, Any]:
    """행에 남은 것 — 파일 바이트 · 해시 · 보고 · 그림 수."""

    async def read() -> dict[str, Any]:
        async with SessionLocal() as session:
            query = select(WordImport.data, WordImport.sha256, WordImport.file_name, WordImport.report, WordImport.state).where(WordImport.id == import_id)
            data, sha256, file_name, report, state = (await session.execute(query)).one()
            images = len(list(await session.scalars(select(WordImportImage.asset_id).where(WordImportImage.import_id == import_id))))
            return {"size": len(data) if data is not None else None, "sha256": sha256, "file_name": file_name, "report": report, "state": state, "images": images}

    return run_async(client, read)


def freeze_checked(client: TestClient, view: dict[str, Any], ids: DocIds) -> None:
    """대조를 끝내고 얼린다."""
    assert confirm(client, view["id"], read_versions(client, ids)).status_code == 200
    response = post_freeze(client, ids.revision_id, "qa.member")
    assert response.status_code == 200, response.text


def test_an_imported_draft_can_be_frozen_only_after_the_author_has_compared_it(client: TestClient) -> None:
    view, ids = make_imported(client)
    sources = {lang: get_source(client, ids, "qa.member", lang) for lang in ("ko", "en")}

    blocked = post_freeze(client, ids.revision_id, "qa.member")
    done = confirm(client, view["id"], read_versions(client, ids))
    frozen = post_freeze(client, ids.revision_id, "qa.member")

    assert read_code(blocked) == (409, "checks_blocking")
    assert blocked.json()["detail"]["issues"] == [{"lang": "en", "code": "import_not_confirmed", "line": 0, "args": {}}]  # 판 전체의 것이라 한 번
    assert done.status_code == 200, done.text
    imported = done.json()["imported"]
    assert (imported["is_confirmed"], imported["confirmed_by"]["login_id"], imported["actions"]) == (True, "qa.member", ["delete_file", "change_print"])
    assert imported["confirmed_at"] is not None and done.json()["sources"] == [
        {key: item[key] for key in ("lang", "version", "author_login", "author_name", "updated_at")} | {"updated_by": "qa.member"} for item in (sources["en"], sources["ko"])
    ]  # 확정은 원문을 바꾸지 않는다
    assert {lang: get_source(client, ids, "qa.member", lang)["source"] for lang in ("ko", "en")} == {lang: item["source"] for lang, item in sources.items()}
    assert frozen.status_code == 200, frozen.text
    assert [(event["kind"], event["actor"], event["payload"]) for event in list_events(client, ids)][1:] == [
        ("import_confirm", "qa.member", {"import_id": view["id"]}),
        ("import", "qa.member", {"import_id": view["id"], "layout": "sets_ko_en", "langs": ["en", "ko"]}),
    ]


def test_only_an_author_or_an_admin_can_finish_the_check(client: TestClient, sysadmin: None) -> None:
    view, ids = make_imported(client)
    hand_over(client, ids, "en", "prod.member")
    versions = read_versions(client, ids)

    actions = {login: get_revision(client, ids, login)["imported"]["actions"] for login in ("qa.member", "prod.member", "dev.admin", "qa.lead")}
    refused = confirm(client, view["id"], versions, "qa.lead")
    by_the_translator = confirm(client, view["id"], versions, "prod.member")  # 원문의 작성자 중 하나면 된다

    assert actions == {login: ["confirm", "delete_file", "change_print"] if login != "qa.lead" else [] for login in actions}
    assert refuse_code(refused) == (403, {"code": "not_allowed"})
    assert by_the_translator.status_code == 200 and by_the_translator.json()["imported"]["confirmed_by"]["login_id"] == "prod.member"


def test_a_check_of_older_texts_does_not_count(client: TestClient) -> None:
    """화면이 본 뒤 누가 고쳤거나 언어를 더했으면 다시 본다 — 본 적 없는 글을 대조한 것이 되지 않게."""
    view, ids = make_imported(client, build_korean_docx("시험실의 모든 저울에 적용한다."))
    seen = read_versions(client, ids)
    source = get_source(client, ids, "qa.member")["source"]
    assert put_source(client, ids, "qa.member", source.replace("모든 저울", "저울"), base=1).status_code == 200

    stale = confirm(client, view["id"], seen)
    not_there = confirm(client, view["id"], {"ko": 2, "en": 1})
    add_language(client, ids, "en")
    never_opened = confirm(client, view["id"], {"ko": 2, "en": 0})
    without_the_new_language = confirm(client, view["id"], {"ko": 2})
    current = confirm(client, view["id"], read_versions(client, ids))

    assert refuse_code(stale) == (409, {"code": "version_conflict", "current_version": 2, "lang": "ko"})  # 화면이 그 글을 열어 보게 언어까지
    assert refuse_code(without_the_new_language) == (409, {"code": "version_conflict", "current_version": 1, "lang": "en"})
    assert refuse_code(never_opened) == refuse_code(without_the_new_language)  # 화면은 열어 보지 않은 언어를 0으로 보낸다
    assert refuse_code(not_there) == (409, {"code": "version_conflict", "current_version": 0, "lang": "en"})  # 이 판에 없는 원문을 보았다는 화면은 다른 판을 본 것이다
    assert current.status_code == 200, current.text
    assert confirm(client, view["id"], {"ko": 2}).status_code == 200  # 남이 먼저 끝냈다 — 할 일이 없다
    assert call(client, "POST", f"/{view['id']}/confirm", json={"versions": {}}).status_code == 422


def test_what_is_not_a_draft_from_word_has_nothing_to_finish(client: TestClient) -> None:
    reading = read_import(client, build_korean_docx("아직 문서가 아니다."))
    view, ids = make_imported(client)
    versions = read_versions(client, ids)
    freeze_checked(client, view, ids)

    not_made = confirm(client, reading["id"], versions)
    frozen = confirm(client, view["id"], versions)
    strangers = confirm(client, reading["id"], versions, "prod.member")

    assert refuse_code(not_made) == (403, {"code": "not_allowed"})
    assert refuse_code(frozen) == (409, {"code": "revision_not_draft"})
    assert refuse_code(strangers) == (404, {"code": "import_not_found"})


def test_the_document_list_marks_drafts_nobody_has_compared_yet(client: TestClient) -> None:
    view, ids = make_imported(client)

    def read_flag() -> bool:
        return next(row["revision"]["is_imported_draft"] for row in list_docs(client) if row["id"] == ids.document_id)

    before = read_flag()
    assert confirm(client, view["id"], read_versions(client, ids)).status_code == 200

    assert (before, read_flag()) == (True, False)
    blank = client.post("/api/documents", headers=as_user("qa.member"), json={"kind": "SOP", "lang": "ko", "title": "빈 문서"}).json()
    assert next(row["revision"]["is_imported_draft"] for row in list_docs(client) if row["id"] == blank["document_id"]) is False


def test_publishing_removes_the_original_and_keeps_what_it_said(client: TestClient) -> None:
    """발행한 판의 현행본은 EQUIS에 있다 — 바이트는 지우고 이름 · 해시 · 보고는 남는다."""
    media = {"mark.png": make_picture()}
    view, ids = make_imported(client, build_two_language_docx(icon_line("mark.png", "두 명이 함께 작업한다."), icon_line("mark.png", "Work in pairs."), media))
    freeze_checked(client, view, ids)
    before = read_file_state(client, view["id"])

    published = post_publish(client, ids.revision_id, "qa.member", "2026-12-20", "2026-12-24")

    after = read_file_state(client, view["id"])
    assert published.status_code == 200, published.text
    assert before["size"] == view["size"] and (after["size"], after["images"]) == (None, 0)
    assert {**before, "size": None} == after  # 해시 · 이름 · 보고 · 상태는 그대로
    imported = published.json()["imported"]
    assert (imported["has_file"], imported["actions"], published.json()["reimport"]) == (False, [], "next")
    assert refuse_code(call(client, "GET", f"/{view['id']}/file")) == (404, {"code": "import_file_gone"})
    shown = call(client, "GET", f"/{view['id']}").json()
    assert (shown["has_file"], shown["file_name"], [item["code"] for item in shown["report"]]) == (False, view["file_name"], [item["code"] for item in view["report"]])


def test_a_publish_that_does_not_happen_keeps_the_original(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    view, ids = make_imported(client)
    freeze_checked(client, view, ids)

    refused = post_publish(client, ids.revision_id, "qa.member", "2026-12-24", "2026-12-20")

    async def fail(*args: object, **kwargs: object) -> None:
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(lifecycle, "record_event", fail)
    with pytest.raises(RuntimeError, match="synthetic failure"):
        post_publish(client, ids.revision_id, "qa.member", "2026-12-20", "2026-12-24")

    assert read_code(refused) == (422, "dates_order")
    assert read_file_state(client, view["id"])["size"] == view["size"]
    assert get_revision(client, ids)["state"] == "frozen"


def test_a_revision_opened_from_an_imported_one_needs_no_check(client: TestClient) -> None:
    """다음 판은 앞 판의 글을 베낀 것이라 대조할 Word가 없다."""
    view, ids = make_imported(client)
    freeze_checked(client, view, ids)
    assert post_publish(client, ids.revision_id, "qa.member", "2026-12-20", "2026-12-24").status_code == 200

    opened = post_next_revision(client, ids.document_id, "qa.member").json()

    nxt = DocIds(ids.document_id, opened["id"])
    assert opened["imported"] is None
    source = get_source(client, nxt, "qa.member", "ko")
    assert put_source(client, nxt, "qa.member", source["source"].replace('rev: "3.0"', 'rev: "4"'), base=1).status_code == 200
    assert put_source(client, nxt, "qa.member", get_source(client, nxt, "qa.member", "en")["source"].replace('rev: "3.0"', 'rev: "4"'), base=1, lang="en").status_code == 200
    frozen = post_freeze(client, nxt.revision_id, "qa.member")
    assert frozen.status_code == 200, frozen.text


def test_the_list_to_check_says_where_each_block_is_now(client: TestClient) -> None:
    """며칠에 걸쳐 대조하는 사이 고친 블록 · 지운 블록 — 줄은 지금 저장된 원문의 것이고 서버는 본 것인지는 모른다."""
    reading = read_import(client, build_korean_docx("두 명이 함께 작업한다.", picture_line("panel.emf"), "저울판을 닦는다.", media={"panel.emf": make_emf()}))
    call(client, "DELETE", f"/{reading['id']}/images/{reading['images'][0]['asset_id']}")  # 브라우저가 바꾸지 못했다 — 그 자리는 "그림을 넣으세요"
    ids = create_document(client, reading, doc_no="SOP-IMP-TRACK")
    made = call(client, "GET", f"/{reading['id']}").json()["report"]
    placed = [item for item in made if item["block_id"] is not None]
    assert placed and {item["block_state"] for item in placed} == {"same"} and all(item["block_state"] is None for item in made if item["block_id"] is None)

    source = get_source(client, ids, "qa.member")["source"]
    first = placed[0]
    lines = source.split("\n")
    edited = [*lines[: first["line"]], "새로 더한 문단이다.", "", lines[first["line"]].replace(" {#", " 고쳤다. {#"), *lines[first["line"] + 1 :]]
    assert put_source(client, ids, "qa.member", "\n".join(edited), base=1).status_code == 200
    after_edit = call(client, "GET", f"/{reading['id']}").json()["report"]
    gone = "\n".join(line for line in edited if f"{{#{first['block_id']}" not in line)
    assert put_source(client, ids, "qa.member", gone, base=2).status_code == 200
    after_delete = call(client, "GET", f"/{reading['id']}").json()["report"]

    def read(report: list[dict[str, Any]]) -> list[tuple[str, int | None]]:
        return [(item["block_state"], item["line"]) for item in report if item["block_id"] == first["block_id"]]

    assert read(after_edit) == [("edited", first["line"] + 2)] * len(read(after_edit)) and len(read(after_edit)) >= 1
    assert read(after_delete) == [("gone", None)] * len(read(after_delete))
    assert [item["code"] for item in after_delete] == [item["code"] for item in made]  # 보고는 만들 때의 것 그대로
