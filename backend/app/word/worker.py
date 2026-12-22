"""격리 읽기 — 읽기 · 바꾸기를 시간 · 메모리 한도를 건 spawn 자식 프로세스 하나에서 돌린다(계획 D70).

남이 올린 파일이 backend 프로세스를 멈추거나 메모리를 다 쓰지 못하게 한다. 자식 대상은 새 인터프리터가 import할 수 있는 모듈 최상위 함수여야 하고
(W2가 convert_word를 끼운다), 값은 피클로 오간다.

- 시간: 시작부터 끝까지(파일 보내기 · 읽기 · 답 받기 모두) 하나의 타이머가 덮고, 기한이 되면 자식을 kill한다 — 자식이 일찍 죽거나 읽지 않거나
  답을 보내다 멈춰도 부모는 기한 안에 돌아온다. 자식 인자에는 작은 값만 싣고 파일은 시작한 뒤 따로 보낸다.
- 메모리: 구조(문단 · 표 나무)와 그림 바이트를 따로 보낸다. 구조 피클은 MAX_STRUCTURE_BYTES까지(부모에서 풀면 STRUCTURE_MEMORY_FACTOR배쯤 든다),
  그림은 하나씩 받아 합이 limits.max_image_bytes를 넘으면 거절한다. 자식은 나무의 문단 · 칸 수(limits.max_tree_nodes)가 넘으면 먼저 거절한다.
- 부모가 되살리는 것: 허용한 모듈(기본 app.word.types)의 클래스 이름 그대로만 — 점이 든 이름(os.system 같은 속성 따라가기)과 클래스가 아닌 이름은 거절한다.
- 자식은 환경 변수를 비우고(시크릿이 자식에 남지 않게), stderr · stdout · 로깅은 파일 기술자째 막고, 까닭 코드 · 예외 클래스 이름만 넘긴다.
출처: sop-archivist backend/app/sop/extract/worker.py의 _stop_child · _limit_memory (2026-12-22 복사 후 수정).
"""

import asyncio
import dataclasses
import importlib
import io
import logging
import multiprocessing
import os
import pickle
import sys
import threading
import warnings
from collections.abc import Callable
from dataclasses import dataclass
from multiprocessing.connection import Connection
from multiprocessing.process import BaseProcess
from typing import Literal

from app.word.reader import read_word
from app.word.types import TOO_LARGE, WordLimits, WordRejected, WordTree

WORKER_TIMEOUT_SECONDS = 60  # 시작부터 끝까지 — 넘으면 자식을 죽이고 timeout
WORKER_MEMORY_MIB = 1024  # 리눅스 RLIMIT_AS(가상 메모리) — 넘는 할당은 MemoryError가 된다(맥은 걸지 않는다)
MAX_STRUCTURE_BYTES = 16 * 1024 * 1024  # 구조 피클 크기 — 부모에서 풀면 이 바이트의 약 16배가 메모리를 쓴다(실측, 작은 run이 많을수록 큼)
STRUCTURE_MEMORY_FACTOR = 16  # tests/test_deploy_config.py가 MAX_STRUCTURE_BYTES × 이 값 + 그림 한도 ≤ backend 메모리 절반을 compose 값과 대조한다
EXIT_GRACE_SECONDS = 5  # 결과를 받은 뒤 · terminate 뒤 자식이 스스로 끝나기를 기다리는 시간 — 넘기면 kill
POLL_SECONDS = 0.2  # 답을 기다리며 자식이 살아 있는지 보는 간격
CHILD_ENV_KEEP = ("PATH", "LANG", "LC_ALL", "LC_CTYPE")  # 자식 환경에 남기는 것 — 시크릿(DB · SMTP · 토큰)은 자식에게 필요 없다
DEFAULT_ALLOWED_MODULES = ("app.word.types",)
_MIB = 1024 * 1024
_ALLOWED_BUILTINS = frozenset({"frozenset", "set"})

# 실패 까닭 코드(outcome == "failed")
TIMEOUT = "timeout"
CRASHED = "crashed"  # 결과 없이 죽음(메모리 상한의 abort · OOM kill 포함)
RESULT_TOO_LARGE = "result_too_large"
OUT_OF_MEMORY = "out_of_memory"  # 자식의 MemoryError — RLIMIT_AS에 걸렸다
PARSE_ERROR = "parse_error"  # 그 밖 예외 — 클래스 이름만 error_class에


@dataclass(frozen=True)
class WorkerOutcome:
    """자식 한 번의 결과 — outcome이 판정이다. rejected면 code · what · limit이 WordRejected의 것, failed면 code는 위 까닭 코드,
    ok면 value가 target의 반환값. error_class는 자식에서 난 예외의 클래스 이름(메시지는 문서 글을 담을 수 있어 넘기지 않는다)."""

    outcome: Literal["ok", "rejected", "failed"]
    code: str = ""
    what: str = ""
    limit: int | None = None
    value: object | None = None
    error_class: str | None = None


Target = Callable[[bytes, WordLimits], object]


@dataclass(frozen=True)
class BlobSplitter:
    """결과에서 큰 바이트(그림)를 떼고 다시 붙이는 한 쌍 — 구조 피클을 작게 하고 그림은 따로 보낸다. 두 함수는 모듈 최상위 함수여야 한다."""

    detach: Callable[[object], tuple[object, list[bytes]]]
    attach: Callable[[object, list[bytes]], object]


def detach_tree_images(value: object) -> tuple[object, list[bytes]]:
    if not isinstance(value, WordTree):
        return value, []
    stripped = dataclasses.replace(value, images=tuple(dataclasses.replace(image, data=b"") for image in value.images))
    return stripped, [image.data for image in value.images]


def attach_tree_images(value: object, blobs: list[bytes]) -> object:
    if not isinstance(value, WordTree) or len(blobs) != len(value.images):
        return value
    return dataclasses.replace(
        value, images=tuple(dataclasses.replace(image, data=blob) for image, blob in zip(value.images, blobs, strict=True))
    )


WORD_TREE_SPLITTER = BlobSplitter(detach_tree_images, attach_tree_images)


class _AllowListUnpickler(pickle.Unpickler):
    """허용한 모듈의 클래스(와 집합 몇 개)만 되살린다 — 자식이 보낸 글이라도 임의 호출이 부모에서 일어나지 않게.

    이름은 글자 그대로만 받는다: 프로토콜 4는 "os.system" 같은 점 든 이름을 속성을 따라가며 풀어, 허용한 모듈이 import한 모듈의 함수까지 닿는다.
    """

    def __init__(self, file: io.BytesIO, allowed_modules: tuple[str, ...]) -> None:
        super().__init__(file)
        self._allowed_modules = allowed_modules

    def find_class(self, module: str, name: str) -> object:
        if "." in name:
            raise pickle.UnpicklingError("blocked dotted name")
        if module == "builtins" and name in _ALLOWED_BUILTINS:
            return super().find_class(module, name)
        if module in self._allowed_modules:
            found = getattr(importlib.import_module(module), name, None)
            if isinstance(found, type) and found.__module__ == module:  # 그 모듈이 정의한 클래스만 — 가져다 쓴 함수 · 모듈은 거절
                return found
        raise pickle.UnpicklingError("blocked class")


def _load_restricted(payload: bytes, allowed_modules: tuple[str, ...]) -> object:
    return _AllowListUnpickler(io.BytesIO(payload), allowed_modules).load()


def run_word_worker_sync(
    data: bytes,
    limits: WordLimits | None = None,
    *,
    target: Target = read_word,
    timeout_s: float = WORKER_TIMEOUT_SECONDS,
    memory_mib: int = WORKER_MEMORY_MIB,
    max_structure_bytes: int = MAX_STRUCTURE_BYTES,
    allowed_modules: tuple[str, ...] = DEFAULT_ALLOWED_MODULES,
    splitter: BlobSplitter | None = WORD_TREE_SPLITTER,
    _child_entry: Callable[..., None] | None = None,
) -> WorkerOutcome:
    """자식 하나를 띄워 target(data, limits)를 돌리고 결과를 기다린다(블로킹 — 부모는 스레드에서 부른다). 어떤 길로 끝나든 자식을 남기지 않는다."""
    limits = limits or WordLimits()
    if len(data) > limits.max_file_bytes:
        return WorkerOutcome("rejected", TOO_LARGE, "file", limits.max_file_bytes)
    context = multiprocessing.get_context("spawn")
    result_receiver, result_sender = context.Pipe(duplex=False)
    data_receiver, data_sender = context.Pipe(duplex=False)
    process = context.Process(
        target=_child_entry or _serve_child,
        args=(data_receiver, result_sender, target, limits, memory_mib, max_structure_bytes, splitter),
        daemon=True,
    )
    timed_out = threading.Event()
    timer = threading.Timer(timeout_s, _kill_on_timeout, args=(process, timed_out))
    feeder = threading.Thread(target=_feed_child, args=(data_sender, data), daemon=True)
    try:
        timer.start()  # 시작부터 끝까지 덮는다 — 아래 어느 줄에서 멈춰도 기한에 자식이 죽어 막힌 읽기 · 쓰기가 풀린다
        process.start()
        # 부모 쪽에 남은 자식용 끝을 닫아야 자식이 죽었을 때 받는 쪽이 기다리지 않고 EOFError로, 보내는 쪽이 BrokenPipe로 끝난다
        result_sender.close()
        data_receiver.close()
        feeder.start()
        return _collect_outcome(result_receiver, process, timed_out, limits, max_structure_bytes, allowed_modules, splitter)
    finally:
        timer.cancel()
        data_sender.close()
        result_sender.close()
        result_receiver.close()
        _stop_child(process)
        feeder.join(EXIT_GRACE_SECONDS)


async def run_word_worker(data: bytes, limits: WordLimits | None = None, **options: object) -> WorkerOutcome:
    """run_word_worker_sync를 스레드에서 — 이벤트 루프를 막지 않는다."""
    return await asyncio.to_thread(lambda: run_word_worker_sync(data, limits, **options))  # type: ignore[arg-type]


def _feed_child(connection: Connection, data: bytes) -> None:
    """파일을 자식에게 보낸다 — 자식이 안 읽거나 죽으면 막히지만, 기한에 자식이 kill되면 BrokenPipe로 끝난다."""
    try:
        connection.send_bytes(data)
    except (BrokenPipeError, OSError, ValueError):
        return  # 자식이 먼저 끝났다 — 이유는 결과 쪽에서 본다


def _kill_on_timeout(process: BaseProcess, timed_out: threading.Event) -> None:
    timed_out.set()
    try:
        if process.pid is not None and process.is_alive():
            process.kill()
    except (ValueError, OSError):
        return  # 이미 정리된 자식


def _collect_outcome(
    receiver: Connection,
    process: BaseProcess,
    timed_out: threading.Event,
    limits: WordLimits,
    max_structure_bytes: int,
    allowed_modules: tuple[str, ...],
    splitter: BlobSplitter | None,
) -> WorkerOutcome:
    def failure(code: str) -> WorkerOutcome:
        return WorkerOutcome("failed", TIMEOUT if timed_out.is_set() else code)

    # 첫 메시지(머리)를 기다린다 — 자식이 결과 없이 죽었으면 바로 crashed, 기한이 되면 타이머가 자식을 죽여 timeout
    while not receiver.poll(POLL_SECONDS):
        if timed_out.is_set():
            return failure(TIMEOUT)
        if not process.is_alive() and not receiver.poll(0):
            return failure(CRASHED)
    try:
        # 자식이 먼저 크기를 재어 보내므로 여기 걸리는 것은 어긋난 자식뿐이다 — 상한 + 머리 여유
        header = receiver.recv_bytes(max_structure_bytes + 65536)
        outcome, code, what, limit, error_class, structure_size, blob_sizes = _load_restricted(header, allowed_modules)  # type: ignore[misc]
        if outcome != "ok":
            return WorkerOutcome(outcome, code, what, limit, None, error_class)
        if sum(blob_sizes) > limits.max_image_bytes:
            return WorkerOutcome("failed", RESULT_TOO_LARGE, "images", limits.max_image_bytes)
        structure = receiver.recv_bytes(min(structure_size, max_structure_bytes))
        blobs = [receiver.recv_bytes(size) for size in blob_sizes]
    except (EOFError, OSError):
        # 결과를 보내다 죽거나(메모리 상한 · OOM kill) 기한에 kill됐다 — 잘린 메시지는 OSError다
        return failure(CRASHED)
    except (pickle.UnpicklingError, ValueError, TypeError, AttributeError, ImportError) as error:
        return WorkerOutcome("failed", PARSE_ERROR, error_class=type(error).__name__)  # 되살릴 수 없는 머리 — 글은 싣지 않는다
    try:
        value = _load_restricted(structure, allowed_modules)
        if splitter is not None:
            value = splitter.attach(value, blobs)
    except (pickle.UnpicklingError, EOFError, ValueError, TypeError, AttributeError, ImportError) as error:
        return WorkerOutcome("failed", PARSE_ERROR, error_class=type(error).__name__)
    return WorkerOutcome("ok", value=value)


def _stop_child(process: BaseProcess) -> None:
    """살아 있으면 terminate → 잠시 기다려도 안 끝나면 kill. join까지 해서 좀비 · 고아를 남기지 않는다."""
    if process.pid is None:  # 시작하지 못했다
        return
    if process.is_alive():
        process.terminate()
    process.join(EXIT_GRACE_SECONDS)
    if process.is_alive():
        process.kill()
        process.join()
    process.close()


def _serve_child(
    data_receiver: Connection,
    sender: Connection,
    target: Target,
    limits: WordLimits,
    memory_mib: int,
    max_structure_bytes: int,
    splitter: BlobSplitter | None,
) -> None:
    """자식 프로세스 진입점 — 환경 · 출력을 막고 메모리 상한을 건 뒤 파일을 받아 target을 돌려 결과를 보낸다."""
    _mute_child()
    _limit_memory(memory_mib)
    data = data_receiver.recv_bytes(limits.max_file_bytes)
    data_receiver.close()
    header, structure, blobs = _run_target(target, data, limits, max_structure_bytes, splitter)
    sender.send_bytes(pickle.dumps(header, protocol=pickle.HIGHEST_PROTOCOL))
    if structure is not None:
        sender.send_bytes(structure)
        for blob in blobs:
            sender.send_bytes(blob)
    sender.close()


def _mute_child() -> None:
    """환경 변수를 비우고 출력을 막는다."""
    for name in [name for name in os.environ if name not in CHILD_ENV_KEEP]:
        del os.environ[name]
    # 자식의 stderr는 부모 출력(앱 로그)으로 이어진다 — 읽는 도중 나온 경고 · 트레이스백에 문서 조각이 실릴 수 있어
    # 파일 기술자째 막는다(파이썬 로깅 · 경고 · C 라이브러리 출력 모두). spawn 자식은 따로 뜬 인터프리터라 부모는 그대로다
    devnull = os.open(os.devnull, os.O_WRONLY)
    os.dup2(devnull, 2)
    os.dup2(devnull, 1)
    sys.stderr = sys.stdout = open(os.devnull, "w")  # noqa: SIM115 -- 자식이 끝날 때까지 쓴다
    logging.disable(logging.CRITICAL)
    warnings.simplefilter("ignore")


def _run_target(
    target: Target, data: bytes, limits: WordLimits, max_structure_bytes: int, splitter: BlobSplitter | None
) -> tuple[tuple[object, ...], bytes | None, list[bytes]]:
    def refusal(outcome: str, code: str, what: str = "", limit: int | None = None, error_class: str | None = None) -> tuple[tuple[object, ...], None, list[bytes]]:
        return (outcome, code, what, limit, error_class, 0, []), None, []

    try:
        value = target(data, limits)
        stripped, blobs = splitter.detach(value) if splitter is not None else (value, [])
        structure = pickle.dumps(stripped, protocol=pickle.HIGHEST_PROTOCOL)
    except WordRejected as error:
        return refusal("rejected", error.code, error.what, error.limit)
    except MemoryError:
        return refusal("failed", OUT_OF_MEMORY, error_class="MemoryError")
    except Exception as error:  # noqa: BLE001 -- 자식의 어떤 실패든 parse_error다. 메시지는 문서 글을 담을 수 있어 클래스 이름만 넘긴다
        return refusal("failed", PARSE_ERROR, error_class=type(error).__name__)
    if len(structure) > max_structure_bytes:
        return refusal("failed", RESULT_TOO_LARGE, "structure", max_structure_bytes)
    return ("ok", "", "", None, None, len(structure), [len(blob) for blob in blobs]), structure, blobs


def _limit_memory(memory_mib: int) -> None:
    """리눅스에서 가상 메모리 상한(RLIMIT_AS)을 건다 — 넘는 할당은 MemoryError가 되어 컨테이너 OOM으로 번지지 않는다.

    macOS는 RLIMIT_AS를 강제하지 않고 Windows에는 resource 모듈이 없어 리눅스에서만 건다(서버는 리눅스 컨테이너).
    """
    if not sys.platform.startswith("linux"):
        return
    import resource  # noqa: PLC0415 -- 리눅스에만 있는 모듈

    limit = memory_mib * _MIB
    _, hard = resource.getrlimit(resource.RLIMIT_AS)
    if hard != resource.RLIM_INFINITY:
        limit = min(limit, hard)  # 이미 더 낮은 상한이 있으면 올릴 수 없다(ValueError)
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))
