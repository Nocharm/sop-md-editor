"""올린 Word 읽기와 보기용 사본 만들기 — 격리 자식을 한 번에 하나만 돌리고(D70), 자식의 까닭을 화면의 거절로 옮기고, 그림을 지금의 그림 검사로 거른다.

잠금이 둘이다. `_turn`은 요청 하나의 읽기 · 그림 검사 · 저장을 통째로 덮는다 — 그림 바이트(200 MiB까지)가 부모 메모리에 한 벌만 있게. 기다리는 요청은 파일을 디스크에 둔 채라
메모리도 스레드도 쥐지 않는다. `_child`는 자식 하나를 스레드 안에서 덮는다 — 기다리던 코루틴이 취소돼도 스레드와 자식은 기한까지 도니, 앞의 자물쇠만으로는 자식이 둘이 된다.
로그에는 크기 · 시간 · 까닭 코드 · 예외 이름만 남긴다(파일 이름 · 글은 대외비다).
"""

import asyncio
import logging
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from typing import NoReturn

from fastapi import HTTPException

from app.dialect.numbers import StepNumbers
from app.errors import raise_rule
from app.media.images import MAX_ASSET_BYTES, find_image_problems, sniff_image
from app.word import types as word
from app.word import worker
from app.word.draft import DraftImage, ImportDraft
from app.word.languages import LAYOUTS
from app.word.text import READABLE_IMAGES
from app.word.types import MAX_FILE_BYTES
from app.word.worker import Value, WorkerOutcome, run_view_worker_sync, run_word_worker_sync

logger = logging.getLogger(__name__)

QUEUE_SECONDS = 30  # 앞의 읽기를 기다리는 시간 — 넘으면 import_busy. 늘리면 nginx /api/imports의 기한도 늘린다(tests/test_deploy_config.py가 본다)
IMAGE_CHECK_SECONDS = 20  # 그림 검사 전체의 기한 — 묶어 보면 200장이 1초쯤이다(맥). 큰 그림을 수백 장 담아 다음 사람을 몇 분씩 막는 문서만 걸린다
# 브라우저가 바꿀 그림(emf · bmp …)의 원래 바이트 — 넘으면 못 쓰는 그림이다. pg_dump가 큰 값의 네 배를 써서(docker-compose.yml db-backup 512M) 밤 백업이 죽지 않게
MAX_RAW_IMAGE_BYTES = 32 * 1024 * 1024
PLAIN_KINDS = ("png", "jpeg")  # 그대로 쓰는 그림 — Word 읽기가 바이트 머리로 정한 갈래
PLAIN_TYPES = ("image/png", "image/jpeg")
_MIB = 1024 * 1024
_ZIP_SIGNATURE = b"PK"
_WORD_STREAM, _ENCRYPTED_STREAM = ("WordDocument".encode("utf-16-le"), "EncryptedPackage".encode("utf-16-le"))  # OLE 복합 문서의 폴더에 적힌 이름

_turn = asyncio.Lock()
_child = threading.Lock()


@dataclass(frozen=True)
class CheckedImage:
    asset_id: str
    media_type: str | None  # 그대로 쓸 수 있는 종류 — None이면 브라우저가 PNG로 바꿔 올린다
    data: bytes
    is_given_up: bool


@asynccontextmanager
async def take_turn() -> AsyncIterator[None]:
    """읽기 한 자리 — 들어온 차례로, QUEUE_SECONDS까지 기다린다."""
    try:
        async with asyncio.timeout(QUEUE_SECONDS):
            await _turn.acquire()
    except TimeoutError:
        raise_rule(503, "import_busy")
    try:
        yield
    finally:
        _turn.release()


async def read_word(data: bytes, *, file_name: str, layout: str | None, icons: Mapping[str, str], steps: Mapping[str, StepNumbers]) -> ImportDraft:
    """Word 바이트 → 초안(take_turn 안에서). steps는 문서 종류 → 그 규칙의 번호 목록 번호. 받지 못하면 까닭을 거절로 낸다. 걸린 시간은 counts의 read.ms에."""
    outcome, duration_ms = await _run_alone(lambda: run_word_worker_sync(data, file_name=file_name, layout=layout, icons=dict(icons), steps=steps))
    draft = outcome.value
    if draft is None or not _is_usable(draft):
        failed = outcome if draft is None else replace(outcome, code=worker.PARSE_ERROR, error_class="UnexpectedDraft")
        _log_failure("word import not read", failed, data, duration_ms)
        _refuse(failed, data)
    if not dict(draft.counts).get("chars.word"):
        raise_rule(422, "import_empty")
    return replace(draft, counts=(*draft.counts, ("read.ms", duration_ms)))


async def make_view(data: bytes, *, is_plain: bool) -> bytes:
    """Word 바이트 → 보기용 사본(take_turn 안에서) — 이미 읽은 파일이라도 다시 푸는 일이라 읽기와 같은 자리 · 같은 거절이다."""
    outcome, duration_ms = await _run_alone(lambda: run_view_worker_sync(data, is_plain=is_plain))
    if outcome.value is None:
        _log_failure("word view copy not made", outcome, data, duration_ms)
        _refuse(outcome, data)
    return outcome.value


async def _run_alone(run: Callable[[], WorkerOutcome[Value]]) -> tuple[WorkerOutcome[Value], int]:
    """자식 하나를 스레드에서 — (결과, 걸린 ms). 앞의 자식이 아직 돌면(취소된 요청이 남긴 것) 그만큼 기다리고, 그래도 안 끝나면 거절한다."""

    def run_in_turn() -> WorkerOutcome[Value] | None:
        if not _child.acquire(timeout=QUEUE_SECONDS):
            return None
        try:
            return run()
        finally:
            _child.release()

    started = time.monotonic()
    outcome = await asyncio.to_thread(run_in_turn)
    if outcome is None:
        raise_rule(503, "import_busy")
    return outcome, round((time.monotonic() - started) * 1000)


def _log_failure(message: str, outcome: WorkerOutcome[Value], data: bytes, duration_ms: int) -> None:
    code, error = outcome.code, outcome.error_class
    level = logging.INFO if outcome.outcome == "rejected" else logging.WARNING  # 받지 않는 파일은 흔한 일, 자식의 실패는 우리가 볼 일
    logger.log(level, "%s: %s %s", message, code, error, extra={"code": code, "error": error, "size": len(data), "duration_ms": duration_ms})


def _is_usable(draft: ImportDraft) -> bool:
    """약속한 값인가 — 자식은 올린 파일을 읽은 프로세스라 믿지 않는다. 꼴은 wire가 봤고, 여기서는 이 앱이 아는 배치 · 언어인지 본다."""
    langs = [source.lang for source in draft.sources]
    names, files = [image.asset_id for image in draft.images], {image.sha256 for image in draft.images}
    is_known = draft.layout in LAYOUTS and bool(langs) and set(langs) <= {"en", "ko"}
    return is_known and len(set(langs)) == len(langs) and len(set(names)) == len(names) and all(icon.sha256 in files for icon in draft.icons)


def _refuse(outcome: WorkerOutcome[Value], data: bytes) -> NoReturn:
    """자식의 까닭 → 화면의 거절(docs/architecture/word-import-api.md) — max는 그 단위의 수(file은 MB)."""
    code = outcome.code
    if code == word.PDF:
        raise_rule(422, "import_not_docx", reason="pdf")
    if code == word.OLE_CONTAINER:  # 옛 .doc와 암호 · DRM이 걸린 .docx가 같은 상자를 쓴다 — 안에 든 이름으로 가른다
        if _ENCRYPTED_STREAM in data:
            raise_rule(422, "import_protected")
        raise_rule(422, "import_not_docx", reason="doc" if _WORD_STREAM in data else "other")
    if code in (word.DRM_MARKED, word.ENCRYPTED):
        raise_rule(422, "import_protected")
    if code == word.NOT_DOCX or code == word.NOT_ZIP and not data.startswith(_ZIP_SIGNATURE):  # zip 머리가 있는데 못 열면 깨진 docx다
        raise_rule(422, "import_not_docx", reason="other")
    if code == word.TOO_LARGE and outcome.what == "file":
        raise_rule(422, "import_too_large", reason="file", max=MAX_FILE_BYTES // _MIB)
    if code == word.TOO_LARGE and outcome.what == "source":
        raise_rule(422, "import_too_large", reason="source", max=outcome.limit or 0)
    is_overfull = code == word.UNSAFE_ZIP and outcome.what in ("unzipped", "entries")  # 속임수가 아니라 그냥 큰 문서일 수 있다 — 나누면 들어온다
    if is_overfull or code in (word.TOO_LARGE, worker.OUT_OF_MEMORY, worker.RESULT_TOO_LARGE):
        raise_rule(422, "import_too_large", reason="content", max=outcome.limit or 0)
    if code == worker.TIMEOUT:
        raise_rule(422, "import_timeout")
    raise_rule(422, "import_unreadable")


async def check_images(images: Iterable[DraftImage]) -> list[CheckedImage]:
    """그림마다 쓸 수 있는지 — 못 쓰는 그림은 문서를 거절하지 않고 표시만 한다: 사람이 그 자리에 다시 넣는다."""
    images = list(images)
    types = [_find_plain_type(image) for image in images]
    plain = [index for index, media_type in enumerate(types) if media_type is not None]
    try:
        problems = await find_image_problems([(types[index] or "", images[index].data) for index in plain], deadline=time.monotonic() + IMAGE_CHECK_SECONDS)
    except TimeoutError:
        raise_rule(422, "import_too_large", reason="content", max=IMAGE_CHECK_SECONDS)
    for index, problem in zip(plain, problems, strict=True):
        if problem is not None:
            types[index] = None
    return [_build_checked(image, media_type) for image, media_type in zip(images, types, strict=True)]


def _build_checked(image: DraftImage, media_type: str | None) -> CheckedImage:
    if _is_too_big(image) or image.kind not in READABLE_IMAGES:
        return CheckedImage(image.asset_id, None, b"", is_given_up=True)  # 큰 바이트는 담지 않는다
    return CheckedImage(image.asset_id, media_type, image.data, is_given_up=image.kind in PLAIN_KINDS and media_type is None)


def _is_too_big(image: DraftImage) -> bool:
    return len(image.data) > (MAX_ASSET_BYTES if image.kind in PLAIN_KINDS else MAX_RAW_IMAGE_BYTES)


def _find_plain_type(image: DraftImage) -> str | None:
    """그대로 쓰려는 PNG · JPEG의 종류 — 정말 찍히는지는 find_image_problems가 올린 그림과 같은 검사(화소 한도 · Typst가 그려 봄)로 본다."""
    if image.kind not in PLAIN_KINDS or _is_too_big(image):
        return None
    try:
        media_type = sniff_image(image.data)
    except HTTPException:  # 거절(image_invalid) — 여기서는 문서 전체가 아니라 그림 하나의 일이다
        return None
    return media_type if media_type in PLAIN_TYPES else None
