"""한 번에 하나 — 자식이 둘이 뜨지 않고, 오래 기다리면 import_busy, 읽는 동안에도 앱은 답하고, 취소돼도 앞 자식이 끝나야 다음이 뜬다."""

import asyncio
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.imports import reading
from app.word.draft import DraftSource, ImportDraft
from app.word.worker import WorkerOutcome, run_word_worker_sync
from tests.imports import build_korean_docx, refuse_code, upload

OUTCOME = WorkerOutcome(
    "ok", value=ImportDraft("ko_only", "read", sources=(DraftSource("ko", "글\n", ()),), meta=(), report=(), images=(), icons=(), counts=(("chars.word", 1),))
)


class SlowChild:
    """자식 대신 — release까지 끝나지 않고, 함께 돈 수의 최댓값을 센다."""

    def __init__(self, work: Callable[..., WorkerOutcome] | None = None) -> None:
        self.release, self.started = threading.Event(), threading.Event()
        self.work = work
        self.running = self.peak = 0

    def __call__(self, data: bytes, **options: object) -> WorkerOutcome:
        self.running += 1
        self.peak = max(self.peak, self.running)
        self.started.set()
        try:
            self.release.wait(10)
            return self.work(data, **options) if self.work else OUTCOME
        finally:
            self.running -= 1


def test_two_uploads_at_once_are_read_one_after_the_other(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    child = SlowChild(run_word_worker_sync)  # type: ignore[arg-type]
    monkeypatch.setattr(reading, "run_word_worker_sync", child)

    with ThreadPoolExecutor(3) as pool:
        uploads = [pool.submit(upload, client, build_korean_docx(f"{number}번째 문서다.")) for number in range(3)]
        assert child.started.wait(5)
        started = time.monotonic()
        health = client.get("/api/health")  # 읽는 동안에도 앱은 바로 답한다
        waited = time.monotonic() - started
        child.release.set()
        responses = [found.result(30) for found in uploads]

    assert [response.status_code for response in responses] == [201] * 3 and child.peak == 1
    assert health.status_code == 200 and waited < 2
    assert len({response.json()["id"] for response in responses}) == 3


def test_a_wait_that_is_too_long_answers_busy(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    child = SlowChild()
    monkeypatch.setattr(reading, "run_word_worker_sync", child)
    monkeypatch.setattr(reading, "QUEUE_SECONDS", 0.2)

    with ThreadPoolExecutor(1) as pool:
        first = pool.submit(upload, client, build_korean_docx("먼저 온 문서다."))
        assert child.started.wait(5)
        second = upload(client, build_korean_docx("뒤에 온 문서다."))
        child.release.set()

    assert refuse_code(second) == (503, {"code": "import_busy"})  # 답이 끊긴 것과 가르게 까닭이 있다
    assert first.result(10).status_code == 201 and upload(client, build_korean_docx("다음 문서다.")).status_code == 201


def test_a_cancelled_request_still_keeps_the_next_child_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    """기다리던 코루틴이 취소돼도 스레드와 자식은 돈다 — 그 자식이 끝나기 전에는 둘째 자식이 뜨지 않는다."""
    child = SlowChild()
    monkeypatch.setattr(reading, "run_word_worker_sync", child)
    monkeypatch.setattr(reading, "QUEUE_SECONDS", 0.2)

    async def read() -> object:
        return await reading.read_word(b"x", file_name="", layout=None, icons={}, steps={})

    async def run() -> None:
        first = asyncio.create_task(read())
        await asyncio.to_thread(child.started.wait, 5)
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        with pytest.raises(HTTPException) as refused:
            await read()
        assert (refused.value.status_code, refused.value.detail) == (503, {"code": "import_busy"})
        child.release.set()
        await asyncio.sleep(0.1)
        await read()

    asyncio.run(run())
    assert child.peak == 1
