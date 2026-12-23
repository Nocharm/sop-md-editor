"""원래 Word를 원문 옆에서 보기(D67) — 보기용 사본의 권한 · 거절 · 줄 서기, 표지 표가 만들어진 원문의 표지와 맞고 그 책갈피의 문단이 그 블록의 글인지."""

import logging
import zipfile
from collections.abc import AsyncIterator, Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from io import BytesIO

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.db import SessionLocal
from app.imports import original, reading, service
from app.imports.models import WordImport
from app.word import ooxml as x
from app.word import worker
from app.word.package import parse_xml
from app.word.types import WordLimits
from app.word.worker import WorkerOutcome, run_view_worker_sync, run_word_worker_sync
from tests.documents import DocIds, get_source, put_source, run_async
from tests.imports import (
    build_korean_docx,
    build_two_language_docx,
    call,
    choose_icons,
    create_document,
    icon_line,
    make_picture,
    picture_line,
    read_import,
    refuse_code,
    upload,
)
from tests.imports.test_queue import SlowChild
from tests.media import post_icon
from tests.word import docx_factory as f
from tests.word.converting import iter_blocks, list_words
from tests.word.shapes import PAREN, build_shapes, icon, para, row, table
from tests.word.view_samples import power


def get_view(client: TestClient, import_id: int, login_id: str = "qa.member", *, query: str = "") -> httpx2.Response:
    return call(client, "GET", f"/{import_id}/view{query}", login_id)


def get_marks(client: TestClient, import_id: int, lang: str = "ko", login_id: str = "qa.member") -> dict[str, int]:
    response = call(client, "GET", f"/{import_id}/marks?lang={lang}", login_id)
    assert response.status_code == 200, response.text
    return response.json()["marks"]


def read_places(view: bytes) -> dict[int, tuple[str, bool]]:
    """책갈피 번호 → (그 문단의 글, 그 문단이나 그것이 든 상자에 그림이 있는가) — 화면이 받는 사본 그대로."""
    with zipfile.ZipFile(BytesIO(view)) as archive:
        root = parse_xml(archive.read("word/document.xml"), WordLimits())
    pictured = {id(paragraph) for holder in root.iter() if holder.tag in (x.W_P, x.W_TBL) and next(holder.iter(x.W_DRAWING), None) is not None for paragraph in holder.iter(x.W_P)}
    return {
        int(mark.get(x.W_NAME, "")[1:]): ("".join(" " if item.tag == x.W_TAB else item.text or "" for item in paragraph.iter() if item.tag in (x.W_T, x.W_TAB)), id(paragraph) in pictured)
        for paragraph in root.iter(x.W_P) for mark in paragraph.findall(x.W_BOOKMARK_START)
    }  # fmt: skip


def find_strays(client: TestClient, ids: DocIds, view: dict) -> list[str]:  # type: ignore[type-arg]
    """만들어진 원문과 어긋난 표지 — 원문에 없거나, 표에 없거나, 그 책갈피의 문단이 그 블록의 글이 아닌 것."""
    places = read_places(get_view(client, view["id"]).content)
    strays: list[str] = []
    for lang in view["langs"]:
        marks = get_marks(client, view["id"], lang)
        blocks = list(iter_blocks(get_source(client, ids, "qa.member", lang)["source"]))
        if [block_id for block_id, *_ in blocks] != list(marks):
            strays.append(f"{lang}: the marks are not those of the source")
            continue
        for block_id, kind, lines, _ in blocks:
            text, has_picture = places[marks[block_id]]
            own, shown = list_words(text), list_words(" ".join(lines))
            if not (has_picture if kind == "figure" else not own or 2 * len(own & shown) >= min(len(own), len(shown))):
                strays.append(f"{lang} {block_id}: {lines} is not in {text!r}")
    return strays


# --- 표지 표 ---


def test_the_marks_of_both_languages_are_those_of_the_created_sources(client: TestClient) -> None:
    media = {"balance.png": make_picture(120, 80), "mark.png": make_picture()}
    extra = f.numbered("전원을 끈다.", PAREN) + table(2, row("항목", "기준"), row("수평", "가운데")) + picture_line("balance.png") + f.p("그림 1. 합성 저울") + icon_line("mark.png", "장갑을 낀다.")
    view = read_import(client, build_two_language_docx(extra_ko=extra, media=media))

    ids = create_document(client, view, title="합성 저울 사용")

    assert find_strays(client, ids, view) == []
    ko, en = (get_marks(client, view["id"], lang) for lang in ("ko", "en"))
    assert len(ko) == 12 and len(en) == 8 and max(ko.values()) < min(en.values())  # 국문 한 벌 뒤에 영문 한 벌


@pytest.mark.parametrize("name", sorted(build_shapes()))
def test_every_shape_of_real_documents_can_be_followed_after_it_is_made(client: TestClient, name: str) -> None:
    view = read_import(client, build_shapes()[name], name=name)
    for image in view["images"]:
        view = call(client, "DELETE", f"/{view['id']}/images/{image['asset_id']}").json()

    ids = create_document(client, view)

    strays = [stray for stray in find_strays(client, ids, view) if "그림을 넣으세요" not in stray and "Insert the picture" not in stray]  # 포기한 그림의 자리에는 견줄 글이 없다
    assert strays == []


def test_what_a_person_chose_leaves_no_block_without_its_place(client: TestClient) -> None:
    """아이콘을 상자로 · 그림으로 · 빼기로 바꿔도 남은 블록의 표지는 그대로다 — 사라진 블록만 표에 남는다."""
    assert post_icon(client, "why", data=make_picture()).status_code in (201, 409)  # 사전에 이미 있어도 된다
    media = {name: make_picture() for name in ("why.png", "gone.png", "drawn.png")}
    body = f.numbered("밸브를 닫는다.", PAREN) + icon_line("why.png", "압력이 남아 있을 수 있다.") + f.numbered("기록한다.", PAREN) + para(icon("gone.png")) + icon_line("drawn.png", "장갑을 낀다.")
    view = read_import(client, build_korean_docx(body, media=media))
    before = get_marks(client, view["id"])
    choices = [{"action": "link", "key": "why"}, {"action": "drop"}, {"action": "image"}]
    choose_icons(client, view["id"], {icon["sha256"]: choice for icon, choice in zip(view["icons"], choices, strict=True)})

    ids = create_document(client, view)

    source = get_source(client, ids, "qa.member")["source"]
    blocks = [block_id for block_id, *_ in iter_blocks(source)]
    assert ":::why" in source and get_marks(client, view["id"]) == before
    assert set(blocks) < set(before) and len(before) == len(blocks) + 1


def test_the_marks_follow_the_layout_a_person_picks(client: TestClient) -> None:
    view = read_import(client, build_two_language_docx())
    both = get_marks(client, view["id"], "ko") | {f"en {block_id}": number for block_id, number in get_marks(client, view["id"], "en").items()}

    pinned = call(client, "PUT", f"/{view['id']}/layout", json={"layout": "ko_only"}).json()

    marks = get_marks(client, view["id"])
    assert sorted(marks.values()) == sorted(both.values()) and get_marks(client, view["id"], "en") == {}  # 영문도 국문 원문에 들었다
    assert find_strays(client, create_document(client, pinned), pinned) == []


def test_the_marks_stay_when_the_text_is_changed_or_the_file_is_gone(client: TestClient) -> None:
    view = read_import(client, build_korean_docx("첫 문장이다.", "둘째 문장이다."))
    ids = create_document(client, view)
    before = get_marks(client, view["id"])
    source = get_source(client, ids, "qa.member")["source"]

    assert put_source(client, ids, "qa.member", source.replace("첫 문장이다.", "고친 문장이다.") + "\n새로 쓴 문단이다.\n", base=1).status_code == 200
    assert call(client, "DELETE", f"/{view['id']}/file").status_code == 204

    blocks = {lines[0]: block_id for block_id, _, lines, _ in iter_blocks(get_source(client, ids, "qa.member")["source"])}
    assert get_marks(client, view["id"]) == before
    assert blocks["고친 문장이다."] in before and blocks["새로 쓴 문단이다."] not in before


def test_an_import_read_before_the_marks_were_kept_has_none(client: TestClient) -> None:
    view = read_import(client, build_korean_docx("전에 읽은 문서다."))

    async def forget() -> None:
        async with SessionLocal() as session:
            await session.execute(update(WordImport).where(WordImport.id == view["id"]).values(marks=None))
            await session.commit()

    run_async(client, forget)

    assert get_marks(client, view["id"]) == {}


# --- 보기용 사본 ---


def test_the_copy_is_given_as_a_download_nothing_keeps(client: TestClient) -> None:
    data = build_korean_docx(f.numbered("밸브를 닫는다.", PAREN), "압력을 기록한다.", para("비율 ", power("10", "-3")))
    view = read_import(client, data)

    response, plain = (get_view(client, view["id"], query=query) for query in ("", "?plain=true"))

    assert (response.status_code, plain.status_code) == (200, 200) and response.content != data
    texts = [[text for text, _ in read_places(item.content).values()] for item in (response, plain)]
    assert texts[0] == ["1. 목적", "1) 밸브를 닫는다.", "압력을 기록한다.", "비율 "]  # 자동 번호까지 글이다. 수식은 수식으로
    assert texts[1] == [*texts[0][:-1], "비율 10^(-3)"]  # 덜 꾸민 사본은 수식도 글로
    for headers in (response.headers, call(client, "GET", f"/{view['id']}/marks?lang=ko").headers):
        assert headers["cache-control"] == "no-store"
    assert "sandbox" in response.headers["content-security-policy"] and response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["content-disposition"] == "attachment"


def test_only_the_uploader_sees_an_import_before_the_document_is_made(client: TestClient, sysadmin: None) -> None:
    view = read_import(client, build_korean_docx("만들기 전이다."))
    places = [f"/{view['id']}/view", f"/{view['id']}/marks?lang=ko"]

    before = [refuse_code(call(client, "GET", place, login_id)) for login_id in ("prod.member", "dev.admin") for place in places]
    create_document(client, view)

    assert before == [(404, {"code": "import_not_found"})] * 4
    assert [call(client, "GET", place, "prod.member").status_code for place in places] == [200, 200]  # 만든 뒤에는 그 판처럼 누구나
    assert [refuse_code(call(client, "GET", f"/999999{place}")) for place in ("/view", "/marks?lang=ko")] == [(404, {"code": "import_not_found"})] * 2


def test_a_file_that_is_gone_has_no_copy(client: TestClient) -> None:
    view = read_import(client, build_korean_docx("지울 문서다."))
    create_document(client, view)
    assert call(client, "DELETE", f"/{view['id']}/file").status_code == 204

    assert refuse_code(get_view(client, view["id"])) == (404, {"code": "import_file_gone"})


def test_an_import_thrown_away_while_waiting_is_not_found(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    view = read_import(client, build_korean_docx("기다리는 사이 버린다."))

    @asynccontextmanager
    async def wait_too_long() -> AsyncIterator[None]:
        async with SessionLocal() as session:
            await service.delete_import(session, import_id=view["id"], actor="qa.member")
        yield

    monkeypatch.setattr(original, "take_turn", wait_too_long)

    assert refuse_code(get_view(client, view["id"])) == (404, {"code": "import_not_found"})


OUTCOMES = {
    "timeout": (WorkerOutcome("failed", worker.TIMEOUT), "import_timeout", {}),
    "killed": (WorkerOutcome("failed", worker.CRASHED), "import_unreadable", {}),
    "out of memory": (WorkerOutcome("failed", worker.OUT_OF_MEMORY, error_class="MemoryError"), "import_too_large", {"reason": "content", "max": 0}),
    "copy too large": (WorkerOutcome("failed", worker.RESULT_TOO_LARGE, "view", 8), "import_too_large", {"reason": "content", "max": 8}),
    "too many elements": (WorkerOutcome("rejected", "too_large", "nodes", 200_000), "import_too_large", {"reason": "content", "max": 200_000}),
    "a bug in the child": (WorkerOutcome("failed", worker.PARSE_ERROR, error_class="KeyError"), "import_unreadable", {}),
}


@pytest.mark.parametrize("name", OUTCOMES)
def test_a_copy_that_fails_is_refused_like_a_reading_that_fails(client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, name: str) -> None:
    outcome, code, context = OUTCOMES[name]
    view = read_import(client, build_korean_docx("비밀 글"), name="비밀.docx")
    monkeypatch.setattr(reading, "run_view_worker_sync", lambda *_args, **_kwargs: outcome)

    with caplog.at_level(logging.INFO, logger="app.imports.reading"):
        response = get_view(client, view["id"])

    assert refuse_code(response) == (422, {"code": code, **context})
    [record] = [record for record in caplog.records if record.name == "app.imports.reading"]
    assert record.levelno == (logging.INFO if outcome.outcome == "rejected" else logging.WARNING) and "비밀" not in caplog.text


@pytest.mark.parametrize("is_reading_first", [True, False], ids=["reading first", "copy first"])
def test_a_copy_stands_in_the_same_line_as_a_reading(client: TestClient, monkeypatch: pytest.MonkeyPatch, is_reading_first: bool) -> None:
    """자식 둘이 함께 뜨면 메모리 한도가 둘로 나뉘지 않는다 — 뒤에 온 것이 기다리고, 오래 기다리면 import_busy."""
    view = read_import(client, build_korean_docx("먼저 읽어 둔 문서다."))
    child = SlowChild(run_word_worker_sync if is_reading_first else run_view_worker_sync)  # type: ignore[arg-type]
    monkeypatch.setattr(reading, "run_word_worker_sync" if is_reading_first else "run_view_worker_sync", child)
    monkeypatch.setattr(reading, "QUEUE_SECONDS", 0.2)
    calls: list[Callable[[], httpx2.Response]] = [lambda: upload(client, build_korean_docx("읽을 문서다.")), lambda: get_view(client, view["id"])]
    first, second = calls if is_reading_first else calls[::-1]

    with ThreadPoolExecutor(1) as pool:
        running = pool.submit(first)
        assert child.started.wait(5)
        waited = second()
        child.release.set()

    assert refuse_code(waited) == (503, {"code": "import_busy"})
    assert running.result(10).is_success and second().is_success


