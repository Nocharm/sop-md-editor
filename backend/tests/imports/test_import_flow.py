"""올리기 → 미리보기 → 만들기 — 문서 · 판 · 원문 둘 · 그림 · 사건이 한 번에 생기고, 중간에 틀리면 아무것도 없고, 만들기 전에는 올린 사람만 본다."""

import hashlib
import logging
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError

from app.db import SessionLocal
from app.dialect import build_doc_tree, parse_document
from app.documents.models import Document
from app.imports import service
from app.imports.models import WordImport, WordImportImage
from app.imports.schemas import ImportOut
from app.imports.views import load_import_out, load_import_preview
from app.media.models import Asset, Icon
from app.pdf.service import find_media
from tests.documents import DocIds, as_user, get_source, list_events, list_snapshots, put_source, run_async
from tests.imports import (
    build_create_body,
    build_korean_docx,
    build_two_language_docx,
    call,
    choose_icons,
    create_document,
    get_preview,
    icon_line,
    make_picture,
    picture_line,
    post_document,
    read_import,
    refuse_code,
    upload,
)
from tests.pdf import count_page_images, count_pages, read_pdf_pages
from tests.word import docx_factory as f
from tests.word.shapes import build_shapes


def load_rows(client: TestClient, query):  # noqa: ANN001, ANN201
    async def run():  # noqa: ANN202
        async with SessionLocal() as session:
            return list((await session.execute(query)).scalars())

    return run_async(client, run)


def list_preview_checks(client: TestClient, ids: DocIds, lang: str) -> list[tuple[str, str]]:
    source = get_source(client, ids, "qa.member", lang)["source"]
    response = client.post(f"/api/revisions/{ids.revision_id}/preview", headers=as_user("qa.member"), json={"lang": lang, "source": source})
    assert response.status_code == 200, response.text
    return [(issue["code"], issue["severity"]) for issue in response.json()["checks"]]


def make_two_language_file() -> bytes:
    media = {"flow_mark.png": make_picture(), "balance.png": make_picture(120, 80)}
    ko = icon_line("flow_mark.png", "두 명이 함께 작업한다.") + picture_line("balance.png") + f.p("그림 1. 합성 저울")
    en = icon_line("flow_mark.png", "Work in pairs.") + picture_line("balance.png") + f.p("Figure 1. Synthetic balance")
    return build_two_language_docx(ko, en, media)


def test_a_two_language_word_file_becomes_one_document_with_two_paired_sources(client: TestClient) -> None:
    data = make_two_language_file()

    view = read_import(client, data)

    assert (view["state"], view["layout"], view["is_layout_pinned"], view["langs"]) == ("read", "sets_ko_en", False, ["en", "ko"])
    assert view["head"]["ko"]["doc_no"] == {"value": "SOP-QA-7101", "origin": "header"} and view["head"]["en"]["rev"]["value"] == "3.0"
    assert (view["file_name"], view["size"], view["has_file"], view["document_id"], view["same_file"]) == ("SOP-QA-7101 저울 사용.docx", len(data), True, None, [])
    assert [(icon["count"], icon["choice"]) for icon in view["icons"]] == [(2, None)] and view["images_pending"] == 0
    assert view["checks"]["ko"]["block"] == view["checks"]["en"]["block"] == 0

    ids = create_document(client, view, title="합성 저울 사용", dept="QA", doc_no="SOP-QA-7101-A")

    sources = {lang: get_source(client, ids, "qa.member", lang) for lang in ("ko", "en")}
    trees = {lang: build_doc_tree(parse_document(item["source"]), steps="clause") for lang, item in sources.items()}
    assert {item["author_login"] for item in sources.values()} == {"qa.member"} and all(item["version"] == 1 for item in sources.values())
    assert trees["ko"]["meta"] == {"doc_no": "SOP-QA-7101-A", "title": "합성 저울 사용", "type": "SOP", "lang": "ko", "rev": "3.0", "dept": "QA"}
    assert [block.id for block in parse_document(sources["ko"]["source"]).blocks] == [block.id for block in parse_document(sources["en"]["source"]).blocks]
    document = client.get(f"/api/documents/{ids.document_id}", headers=as_user("prod.member")).json()
    assert (document["doc_no"], document["title"], document["kind"], document["created_by"]) == ("SOP-QA-7101-A", "합성 저울 사용", "SOP", "qa.member")
    assert [snapshot["reason"] for snapshot in list_snapshots(client, ids)] == ["created"]
    [event] = list_events(client, ids)
    assert (event["kind"], event["payload"]) == ("import", {"import_id": view["id"], "layout": "sets_ko_en", "langs": ["en", "ko"]})


def test_the_created_document_has_no_blocking_pair_check_and_prints_both_sets(client: TestClient) -> None:
    ids = create_document(client, read_import(client, make_two_language_file()))

    checks = {lang: list_preview_checks(client, ids, lang) for lang in ("ko", "en")}
    pdf = client.get(f"/api/revisions/{ids.revision_id}/pdf", headers=as_user("prod.member"))

    assert {code for issues in checks.values() for code, severity in issues if severity == "block"} == set()
    assert pdf.status_code == 200, pdf.text
    pages = read_pdf_pages(pdf.content)
    assert count_pages(pdf.content) == 2 and "Work in pairs." in pages[0] and "두 명이 함께 작업한다." in pages[1]
    assert [count_page_images(pdf.content, page) for page in (0, 1)] == [2, 2]  # 언어마다 아이콘 하나와 그림 하나


def test_a_paragraph_without_a_translation_is_the_only_pair_block(client: TestClient) -> None:
    """번역이 정말 없는 문단만 짝 검사가 막고, 그 조항은 보고가 알린다."""
    extra = "".join(f.p(text) for text in ("수평계의 기포를 가운데에 맞춘다.", "저울판을 마른 천으로 닦는다."))
    view = read_import(client, build_two_language_docx(extra_ko=extra))

    ids = create_document(client, view)

    blocked = [code for lang in ("ko", "en") for code, severity in list_preview_checks(client, ids, lang) if severity == "block"]
    assert set(blocked) == {"pair_missing"} and len(blocked) == view["checks"]["en"]["block"] + view["checks"]["ko"]["block"]
    [item] = [item for item in view["report"] if item["code"] == "pair_check"]
    assert (item["level"], item["lang"] in ("ko", "en"), item["line"] is not None) == ("must", True, True)


def test_the_preview_is_what_gets_created_and_points_at_the_imports_own_pictures(client: TestClient) -> None:
    view = read_import(client, make_two_language_file())
    [icon] = view["icons"]

    preview = get_preview(client, view["id"], "ko")

    assert set(preview) == {"html", "checks", "blocks", "numbers", "targets", "guides", "tables", "texts"}
    asset_id = icon["url"].rsplit("/", 1)[1]
    assert f'<img class="md-icon" data-icon-key="w-{icon["sha256"][:12]}" data-asset-id="{asset_id}" data-icon-status="provisional"' in preview["html"]
    assert '<img class="md-img" data-asset-id="a-' in preview["html"] and "md-missing" not in preview["html"] and 'data-line="' in preview["html"]
    severities = Counter(issue["severity"] for issue in preview["checks"])
    assert view["checks"]["ko"] == {"block": severities["block"], "warn": severities["warn"]}
    ids = create_document(client, view)
    assert Counter(severity for _, severity in list_preview_checks(client, ids, "ko")) == severities


@pytest.mark.parametrize("name", sorted(build_shapes()))
def test_every_shape_of_real_documents_goes_from_the_file_to_the_pdf(client: TestClient, name: str) -> None:
    """실사례 꼴 일곱 — 만든 원문을 방언이 막지 않고, 없는 그림 · 아이콘이 없고, 초안 PDF가 나온다. 브라우저가 바꿀 그림은 포기한 것으로 둔다."""
    view = read_import(client, build_shapes()[name], name=name)
    for image in view["images"]:
        view = call(client, "DELETE", f"/{view['id']}/images/{image['asset_id']}").json()

    ids = create_document(client, view)

    own = {"section_missing", "front_matter_missing", "heading_skip_level", "pair_missing"}  # 그 문서가 규칙과 다른 것 — 적어 둔 번호(typed_numbers)는 읽는 쪽이 남기지 않는다
    blocked = {code for lang in view["langs"] for code, severity in list_preview_checks(client, ids, lang) if severity == "block"}
    pdf = client.get(f"/api/revisions/{ids.revision_id}/pdf", headers=as_user("prod.member"))
    assert blocked <= own and (pdf.status_code, pdf.content[:5]) == (200, b"%PDF-"), blocked


def test_the_first_save_after_an_import_changes_nothing(client: TestClient) -> None:
    ids = create_document(client, read_import(client, make_two_language_file()))
    source = get_source(client, ids, "qa.member", "en")["source"]

    response = put_source(client, ids, "qa.member", source, base=1, lang="en")

    assert response.status_code == 200, response.text
    assert response.json()["id_edits"] == []


def test_the_head_a_person_types_reaches_the_source_whole(client: TestClient) -> None:
    """따옴표 · 콜론 · 줄바꿈 · 제어 글자가 문서 머리를 깨지 않는다."""
    view = read_import(client, build_korean_docx("본문이다."))
    body = build_create_body(view, title='  "저울": #1\n사용 \x7f\\ ', doc_no="SOP-QA-001: A", rev="", dept="품질 'QA'")

    response = call(client, "POST", f"/{view['id']}/document", json=body)

    assert response.status_code == 201, response.text
    source = get_source(client, DocIds(**response.json()), "qa.member")["source"]
    assert dict(parse_document(source).front_matter) == {
        "doc_no": "SOP-QA-001: A", "title": '"저울": #1 사용 \\', "type": "SOP", "lang": "ko", "rev": "", "dept": "품질 'QA'",
    }  # fmt: skip


def test_the_language_shown_in_the_list_is_the_one_picked(client: TestClient) -> None:
    view = read_import(client, build_two_language_docx())
    body = build_create_body(view, created_lang="en", doc_no="SOP-QA-7101-B")
    body["head"]["en"]["title"], body["head"]["ko"]["title"] = "Balance use", "저울 사용"

    created = call(client, "POST", f"/{view['id']}/document", json=body).json()

    assert client.get(f"/api/documents/{created['document_id']}", headers=as_user("qa.member")).json()["title"] == "Balance use"


def test_the_same_picture_in_two_documents_gets_its_own_asset_in_each(client: TestClient) -> None:
    """초안의 그림 이름은 파일 내용에서 나와 두 문서에서 같다 — 자산 id는 표 전체에서 하나뿐이어야 한다."""
    picture = make_picture(60, 60)
    files = [build_korean_docx(text, picture_line("shared.png"), media={"shared.png": picture}) for text in ("첫 문서다.", "둘째 문서다.")]
    views = [read_import(client, data) for data in files]

    documents = [create_document(client, view) for view in views]

    ids = [find_media(build_doc_tree(parse_document(get_source(client, item, "qa.member")["source"]), steps="clause"))[1] for item in documents]
    assert len(ids[0]) == len(ids[1]) == 1 and ids[0] != ids[1]
    assets = load_rows(client, select(Asset).where(Asset.document_id.in_([item.document_id for item in documents])).order_by(Asset.document_id))
    assert [({asset.id}, asset.data == picture, asset.sha256, asset.width_mm, asset.media_type) for asset in assets] == [
        (found, True, hashlib.sha256(picture).hexdigest(), 50.0, "image/png") for found in ids
    ]
    assert all(client.get(f"/api/assets/{asset.id}", headers=as_user("prod.member")).content == picture for asset in assets)


def test_what_is_kept_after_the_document_is_made(client: TestClient) -> None:
    view = read_import(client, make_two_language_file())

    ids = create_document(client, view)

    after = call(client, "GET", f"/{view['id']}", "prod.member").json()  # 만든 뒤에는 누구나(D10)
    assert (after["state"], after["document_id"], after["revision_id"], after["has_file"]) == ("created", ids.document_id, ids.revision_id, True)
    assert (after["icons"], after["images"], after["images_pending"], after["checks"], after["langs"]) == ([], [], 0, {}, ["en", "ko"])
    assert after["report"] == view["report"] and after["counts"] == view["counts"]
    [row] = load_rows(client, select(WordImport).where(WordImport.id == view["id"]))
    assert (row.sources, row.images, row.icons, row.choices, row.must_count) == (None, [], [], {}, sum(item["level"] == "must" for item in view["report"]))
    assert load_rows(client, select(WordImportImage.asset_id).where(WordImportImage.import_id == view["id"])) == []
    revision = client.get(f"/api/revisions/{ids.revision_id}", headers=as_user("prod.member")).json()
    assert revision["imported"] == {
        "import_id": view["id"], "is_confirmed": False, "confirmed_by": None, "confirmed_at": None, "must_count": row.must_count, "has_file": True, "print": None, "actions": [],
    }  # fmt: skip


def test_used_imports_refuse_every_change_and_their_preview(client: TestClient) -> None:
    view = read_import(client, make_two_language_file())
    name = view["icons"][0]["url"].rsplit("/", 1)[1]
    create_document(client, view)

    responses = [
        post_document(client, view),
        call(client, "DELETE", f"/{view['id']}"),
        call(client, "PUT", f"/{view['id']}/layout", json={"layout": "ko_only"}),
        call(client, "PUT", f"/{view['id']}/icons", json={"choices": {}}),
        call(client, "PUT", f"/{view['id']}/images/{name}", content=make_picture()),
        call(client, "DELETE", f"/{view['id']}/images/{name}"),
        call(client, "GET", f"/{view['id']}/preview?lang=ko"),
    ]

    assert [refuse_code(response) for response in responses] == [(409, {"code": "import_used"})] * len(responses)
    assert refuse_code(call(client, "GET", f"/{view['id']}/images/{name}")) == (404, {"code": "asset_not_found"})  # 그림은 문서의 자산이 됐다


def test_another_person_cannot_tell_an_unfinished_import_exists(client: TestClient, sysadmin: None) -> None:
    view = read_import(client, make_two_language_file())
    path, name = f"/{view['id']}", view["icons"][0]["url"].rsplit("/", 1)[1]

    for login_id in ("prod.member", "dev.admin"):
        responses = [
            call(client, "GET", path, login_id),
            call(client, "DELETE", path, login_id),
            call(client, "GET", f"{path}/preview?lang=ko", login_id),
            call(client, "PUT", f"{path}/layout", login_id, json={"layout": "ko_only"}),
            call(client, "PUT", f"{path}/icons", login_id, json={"choices": {}}),
            call(client, "GET", f"{path}/images/{name}", login_id),
            call(client, "PUT", f"{path}/images/{name}", login_id, content=b"x"),
            call(client, "DELETE", f"{path}/images/{name}", login_id),
            call(client, "GET", f"{path}/file", login_id),
            call(client, "DELETE", f"{path}/file", login_id),
            post_document(client, view, login_id),
            call(client, "GET", "/999999", login_id),
        ]
        assert [refuse_code(response) for response in responses] == [(404, {"code": "import_not_found"})] * len(responses)
    assert call(client, "GET", path).status_code == 200


def test_a_failure_halfway_leaves_nothing_behind(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """그림을 넣다가 틀리면 문서 · 아이콘 · 사건도 없다 — 들여오기는 읽은 채라 다시 만들 수 있다."""
    view = read_import(client, make_two_language_file())

    async def count_rows() -> tuple[int, ...]:
        async with SessionLocal() as session:
            return tuple([await session.scalar(select(func.count()).select_from(table)) for table in (Document, Asset, Icon)])  # type: ignore[misc]

    before = run_async(client, count_rows)
    real = service.add_asset

    def fail(*args: object, **kwargs: object) -> None:
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(service, "add_asset", fail)
    with pytest.raises(RuntimeError, match="synthetic failure"):
        post_document(client, view)

    assert run_async(client, count_rows) == before
    assert call(client, "GET", f"/{view['id']}").json() == view
    monkeypatch.setattr(service, "add_asset", real)
    create_document(client, view)
    assert run_async(client, count_rows) == (before[0] + 1, before[1] + 1, before[2] + 1)


def test_a_database_error_passes_as_it_is_and_leaves_nothing(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """교착처럼 사람이 고칠 수 없는 오류를 업무 거절로 꾸미지 않는다 — 다시 누르면 되고, 그때까지 아무것도 남지 않는다."""
    view = read_import(client, make_two_language_file())
    choose_icons(client, view["id"], {view["icons"][0]["sha256"]: {"action": "new", "key": "imp-deadlock"}})
    real = service.set_icon_alias

    async def fail(*args: object, **kwargs: object) -> None:
        raise OperationalError("INSERT", {}, Exception("synthetic deadlock"))

    monkeypatch.setattr(service, "set_icon_alias", fail)
    with pytest.raises(OperationalError):
        post_document(client, view)

    assert load_rows(client, select(Icon.key).where(Icon.key == "imp-deadlock")) == []
    assert (call(client, "GET", f"/{view['id']}").json()["state"], load_rows(client, select(WordImport.revision_id).where(WordImport.id == view["id"]))) == ("read", [None])
    monkeypatch.setattr(service, "set_icon_alias", real)
    create_document(client, view)


def test_rows_other_documents_also_write_are_written_last_and_in_one_order(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """같은 아이콘들이 든 문서 둘을 동시에 만들어도 서로의 잠금을 엇갈려 기다리지 않는다 — 그림(내 것)을 먼저, 아이콘 · 별칭은 파일 해시 차례로."""
    media = {f"mark{number}.png": make_picture() for number in range(5)} | {"photo.png": make_picture(120, 80)}
    view = read_import(client, build_korean_docx(*(icon_line(f"mark{number}.png", "작업한다.") for number in range(5)), picture_line("photo.png"), media=media))
    choose_icons(client, view["id"], {item["sha256"]: {"action": "new", "key": f"imp-order-{index}"} for index, item in enumerate(view["icons"])})
    written: list[str] = []

    def watch(name: str) -> None:
        real = getattr(service, name)

        def record(*args: Any, **kwargs: Any) -> Any:
            written.append("picture" if name == "add_asset" else hashlib.sha256(kwargs["data"]).hexdigest() if name == "add_icon" else kwargs["sha256"])
            return real(*args, **kwargs)

        monkeypatch.setattr(service, name, record)

    for name in ("add_asset", "add_icon", "set_icon_alias"):
        watch(name)
    create_document(client, view)

    files = sorted(item["sha256"] for item in view["icons"])
    assert len(files) == 5 and written == ["picture", *(sha256 for file in files for sha256 in (file, file))]


def test_looking_while_the_document_is_being_made_answers_with_the_document(client: TestClient) -> None:
    """화면이 행을 읽은 바로 뒤에 다른 탭이 만들거나 버렸다 — 지운 그림을 찾다 오류가 나지 않고 지금 상태를 준다."""
    made, thrown = (read_import(client, make_two_language_file()) for _ in range(2))

    async def look() -> tuple[ImportOut, list[tuple[int, str]]]:
        refused = []
        async with SessionLocal() as viewer, SessionLocal() as reader, SessionLocal() as other:
            seen, gone = [await service.load_import(viewer, view["id"], "qa.member") for view in (made, thrown)]
            previewed = await service.load_import(reader, made["id"], "qa.member")
            await service.create_document(
                other, import_id=made["id"], actor="qa.member", kind="SOP", dept_code=None, created_lang="ko", layout=made["layout"], head={"ko": {"doc_no": "SOP-QA-7101-C"}}
            )
            await service.delete_import(other, import_id=thrown["id"], actor="qa.member")
            shown = await load_import_out(viewer, seen)
            for answer in (load_import_out(viewer, gone), load_import_preview(reader, previewed, "ko")):
                with pytest.raises(HTTPException) as refusal:
                    await answer
                refused.append((refusal.value.status_code, refusal.value.detail["code"]))  # type: ignore[index]
        return shown, refused

    shown, refused = run_async(client, look)

    assert (shown.state, shown.images, shown.has_file) == ("created", [], True) and shown.document_id is not None
    assert refused == [(404, "import_not_found"), (409, "import_used")]


def test_pressing_create_twice_makes_one_document(client: TestClient) -> None:
    view = read_import(client, build_korean_docx("두 번 누른다."))

    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(lambda _: post_document(client, view), range(2)))

    assert sorted(response.status_code for response in responses) == [201, 409]
    assert [refuse_code(response) for response in responses if response.status_code == 409] == [(409, {"code": "import_used"})]


def test_create_refuses_what_a_new_document_refuses_and_a_language_that_is_not_there(client: TestClient) -> None:
    view = read_import(client, build_korean_docx("거절을 본다."))

    kind = post_document(client, view, kind="NOPE")
    department = post_document(client, view, dept_code="NOPE")
    language = post_document(client, view, created_lang="en")
    blank = post_document(client, view, title=" \n ")

    assert refuse_code(kind) == (422, {"code": "kind_unknown", "kind": "NOPE"})
    assert refuse_code(department) == (422, {"code": "unknown_department", "dept_code": "NOPE"})
    assert refuse_code(language) == (404, {"code": "source_not_found"})
    assert blank.status_code == 422
    assert refuse_code(call(client, "GET", f"/{view['id']}/preview?lang=en")) == (404, {"code": "source_not_found"})
    create_document(client, view, dept_code="TEAM-QA1")  # 거절된 뒤에도 만들 수 있다


def test_the_same_file_is_pointed_out_but_not_stopped(client: TestClient) -> None:
    data = build_korean_docx("같은 파일이다.")
    first = create_document(client, read_import(client, data), title="먼저 만든 문서", doc_no="SOP-QA-7777")

    again = read_import(client, data, "prod.member", name="copy.docx")

    [same] = again["same_file"]
    assert (same["document_id"], same["doc_no"], same["title"]) == (first.document_id, "SOP-QA-7777", "먼저 만든 문서")
    second = post_document(client, again, "prod.member").json()
    assert [item["document_id"] for item in call(client, "GET", f"/{again['id']}").json()["same_file"]] == [first.document_id]
    assert second["document_id"] != first.document_id


def test_the_original_file_can_be_downloaded_and_removed_by_the_authors_only(client: TestClient, sysadmin: None) -> None:
    data = build_korean_docx("원래 Word를 받는다.")
    view = read_import(client, data, name="SOP 저울 사용.docx")
    path = f"/{view['id']}/file"
    assert refuse_code(call(client, "DELETE", path)) == (403, {"code": "not_allowed"})  # 만들기 전에는 통째로 버린다
    ids = create_document(client, view)

    download = call(client, "GET", path, "prod.member")
    denied = call(client, "DELETE", path, "prod.member")
    removed = call(client, "DELETE", path)

    assert (download.status_code, download.content) == (200, data)
    assert download.headers["content-disposition"] == "attachment; filename*=UTF-8''SOP%20%EC%A0%80%EC%9A%B8%20%EC%82%AC%EC%9A%A9.docx"
    assert "sandbox" in download.headers["content-security-policy"] and download.headers["x-content-type-options"] == "nosniff"
    assert refuse_code(denied) == (403, {"code": "not_allowed"}) and removed.status_code == 204
    assert refuse_code(call(client, "GET", path)) == (404, {"code": "import_file_gone"})
    assert call(client, "DELETE", path, "dev.admin").status_code == 204  # 이미 지웠으면 할 일이 없다
    after = call(client, "GET", f"/{view['id']}").json()
    assert (after["has_file"], after["file_name"], after["size"], after["report"]) == (False, "SOP 저울 사용.docx", len(data), view["report"])
    actions = {login: client.get(f"/api/revisions/{ids.revision_id}", headers=as_user(login)).json()["imported"]["actions"] for login in ("qa.member", "dev.admin")}
    assert actions == {"qa.member": ["confirm"], "dev.admin": ["confirm"]}  # 보고가 남아 대조는 끝낼 수 있다


def test_who_may_remove_the_original_is_listed_with_the_revision(client: TestClient, sysadmin: None) -> None:
    ids = create_document(client, read_import(client, build_korean_docx("누가 지울 수 있나.")))

    actions = {
        login: client.get(f"/api/documents/{ids.document_id}", headers=as_user(login)).json()["revisions"][0]["imported"]["actions"]
        for login in ("qa.member", "dev.admin", "prod.member")
    }

    everything = ["confirm", "delete_file", "change_print"]
    assert actions == {"qa.member": everything, "dev.admin": everything, "prod.member": []}
    plain = client.post("/api/documents", headers=as_user("qa.member"), json={"kind": "SOP", "lang": "ko", "title": "빈 문서"}).json()
    assert client.get(f"/api/revisions/{plain['revision_id']}", headers=as_user("qa.member")).json()["imported"] is None


def test_an_import_can_be_discarded_before_it_is_used(client: TestClient) -> None:
    view = read_import(client, make_two_language_file())

    response = call(client, "DELETE", f"/{view['id']}")

    assert response.status_code == 204
    assert refuse_code(call(client, "GET", f"/{view['id']}")) == (404, {"code": "import_not_found"})
    assert load_rows(client, select(WordImportImage.asset_id).where(WordImportImage.import_id == view["id"])) == []


def test_nothing_of_the_file_reaches_the_log_the_event_or_the_browser_cache(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG, logger="app"):
        data = build_korean_docx("비밀 문장이다.", icon_line("secret.png", "비밀 아이콘"), media={"secret.png": make_picture()})
        view = read_import(client, data, name="비밀-고객사.docx")
        preview = call(client, "GET", f"/{view['id']}/preview?lang=ko")
        picture = call(client, "GET", view["icons"][0]["url"].removeprefix("/api/imports"))
        ids = create_document(client, view)
        refused = upload(client, b"PK\x03\x04" + "비밀 문장이다.".encode(), name="비밀-고객사.docx")

    assert "비밀" not in caplog.text and "비밀" not in str(list_events(client, ids)) and "비밀" not in refused.text
    for response in (preview, picture, call(client, "GET", f"/{view['id']}"), call(client, "GET", f"/{view['id']}/file")):
        assert response.headers["cache-control"] == "no-store"
