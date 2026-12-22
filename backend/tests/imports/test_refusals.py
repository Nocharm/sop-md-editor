"""받지 않는 파일 — 까닭마다 다른 거절, 압축 폭탄 · 깨진 파일 · 큰 파일, 자식의 실패. 어느 것도 행을 남기지 않는다."""

import logging
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db import SessionLocal
from app.imports import reading
from app.imports.models import WordImport
from app.word import worker
from app.word.draft import DraftIcon, DraftImage, DraftSource, ImportDraft
from app.word.types import MAX_FILE_BYTES
from app.word.worker import WorkerOutcome
from tests.documents import run_async
from tests.imports import build_docx, build_korean_docx, call, make_picture, picture_line, read_import, refuse_code, upload
from tests.word import docx_factory as f
from tests.word.helpers import make_zip, patch_zip_headers, rewrite_zip

OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 500
DRAFT = ImportDraft(layout="ko_only", layout_origin="read", sources=(DraftSource("ko", "글\n", ()),), meta=(), report=(), images=(), icons=(), counts=(("chars.word", 1),))


def count_imports(client: TestClient) -> int:
    async def run() -> int:
        async with SessionLocal() as session:
            return await session.scalar(select(func.count()).select_from(WordImport)) or 0

    return run_async(client, run)


def write_ole(name: str) -> bytes:
    """옛 Office 파일의 상자 — 폴더에 적힌 이름만 진짜다."""
    return OLE + name.encode("utf-16-le") + b"\x00" * 500


FILES = {
    "old doc": (write_ole("WordDocument"), "import_not_docx", {"reason": "doc"}),
    "docx with a password": (write_ole("EncryptedPackage"), "import_protected", {}),
    "old xls": (write_ole("Workbook"), "import_not_docx", {"reason": "other"}),
    "pdf": (b"%PDF-1.7\n" + b"x" * 100, "import_not_docx", {"reason": "pdf"}),
    "text": (b"just text", "import_not_docx", {"reason": "other"}),
    "nothing": (b"", "import_not_docx", {"reason": "other"}),
    "company protection": (b"\x9b DRMONE  This Document is encrypted" + b"\x00" * 100, "import_protected", {}),
    "xlsx": (make_zip({"[Content_Types].xml": b"<Types/>", "xl/workbook.xml": b"<workbook/>"}), "import_not_docx", {"reason": "other"}),
    "locked zip entries": (patch_zip_headers(build_korean_docx("글"), flag_bits=1), "import_protected", {}),
    "cut short": (build_korean_docx("글")[:-200], "import_unreadable", {}),
    "broken xml": (rewrite_zip(build_korean_docx("글"), {"word/document.xml": b"<w:document"}), "import_unreadable", {}),
    "entity bomb": (rewrite_zip(build_korean_docx("글"), {"word/document.xml": b"<!DOCTYPE a [<!ENTITY b 'c'>]><a>&b;</a>"}), "import_unreadable", {}),
    "zip bomb": (rewrite_zip(build_korean_docx("글"), {"word/media/bomb.png": b"\x00" * (8 * 1024 * 1024)}), "import_unreadable", {}),
    "a size that lies": (patch_zip_headers(build_korean_docx("글"), file_size=10), "import_unreadable", {}),
    "more than fits": (patch_zip_headers(build_korean_docx("글"), file_size=100 * 1024 * 1024), "import_too_large", {"reason": "content", "max": 200 * 1024 * 1024}),
    "no text": (build_docx("<w:p/>"), "import_empty", {}),
    "pictures only": (build_docx(picture_line("photo1.png")), "import_empty", {}),
}


@pytest.mark.parametrize("name", FILES)
def test_each_kind_of_file_is_refused_with_its_own_reason(client: TestClient, name: str) -> None:
    data, code, context = FILES[name]
    before = count_imports(client)

    response = upload(client, data)

    assert refuse_code(response) == (422, {"code": code, **context})
    assert count_imports(client) == before


def test_a_file_over_the_limit_is_refused_before_it_is_read(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("the child must not start")

    monkeypatch.setattr(reading, "run_word_worker_sync", fail)

    response = upload(client, b"PK\x03\x04" + b"x" * MAX_FILE_BYTES)

    assert refuse_code(response) == (422, {"code": "import_too_large", "reason": "file", "max": 25})


OUTCOMES = {
    "timeout": (WorkerOutcome("failed", worker.TIMEOUT), "import_timeout", {}),
    "killed": (WorkerOutcome("failed", worker.CRASHED), "import_unreadable", {}),
    "out of memory": (WorkerOutcome("failed", worker.OUT_OF_MEMORY, error_class="MemoryError"), "import_too_large", {"reason": "content", "max": 0}),
    "answer too large": (WorkerOutcome("failed", worker.RESULT_TOO_LARGE, "meta", 8), "import_too_large", {"reason": "content", "max": 8}),
    "a bug in the child": (WorkerOutcome("failed", worker.PARSE_ERROR, error_class="KeyError"), "import_unreadable", {}),
    "too many characters": (WorkerOutcome("rejected", "too_large", "source", 500_000), "import_too_large", {"reason": "source", "max": 500_000}),
    "too deep": (WorkerOutcome("rejected", "too_deep", "depth", 200), "import_unreadable", {}),
    # 자식은 올린 파일을 읽은 프로세스다 — 꼴은 맞아도 이 앱이 모르는 값이면 받지 않는다
    "unknown layout": (WorkerOutcome("ok", value=replace(DRAFT, layout="upside_down")), "import_unreadable", {}),
    "unknown language": (WorkerOutcome("ok", value=replace(DRAFT, sources=(DraftSource("fr", "x", ()),))), "import_unreadable", {}),
    "no source": (WorkerOutcome("ok", value=replace(DRAFT, sources=())), "import_unreadable", {}),
    "one language twice": (WorkerOutcome("ok", value=replace(DRAFT, sources=DRAFT.sources * 2)), "import_unreadable", {}),
    "an icon without a picture": (WorkerOutcome("ok", value=replace(DRAFT, icons=(DraftIcon("0" * 64, "w-0", 1),))), "import_unreadable", {}),
    "two pictures with one name": (WorkerOutcome("ok", value=replace(DRAFT, images=(DraftImage("a-00000000", "0" * 64, "png", 0, (), b""),) * 2)), "import_unreadable", {}),
}


@pytest.mark.parametrize("name", OUTCOMES)
def test_each_failure_of_the_child_becomes_a_refusal(client: TestClient, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, name: str) -> None:
    outcome, code, context = OUTCOMES[name]
    monkeypatch.setattr(reading, "run_word_worker_sync", lambda *_args, **_kwargs: outcome)

    with caplog.at_level(logging.INFO, logger="app.imports.reading"):
        response = upload(client, build_korean_docx("비밀 글"), name="비밀.docx")

    assert refuse_code(response) == (422, {"code": code, **context})
    [record] = [record for record in caplog.records if record.name == "app.imports.reading"]
    assert record.levelno == (logging.INFO if outcome.outcome == "rejected" else logging.WARNING) and "비밀" not in caplog.text


def test_a_refused_re_read_leaves_the_import_as_it_was(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    view = read_import(client, build_korean_docx("그대로 남는다."))
    monkeypatch.setattr(reading, "run_word_worker_sync", lambda *_args, **_kwargs: WorkerOutcome("failed", worker.TIMEOUT))

    response = call(client, "PUT", f"/{view['id']}/layout", json={"layout": "en_only"})

    assert refuse_code(response) == (422, {"code": "import_timeout"})
    assert call(client, "GET", f"/{view['id']}").json() == view


def test_too_many_slow_pictures_do_not_hold_the_queue(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """그림 하나는 화소 한도 안이라도 수백 장이면 몇 분이다 — 기한을 넘으면 나눠 올리라고 한다."""
    monkeypatch.setattr(reading, "IMAGE_CHECK_SECONDS", -1)

    response = upload(client, build_korean_docx("그림이 많다.", picture_line("many.png"), media={"many.png": make_picture()}))

    assert refuse_code(response) == (422, {"code": "import_too_large", "reason": "content", "max": -1})


def test_pictures_over_their_own_limits_are_left_out_not_stored(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """바꿀 그림은 원래 바이트가 크다 — 행 하나가 너무 크면 밤 백업(pg_dump)이 메모리를 넘긴다."""
    monkeypatch.setattr(reading, "MAX_RAW_IMAGE_BYTES", 50)
    monkeypatch.setattr(reading, "MAX_ASSET_BYTES", 50)
    media = {"diagram.emf": b"\x01\x00\x00\x00" + b"\x00" * 36 + b" EMF" + b"\x00" * 100, "photo.png": make_picture()}

    view = read_import(client, build_korean_docx(picture_line("diagram.emf"), f.p("그림 1. 도면"), picture_line("photo.png"), media=media))

    assert view["images_pending"] == 0 and len([item for item in view["report"] if item["code"] == "image_unusable"]) == 2
    assert [call(client, "GET", image["url"].removeprefix("/api/imports")).content for image in view["images"]] == [b"", b""]
