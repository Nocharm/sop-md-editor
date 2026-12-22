"""묵은 것 지우기 — 만들지 않은 들여오기는 7일 뒤 파일 · 그림째, 만든 것과 아직 7일이 안 된 것은 그대로. 고리는 한 번 실패해도 돈다."""

import asyncio
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app import main
from app.clock import now
from app.db import SessionLocal
from app.imports import cleanup
from app.imports.models import WordImport, WordImportImage
from tests.documents import run_async
from tests.imports import build_korean_docx, call, create_document, make_picture, picture_line, read_import, refuse_code


def test_an_import_nobody_finished_is_removed_after_seven_days(client: TestClient) -> None:
    views = [read_import(client, build_korean_docx(f"{number}번째 문서다.", picture_line("p.png"), media={"p.png": make_picture()})) for number in range(3)]
    old, recent, used = (view["id"] for view in views)
    create_document(client, views[2])

    async def age() -> None:
        async with SessionLocal() as session:
            for import_id, days in ((old, 7.01), (recent, 6.99), (used, 30)):
                await session.execute(update(WordImport).where(WordImport.id == import_id).values(created_at=now() - timedelta(days=days)))
            await session.commit()

    async def load_image_owners() -> set[int]:
        async with SessionLocal() as session:
            return set(await session.scalars(select(WordImportImage.import_id)))

    run_async(client, age)

    assert run_async(client, cleanup.purge_stale_imports) >= 1
    assert refuse_code(call(client, "GET", f"/{old}")) == (404, {"code": "import_not_found"})
    assert [call(client, "GET", f"/{import_id}").status_code for import_id in (recent, used)] == [200, 200]
    owners = run_async(client, load_image_owners)
    assert old not in owners and recent in owners
    assert run_async(client, cleanup.purge_stale_imports) == 0


def test_the_app_starts_the_loop_and_stops_it_with_itself(monkeypatch: pytest.MonkeyPatch) -> None:
    events: list[str] = []

    async def fake_loop() -> None:
        events.append("started")
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            events.append("cancelled")
            raise

    monkeypatch.setattr(main, "run_import_cleanup_loop", fake_loop)

    with TestClient(main.app) as app_client:
        assert app_client.get("/api/health").status_code == 200

    assert events == ["started", "cancelled"]


def test_the_loop_runs_at_once_and_survives_a_failure(monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    calls: list[int] = []

    async def purge() -> int:
        calls.append(len(calls))
        if len(calls) == 1:
            raise RuntimeError("secret detail")
        return 2

    monkeypatch.setattr(cleanup, "purge_stale_imports", purge)
    monkeypatch.setattr(cleanup, "PURGE_EVERY_SECONDS", 0)

    async def run() -> None:
        task = asyncio.create_task(cleanup.run_import_cleanup_loop())
        while len(calls) < 3:
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(asyncio.wait_for(run(), 5))
    assert "word import purge failed: RuntimeError" in caplog.text and "secret detail" not in caplog.text
