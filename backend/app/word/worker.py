"""격리 읽기 — Word 하나를 바꾸거나 보기용 사본을 만드는 일을 시간 · 메모리 한도를 건 자식 프로세스 하나에서 돌린다(계획 D70 · W1b · W7).

- 자식은 `python -I -B`로 새로 띄운다(`subprocess.Popen`, 허용 목록 환경 · 새 세션 · `close_fds`). 처음부터 환경에 시크릿이 없다 — 띄운 뒤 지우는 방식은
  `/proc/<pid>/environ`에 처음 값이 남는다. 부르는 함수는 `convert_word`(run_word_worker)와 `build_view_copy`(run_view_worker) 둘로 못 박았다(시험용 `_target`만 예외).
- 경계를 넘는 것은 ImportDraft와 보기용 사본(바이트 하나)뿐이고 피클을 쓰지 않는다: 요청 = 고정 머리 + 설정 JSON + 파일, 답 = 고정 머리 + JSON(글 · 보고 · 수 | 사본의 크기) + 덩이(wire.py).
  부모는 머리의 크기를 정수 · 범위로 보고, 그림은 남은 한도(limits.max_image_bytes)를 하나씩 빼며 받고, JSON은 칸마다 꼴을 본다. 어긋나면 parse_error.
- 기한: 시작부터 끝까지 한 단조 시계가 덮는다. 부모의 읽기 · 쓰기는 막히지 않는 파이프 + select라 자식이 죽는 것에 기대지 않는다 — 자식이 안 읽어도 · 답을 보내다
  멈춰도 · 손자 프로세스가 파이프를 쥐고 있어도 기한에 돌아온다. 끝낼 때는 어떤 길이든 프로세스 묶음째(`os.killpg`) 죽인다(POSIX — 서버 리눅스와 맥).
- 자식 stderr는 버리고(자식 안에서 stdout도 막는다), 로그에는 까닭 코드와 예외 클래스 이름만 남는다.
W5 주의: 기다리던 코루틴이 취소돼도 스레드와 자식은 기한까지 돈다 — "동시 1"은 `asyncio.Semaphore`가 아니라 이 호출을 감싼 스레드 안의 잠금으로 건다.
출처: sop-archivist backend/app/sop/extract/worker.py의 기한 · 정리 구조 (2026-12-22 복사 후 수정).
"""

import asyncio
import dataclasses
import hashlib
import io
import json
import os
import select
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Generic, Literal, TypeVar

from app.word import wire
from app.word.child import DEFAULT_TARGET, VIEW_TARGET
from app.word.draft import ImportDraft
from app.word.types import TOO_LARGE, WordLimits

WORKER_TIMEOUT_SECONDS = 60  # 시작부터 끝까지 — 넘으면 자식을 묶음째 죽이고 timeout
WORKER_MEMORY_MIB = 1024  # 리눅스 RLIMIT_AS(가상 메모리) — 넘는 할당은 MemoryError가 된다(맥은 걸지 않는다)
MAX_META_BYTES = 8 * 1024 * 1024  # 답의 머리 JSON 크기 — 두 언어 원문(언어마다 50만 자) + 보고 + 수가 들고 글이 한글이어도 이 안이다
META_MEMORY_FACTOR = 40  # 못된 JSON(작은 값이 빽빽한 것)을 풀면 바이트의 몇 배가 메모리를 쓰는가 — 정상 문서는 4.3배, 자식이 일부러 짠 최악은 약 40배(검토 재현). 그림과는 따로 센다: 꼴을 보고 사전을 버린 뒤에야 그림을 받는다 — tests/test_deploy_config.py가 backend 메모리 절반과 대조한다
MAX_VIEW_META_BYTES = 4096  # 사본 답의 머리 JSON — 크기 하나이거나 거절의 까닭이다
EXIT_GRACE_SECONDS = 5  # 묶음을 죽인 뒤 자식을 거두는 데 기다리는 시간
POLL_SECONDS = 0.2  # select가 깨어 자식이 살아 있는지 보는 간격
CHILD_ENV_KEEP = ("PATH", "LANG", "LC_ALL", "LC_CTYPE")  # 부모 환경에서 자식에게 넘기는 것 — 시크릿(DB · SMTP · 토큰)은 자식에게 필요 없다
CHILD_ENV_FIXED = {"PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}  # 로케일이 없는 환경(C)에서도 한글 경로 · 글이 UTF-8로 읽히게
DEFAULT_CHILD_MODULE = "app.word.child"
_CHUNK = 1 << 16

# 실패 까닭 코드(outcome == "failed")
TIMEOUT = "timeout"
CRASHED = "crashed"  # 결과 없이 죽음(메모리 상한의 abort · OOM kill 포함)
RESULT_TOO_LARGE = "result_too_large"
OUT_OF_MEMORY = "out_of_memory"  # 자식의 MemoryError — RLIMIT_AS에 걸렸다
PARSE_ERROR = "parse_error"  # 그 밖 예외나 꼴이 틀린 답 — 클래스 이름만 error_class에
_SHAPE_ERRORS = (wire.WireError, ValueError, ArithmeticError, TypeError, RecursionError)  # 자식이 보낸 JSON을 푸는 동안 날 수 있는 것

Value = TypeVar("Value", ImportDraft, bytes)


@dataclass(frozen=True)
class WorkerOutcome(Generic[Value]):
    """자식 한 번의 결과 — outcome이 판정이다. rejected면 code · what · limit이 WordRejected의 것, failed면 code는 위 까닭 코드,
    ok면 value가 바란 답(초안이나 사본). error_class는 자식에서 난 예외의 클래스 이름(메시지는 문서 글을 담을 수 있어 넘기지 않는다)."""

    outcome: Literal["ok", "rejected", "failed"]
    code: str = ""
    what: str = ""
    limit: int | None = None
    value: Value | None = None
    error_class: str | None = None


class _Failed(Exception):
    """내부 — 기한이 지났거나 자식이 답 없이 죽었다."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def run_word_worker_sync(
    data: bytes,
    limits: WordLimits | None = None,
    *,
    file_name: str = "",
    layout: str | None = None,
    icons: dict[str, str] | None = None,
    timeout_s: float = WORKER_TIMEOUT_SECONDS,
    memory_mib: int = WORKER_MEMORY_MIB,
    max_meta_bytes: int = MAX_META_BYTES,
    _target: tuple[str, str] = DEFAULT_TARGET,
    _child_module: str = DEFAULT_CHILD_MODULE,
) -> WorkerOutcome[ImportDraft]:
    """자식 하나를 띄워 convert_word(data, limits, …)를 돌리고 ImportDraft를 받는다(블로킹 — 부모는 스레드에서 부른다). 어떤 길로 끝나든 묶음을 남기지 않는다.

    `_target` · `_child_module`은 시험이 못된 자식을 끼우는 길이다 — 서비스 코드는 쓰지 않는다.
    """
    limits = limits or WordLimits()
    config = {"reply": wire.REPLY_DRAFT, "target": list(_target), "max_meta_bytes": max_meta_bytes, "file_name": file_name, "layout": layout, "icons": icons or {}}
    return _run_child(
        data, limits, config, timeout_s=timeout_s, memory_mib=memory_mib, child_module=_child_module,
        receive=lambda process, deadline: _receive_draft(process, deadline, limits, max_meta_bytes),
    )


def run_view_worker_sync(
    data: bytes,
    limits: WordLimits | None = None,
    *,
    is_plain: bool = False,
    timeout_s: float = WORKER_TIMEOUT_SECONDS,
    memory_mib: int = WORKER_MEMORY_MIB,
    _target: tuple[str, str] = VIEW_TARGET,
    _child_module: str = DEFAULT_CHILD_MODULE,
) -> WorkerOutcome[bytes]:
    """보기용 사본(view_copy.build_view_copy)을 같은 격리 자식에서 만든다 — 한도 · 기한 · 환경이 바꾸기와 같다. 이미 받은 파일이라도 다시 푸는 일이다.
    is_plain은 화면이 그리다 멈췄을 때 받는 덜 꾸민 사본이다."""
    limits = limits or WordLimits()
    return _run_child(
        data, limits, {"reply": wire.REPLY_VIEW, "target": list(_target), "is_plain": is_plain}, timeout_s=timeout_s, memory_mib=memory_mib, child_module=_child_module,
        receive=lambda process, deadline: _receive_view(process, deadline, wire.get_max_view_bytes(limits)),
    )


def _run_child(
    data: bytes,
    limits: WordLimits,
    config: dict[str, object],
    *,
    timeout_s: float,
    memory_mib: int,
    child_module: str,
    receive: Callable[[subprocess.Popen[bytes], float], WorkerOutcome[Value]],
) -> WorkerOutcome[Value]:
    if len(data) > limits.max_file_bytes:
        return WorkerOutcome("rejected", TOO_LARGE, "file", limits.max_file_bytes)
    settings = json.dumps({"limits": asdict(limits), "memory_mib": memory_mib, **config}, ensure_ascii=True).encode("ascii")
    request = wire.REQUEST_HEAD.pack(wire.REQUEST_MAGIC, len(settings), len(data)), settings, data
    deadline = time.monotonic() + timeout_s  # 띄우기 전부터 잰다
    process = subprocess.Popen(  # noqa: S603 -- 인자는 우리 인터프리터 · 고정 코드 · 우리 경로뿐이다
        _build_command(child_module), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        env=_build_environment(), cwd=_backend_root(), start_new_session=True, close_fds=True, bufsize=0,
    )
    try:
        assert process.stdin is not None and process.stdout is not None  # noqa: S101 -- PIPE로 띄웠다
        os.set_blocking(process.stdin.fileno(), False)
        os.set_blocking(process.stdout.fileno(), False)
        _send_request(process, request, deadline)
        return receive(process, deadline)
    except _Failed as failure:
        return WorkerOutcome("failed", failure.code)
    finally:
        _stop_group(process)


async def run_word_worker(data: bytes, limits: WordLimits | None = None, **options: object) -> WorkerOutcome[ImportDraft]:
    """run_word_worker_sync를 스레드에서 — 이벤트 루프를 막지 않는다."""
    return await asyncio.to_thread(lambda: run_word_worker_sync(data, limits, **options))  # type: ignore[arg-type]


async def run_view_worker(data: bytes, limits: WordLimits | None = None, *, is_plain: bool = False) -> WorkerOutcome[bytes]:
    """run_view_worker_sync를 스레드에서."""
    return await asyncio.to_thread(lambda: run_view_worker_sync(data, limits, is_plain=is_plain))


def _backend_root() -> str:
    """app 패키지가 든 폴더 — `-I`는 현재 폴더 · PYTHONPATH를 sys.path에 넣지 않으니 자식에게 명시한다(서버 /app, 로컬 backend/)."""
    return str(Path(__file__).resolve().parents[2])


def _build_command(child_module: str) -> list[str]:
    if not all(part.isidentifier() for part in child_module.split(".")):
        raise ValueError("bad child module")
    code = f"import sys; sys.path.insert(0, sys.argv[1]); from {child_module} import main; main()"
    return [sys.executable, "-I", "-B", "-c", code, _backend_root()]


def _build_environment() -> dict[str, str]:
    """허용 목록 환경 — 부모 환경에서 이름이 허용된 것만, 거기에 고정 값."""
    environment = {name: os.environ[name] for name in CHILD_ENV_KEEP if name in os.environ}
    environment.update(CHILD_ENV_FIXED)
    return environment


def _wait_for(fd: int, event: int, seconds: float) -> bool:
    """기술자가 준비됐는가 — poll이라 기술자 번호가 1024를 넘어도 된다(select는 넘으면 ValueError)."""
    poller = select.poll()
    poller.register(fd, event)
    return bool(poller.poll(max(0, int(seconds * 1000))))


def _send_request(process: subprocess.Popen[bytes], parts: tuple[bytes, ...], deadline: float) -> None:
    """요청을 막히지 않는 쓰기로 보낸다 — 자식이 안 읽으면 기한에 timeout. 자식이 먼저 닫으면(큰 파일을 거절하고 끝남) 쓰기만 멈추고 답을 읽는다."""
    assert process.stdin is not None  # noqa: S101
    fd = process.stdin.fileno()
    for part in parts:
        view = memoryview(part)
        while view:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise _Failed(TIMEOUT)
            if _wait_for(fd, select.POLLOUT, min(remaining, POLL_SECONDS)):
                try:
                    view = view[os.write(fd, view[:_CHUNK]) :]
                except BlockingIOError:
                    continue
                except OSError:  # BrokenPipe — 자식이 더 안 읽는다
                    return
            elif process.poll() is not None:
                return


def _read_exact(process: subprocess.Popen[bytes], size: int, deadline: float) -> bytes:
    """막히지 않는 읽기 + 단조 시계 — 자식이 안 보내도 · 손자가 파이프를 쥐어 EOF가 안 와도 기한에 돌아온다.
    받은 조각은 BytesIO에 쓴다 — 목록에 모았다가 잇는 방식은 1바이트씩 흘리는 자식에게 조각마다 개체 하나(수십 배)가 든다."""
    assert process.stdout is not None  # noqa: S101
    fd = process.stdout.fileno()
    out = io.BytesIO()
    while size > 0:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise _Failed(TIMEOUT)
        if _wait_for(fd, select.POLLIN, min(remaining, POLL_SECONDS)):
            try:
                chunk = os.read(fd, min(size, 1 << 20))
            except BlockingIOError:
                continue
            if not chunk:  # EOF — 자식이 닫았는데 덜 보냈다(POLLHUP도 여기로 온다)
                raise _Failed(CRASHED)
            out.write(chunk)
            size -= len(chunk)
        elif process.poll() is not None and not _wait_for(fd, select.POLLIN, 0):
            raise _Failed(CRASHED)  # 자식은 갔고 읽을 것이 없다(손자가 파이프를 쥐고 있어도 기다리지 않는다)
    return out.getvalue()


def _receive_head(process: subprocess.Popen[bytes], deadline: float, max_meta_bytes: int) -> tuple[dict[str, object], int] | WorkerOutcome[Any]:
    """답의 머리 JSON과 뒤따를 덩이 수 — 거절 · 실패를 알렸거나 꼴이 틀렸으면 그 결과."""
    magic, status, meta_size, blob_count = wire.RESPONSE_HEAD.unpack(_read_exact(process, wire.RESPONSE_HEAD.size, deadline))
    if magic != wire.RESPONSE_MAGIC or status not in (wire.STATUS_OK, wire.STATUS_REJECTED, wire.STATUS_FAILED) or blob_count > wire.MAX_BLOBS:
        return WorkerOutcome("failed", PARSE_ERROR, error_class="WireError")
    if meta_size > max_meta_bytes:
        return WorkerOutcome("failed", RESULT_TOO_LARGE, "meta", max_meta_bytes)
    meta = _read_exact(process, meta_size, deadline)
    try:
        document = wire.parse_meta(meta)
        if status == wire.STATUS_OK:
            return document, blob_count
        note = wire.build_refusal(document)
    except _SHAPE_ERRORS as error:
        return WorkerOutcome("failed", PARSE_ERROR, error_class=type(error).__name__)
    return WorkerOutcome("rejected" if status == wire.STATUS_REJECTED else "failed", note.code, note.what, note.limit, None, note.error_class)


def _receive_draft(process: subprocess.Popen[bytes], deadline: float, limits: WordLimits, max_meta_bytes: int) -> WorkerOutcome[ImportDraft]:
    head = _receive_head(process, deadline, max_meta_bytes)
    if isinstance(head, WorkerOutcome):
        return head
    document, blob_count = head
    try:
        sizes = wire.list_blob_sizes(document)
        if len(sizes) != blob_count:
            raise wire.WireError("images: count differs from the head")
        draft = wire.build_draft(document, None)  # 그림을 받기 전에 JSON 전체의 꼴을 보고, 원래 사전은 버린다 — 그림 메모리와 겹치지 않게
        del document, head
    except _SHAPE_ERRORS as error:
        return WorkerOutcome("failed", PARSE_ERROR, error_class=type(error).__name__)
    remaining_bytes = limits.max_image_bytes  # 남은 한도를 하나씩 빼며 본다 — 머리가 거짓말한 큰 크기를 믿고 기다리지 않는다(받기 전에 모두 센다)
    for size in sizes:
        if size > remaining_bytes:
            return WorkerOutcome("failed", RESULT_TOO_LARGE, "images", limits.max_image_bytes)
        remaining_bytes -= size
    images = []
    for image, size in zip(draft.images, sizes, strict=True):
        data = _read_exact(process, size, deadline)
        if hashlib.sha256(data).hexdigest() != image.sha256:  # 자식이 적은 해시를 믿지 않고 다시 잰다
            return WorkerOutcome("failed", PARSE_ERROR, error_class="WireError")
        images.append(dataclasses.replace(image, data=data))
    return WorkerOutcome("ok", value=dataclasses.replace(draft, images=tuple(images)))


def _receive_view(process: subprocess.Popen[bytes], deadline: float, max_bytes: int) -> WorkerOutcome[bytes]:
    head = _receive_head(process, deadline, MAX_VIEW_META_BYTES)
    if isinstance(head, WorkerOutcome):
        return head
    document, blob_count = head
    try:
        size = wire.read_view_size(document)
        if blob_count != 1:
            raise wire.WireError("view: one blob expected")
    except _SHAPE_ERRORS as error:
        return WorkerOutcome("failed", PARSE_ERROR, error_class=type(error).__name__)
    if size > max_bytes:
        return WorkerOutcome("failed", RESULT_TOO_LARGE, "view", max_bytes)
    return WorkerOutcome("ok", value=_read_exact(process, size, deadline))


def _stop_group(process: subprocess.Popen[bytes]) -> None:
    """프로세스 묶음째 죽이고 거둔다 — 어떤 길로 끝나든(성공 포함) 손자가 남지 않게. 자식이 이미 갔어도 묶음에 남은 손자는 죽인다."""
    try:
        os.killpg(process.pid, signal.SIGKILL)  # start_new_session이라 묶음 번호 = 자식 pid
    except (ProcessLookupError, PermissionError):
        pass  # 묶음이 이미 비었다
    try:
        process.wait(timeout=EXIT_GRACE_SECONDS)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
    for stream in (process.stdin, process.stdout):
        if stream is not None:
            try:
                stream.close()
            except OSError:
                pass  # 이미 닫힌 파이프
