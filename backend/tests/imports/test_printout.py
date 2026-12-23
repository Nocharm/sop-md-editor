"""원본의 출력물 PDF(S14) — 올리기 · 갈음 · 받기 · 지우기와 누가 할 수 있는지, PDF가 아닌 파일의 거절, 원래 Word와 함께 사라지는지, 목록이 바이트를 읽지 않는지."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from typing import Any
from urllib.parse import quote

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select, update

from app.clock import now
from app.db import SessionLocal, engine
from app.imports import cleanup, printout, service
from app.imports.models import WordImport
from app.word.types import MAX_FILE_BYTES
from tests.documents import as_user, list_docs, list_events, run_async
from tests.documents.test_lifecycle import post_publish
from tests.imports import (
    apply,
    build_korean_docx,
    call,
    create_document,
    find_snapshot,
    get_revision,
    make_imported,
    read_import,
    read_reimport,
    refuse_code,
    restore,
)
from tests.imports.test_confirm import freeze_checked, hand_over
from tests.imports.test_reimport import build_next_docx

NAME = "SOP-QA-7101 저울 사용.pdf"


def make_pdf(mark: str = "one", tail: bytes = b"\n") -> bytes:
    """겉만 PDF인 바이트 — 서버는 처음과 끝만 본다."""
    return b"%PDF-1.7\n% " + mark.encode() + b"\n" + b"x" * 5000 + b"\n%%EOF" + tail


def put_print(client: TestClient, import_id: int, data: bytes | None = None, login_id: str = "qa.member", name: str = NAME) -> httpx2.Response:
    return call(client, "PUT", f"/{import_id}/print", login_id, headers={"X-File-Name": quote(name, safe="")}, content=make_pdf() if data is None else data)


def get_print(client: TestClient, import_id: int, login_id: str = "qa.member") -> httpx2.Response:
    return call(client, "GET", f"/{import_id}/print", login_id)


def read_print_row(client: TestClient, import_id: int) -> tuple[bytes | None, str | None, int | None]:
    async def read() -> tuple[bytes | None, str | None, int | None]:
        async with SessionLocal() as session:
            query = select(WordImport.print_data, WordImport.print_name, WordImport.print_size).where(WordImport.id == import_id)
            return (await session.execute(query)).tuples().one()

    return run_async(client, read)


def attach(client: TestClient, import_id: int, mark: str = "one") -> bytes:
    data = make_pdf(mark)
    response = put_print(client, import_id, data)
    assert response.status_code == 200, response.text
    return data


GONE = (None, None, None)
NO_PRINT = (404, {"code": "print_not_found"})


# --- 올리고 받기 ---


def test_the_pdf_comes_back_byte_for_byte_and_a_new_one_replaces_it(client: TestClient) -> None:
    view = read_import(client, build_korean_docx("종이와 견줄 문서다."))
    first, second = make_pdf("one"), make_pdf("two", tail=b"\n%signature\n" * 20)

    missing = get_print(client, view["id"])
    put = put_print(client, view["id"], first)
    shown = get_print(client, view["id"])
    again = put_print(client, view["id"], second, name="고친 판.pdf")

    assert (view["print"], refuse_code(missing)) == (None, NO_PRINT)
    assert (put.status_code, put.json()) == (200, {"name": NAME, "size": len(first)})
    assert (shown.status_code, shown.content, shown.headers["content-type"]) == (200, first, "application/pdf")
    assert shown.headers["content-disposition"] == f"inline; filename*=UTF-8''{quote(NAME, safe='')}"
    assert again.json() == {"name": "고친 판.pdf", "size": len(second)} and get_print(client, view["id"]).content == second
    assert call(client, "GET", f"/{view['id']}").json()["print"] == {"name": "고친 판.pdf", "size": len(second)}


def test_no_answer_about_the_pdf_is_kept_by_the_browser(client: TestClient) -> None:
    view = read_import(client, build_korean_docx("담아 두지 않는다."))
    responses = [put_print(client, view["id"]), get_print(client, view["id"]), call(client, "DELETE", f"/{view['id']}/print")]

    assert [response.status_code for response in responses] == [200, 200, 204]
    assert {response.headers["cache-control"] for response in responses} == {"no-store"}
    assert "sandbox" in responses[1].headers["content-security-policy"] and responses[1].headers["x-content-type-options"] == "nosniff"


def test_the_pdf_goes_on_with_the_document_that_is_made(client: TestClient) -> None:
    view = read_import(client, build_korean_docx("문서가 된다."))
    data = attach(client, view["id"])

    ids = create_document(client, view)

    imported = get_revision(client, ids)["imported"]
    assert imported["print"] == {"name": NAME, "size": len(data)} and imported["actions"] == ["confirm", "delete_file", "change_print"]
    assert get_print(client, view["id"], "prod.member").content == data  # 만든 뒤에는 그 판처럼 누구나


def test_reading_the_word_again_in_another_layout_keeps_the_pdf(client: TestClient) -> None:
    view = read_import(client, build_korean_docx("배치만 바꾼다."))
    data = attach(client, view["id"])

    changed = call(client, "PUT", f"/{view['id']}/layout", json={"layout": "en_only"}).json()

    assert changed["print"] == {"name": NAME, "size": len(data)} and get_print(client, view["id"]).content == data


def test_the_name_is_only_a_name(client: TestClient) -> None:
    view = read_import(client, build_korean_docx("이름을 본다."))
    names = {"C:\\문서\\원본.pdf": "원본.pdf", "../../etc/원본.pdf": "원본.pdf", "": "original.pdf", "a\x00b.pdf": "original.pdf", "가" * 300: "가" * 255}

    assert {name: put_print(client, view["id"], name=name).json()["name"] for name in names} == names


# --- 누가 ---


def test_before_the_document_exists_only_the_uploader_knows_of_the_pdf(client: TestClient, sysadmin: None) -> None:
    view = read_import(client, build_korean_docx("만들기 전이다."))
    attach(client, view["id"])

    for login_id in ("prod.member", "dev.admin"):
        answers = [put_print(client, view["id"], login_id=login_id), get_print(client, view["id"], login_id), call(client, "DELETE", f"/{view['id']}/print", login_id)]
        assert [refuse_code(answer) for answer in answers] == [(404, {"code": "import_not_found"})] * 3
    assert get_print(client, view["id"]).status_code == 200


def test_afterwards_those_who_may_delete_the_original_may_change_the_pdf(client: TestClient, sysadmin: None) -> None:
    """판정은 access 한 곳 — 화면이 받는 actions와 쓰기의 답이 같다."""
    view, ids = make_imported(client)
    hand_over(client, ids, "en", "prod.member")

    allowed = {login: "change_print" in get_revision(client, ids, login)["imported"]["actions"] for login in ("qa.member", "prod.member", "dev.admin", "qa.lead")}
    puts = {login: put_print(client, view["id"], make_pdf(login), login) for login in allowed}
    deletes = {login: call(client, "DELETE", f"/{view['id']}/print", login).status_code for login in allowed}

    assert allowed == {"qa.member": True, "prod.member": True, "dev.admin": True, "qa.lead": False}
    assert {login: response.status_code == 200 for login, response in puts.items()} == allowed and refuse_code(puts["qa.lead"]) == (403, {"code": "not_allowed"})
    assert deletes == {login: 204 if is_allowed else 403 for login, is_allowed in allowed.items()}


def test_a_pdf_that_arrives_while_the_document_is_being_made_is_kept(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """올리는 동안 만들기를 눌렀다 — 만들기 전의 줄로 알고 왔지만 그 사이 판이 생겼다."""
    view = read_import(client, build_korean_docx("엇갈린다."))
    load_import = printout.load_import
    calls: list[str] = []

    async def make_document_meanwhile(session: Any, import_id: int, login_id: str) -> WordImport:
        row = await load_import(session, import_id, login_id)
        calls.append(row.state)
        if len(calls) == 1:
            async with SessionLocal() as other:
                await service.create_document(other, import_id=import_id, actor=login_id, kind="SOP", dept_code=None, created_lang="ko", layout=view["layout"], head={})
        return row

    monkeypatch.setattr(printout, "load_import", make_document_meanwhile)

    response = put_print(client, view["id"])

    monkeypatch.undo()
    assert (response.status_code, calls) == (200, ["read", "created"]) and get_print(client, view["id"]).content == make_pdf()


# --- 받지 않는 것 ---


REFUSED = {
    "a Word file": b"PK\x03\x04" + b"x" * 5000 + b"%%EOF",
    "a file under company protection": b"\x9b DRMONE  This Document is encrypted" + make_pdf(),
    "an upload cut short": make_pdf()[:-100],
    "an end mark far from the end": make_pdf(tail=b"\n" * 4000),
    "nothing": b"",
}


@pytest.mark.parametrize("name", REFUSED)
def test_what_is_not_a_whole_pdf_is_refused_and_the_one_there_stays(client: TestClient, name: str) -> None:
    view = read_import(client, build_korean_docx("그대로 둔다."))
    kept = attach(client, view["id"])

    assert refuse_code(put_print(client, view["id"], REFUSED[name])) == (422, {"code": "print_not_pdf"})
    assert get_print(client, view["id"]).content == kept


def test_a_pdf_over_the_word_limit_is_refused(client: TestClient) -> None:
    view = read_import(client, build_korean_docx("큰 파일이다."))
    head, end = b"%PDF-1.7\n", b"\n%%EOF"
    whole = head + b"x" * (MAX_FILE_BYTES - len(head) - len(end)) + end

    over = put_print(client, view["id"], whole + b"\n")

    assert refuse_code(over) == (413, {"code": "print_too_large", "max": 25}) and read_print_row(client, view["id"]) == GONE
    assert len(whole) == MAX_FILE_BYTES and put_print(client, view["id"], whole).status_code == 200


def test_without_the_original_word_there_is_no_pdf_to_add(client: TestClient) -> None:
    view, ids = make_imported(client)
    assert call(client, "DELETE", f"/{view['id']}/file").status_code == 204

    assert get_revision(client, ids)["imported"]["actions"] == ["confirm"]
    assert refuse_code(put_print(client, view["id"])) == (404, {"code": "import_file_gone"})
    assert call(client, "DELETE", f"/{view['id']}/print").status_code == 204  # 지울 것이 없다


# --- 원래 Word와 함께 ---


def test_publishing_removes_the_pdf_with_the_word(client: TestClient) -> None:
    view, ids = make_imported(client)
    attach(client, view["id"])
    freeze_checked(client, view, ids)
    frozen = get_revision(client, ids)["imported"]

    assert post_publish(client, ids.revision_id, "qa.member", "2026-12-20", "2026-12-24").status_code == 200

    assert frozen["actions"] == ["delete_file", "change_print"] and frozen["print"] is not None  # 발행까지는 남는다
    assert (read_print_row(client, view["id"]), get_revision(client, ids)["imported"]["print"], refuse_code(get_print(client, view["id"]))) == (GONE, None, NO_PRINT)


def test_deleting_the_original_word_deletes_its_pdf_too(client: TestClient) -> None:
    """지금 것만 지우면 갈음된 Word의 종이가 남는다."""
    view, ids = make_imported(client)
    attach(client, view["id"], "old")
    reading = read_reimport(client, ids, build_next_docx())
    assert apply(client, reading).status_code == 200
    attach(client, reading["id"], "new")

    assert call(client, "DELETE", f"/{reading['id']}/file").status_code == 204

    assert [read_print_row(client, import_id) for import_id in (view["id"], reading["id"])] == [GONE, GONE]


def test_an_import_thrown_away_or_forgotten_takes_its_pdf_along(client: TestClient) -> None:
    thrown, forgotten = (read_import(client, build_korean_docx(text)) for text in ("버린다.", "잊는다."))
    for view in (thrown, forgotten):
        attach(client, view["id"])

    async def age() -> None:
        async with SessionLocal() as session:
            await session.execute(update(WordImport).where(WordImport.id == forgotten["id"]).values(created_at=now() - timedelta(days=8)))
            await session.commit()

    assert call(client, "DELETE", f"/{thrown['id']}").status_code == 204
    run_async(client, age)
    assert run_async(client, cleanup.purge_stale_imports) >= 1

    assert [refuse_code(get_print(client, view["id"])) for view in (thrown, forgotten)] == [(404, {"code": "import_not_found"})] * 2


def test_a_new_word_starts_without_the_paper_of_the_old_one(client: TestClient) -> None:
    """앞 종이를 물려받으면 다른 글과 대조하게 된다 — 저장 기록으로 앞 글로 되돌리면 그 글의 종이도 돌아온다."""
    view, ids = make_imported(client)
    old = attach(client, view["id"], "old")

    reading = read_reimport(client, ids, build_next_docx())
    assert apply(client, reading).status_code == 200
    replaced = get_revision(client, ids)["imported"]
    late = put_print(client, view["id"], make_pdf("late"))
    assert restore(client, ids, find_snapshot(client, ids, "import")).status_code == 200
    back = get_revision(client, ids)["imported"]

    assert (reading["print"], replaced["import_id"], replaced["print"]) == (None, reading["id"], None)
    assert refuse_code(late) == (409, {"code": "import_changed"})  # 앞 Word를 보던 화면이 올린 것 — 지금 글의 종이가 아니다
    assert (back["import_id"], back["print"]) == (view["id"], {"name": NAME, "size": len(old)}) and get_print(client, view["id"]).content == old


# --- 새지 않게 ---


@contextmanager
def watch_queries() -> Iterator[list[str]]:
    seen: list[str] = []

    def remember(_conn: Any, _cursor: Any, statement: str, *_rest: Any) -> None:
        seen.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", remember)
    try:
        yield seen
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", remember)


def test_no_list_or_revision_reads_the_bytes(client: TestClient) -> None:
    """줄마다 25 MiB 둘이 들었다 — 판을 읽을 때마다 싣지 않는다."""
    view, ids = make_imported(client)
    attach(client, view["id"])

    with watch_queries() as statements:
        list_docs(client)
        get_revision(client, ids)
        client.get(f"/api/documents/{ids.document_id}", headers=as_user("qa.member"))
        assert call(client, "GET", f"/{view['id']}").json()["print"]["name"] == NAME

    about = [statement for statement in statements if "word_imports" in statement]
    assert about and any("print_name" in statement for statement in about) and not any("print_data" in statement for statement in about)


def test_neither_the_logs_nor_the_history_tell_of_the_pdf(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    """이름도 대외비다 — 접속 로그는 주소를 통째로 적으니(uvicorn · nginx) 주소에도 싣지 않는다. 시험의 클라이언트가 같은 주소를 적는다."""
    view, ids = make_imported(client)

    with caplog.at_level(logging.INFO):
        attach(client, view["id"])
        put_print(client, view["id"], b"not a pdf")
        get_print(client, view["id"])

    assert f"/api/imports/{view['id']}/print" in caplog.text and not any(text in caplog.text for text in ("저울", quote("저울", safe="")))
    assert [item["kind"] for item in list_events(client, ids)] == ["import"]
