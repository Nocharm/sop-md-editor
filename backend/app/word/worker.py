"""격리 읽기 — 읽기 · 바꾸기를 시간 · 메모리 한도를 건 spawn 자식 프로세스 하나에서 돌린다(계획 D70).

남이 올린 파일이 backend 프로세스를 멈추거나 메모리를 다 쓰지 못하게 한다. 자식 대상은 새 인터프리터가 import할 수 있는 모듈 최상위 함수여야 하고
(W2가 convert_word를 끼운다), 값은 피클로 오가므로 app.word 안의 자료형만 받는다 — 부모는 허용 목록(find_class)으로만 풀어, 자식이 뚫려도
임의 클래스가 부모에서 만들어지지 않는다. 자식의 stderr · 예외 글에 문서 글이 실리지 않게 한다(까닭 코드와 예외 클래스 이름만 넘어온다).
출처: sop-archivist backend/app/sop/extract/worker.py의 _run_child · _stop_child · _serve_child · _limit_memory (2026-12-22 복사 후 수정).
"""

import asyncio
import io
import logging
import multiprocessing
import os
import pickle
import sys
import warnings
from collections.abc import Callable
from dataclasses import dataclass
from multiprocessing.connection import Connection
from multiprocessing.process import BaseProcess
from typing import Literal

from app.word.reader import read_word
from app.word.types import WordLimits, WordRejected

WORKER_TIMEOUT_SECONDS = 60  # 자식이 결과를 내야 하는 시간 — 넘으면 죽이고 timeout
WORKER_MEMORY_MIB = 1024  # 리눅스 RLIMIT_AS(가상 메모리) — 넘는 할당은 MemoryError가 된다(맥은 걸지 않는다)
MAX_RESULT_BYTES = 64 * 1024 * 1024  # 자식이 부모로 보낼 수 있는 결과(피클) 크기 — 부모가 풀 때 메모리가 두 배쯤 든다
EXIT_GRACE_SECONDS = 5  # 결과를 받은 뒤 · terminate 뒤 자식이 스스로 끝나기를 기다리는 시간 — 넘기면 kill
_MIB = 1024 * 1024
_ALLOWED_MODULE_PREFIX = "app.word."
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


def run_word_worker_sync(
    data: bytes,
    limits: WordLimits | None = None,
    *,
    target: Target = read_word,
    timeout_s: float = WORKER_TIMEOUT_SECONDS,
    memory_mib: int = WORKER_MEMORY_MIB,
    max_result_bytes: int = MAX_RESULT_BYTES,
) -> WorkerOutcome:
    """자식 하나를 띄워 target(data, limits)를 돌리고 결과를 기다린다(블로킹 — 부모는 스레드에서 부른다). 어떤 길로 끝나든 자식을 남기지 않는다."""
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(
        target=_serve_child,
        args=(sender, target, data, limits or WordLimits(), memory_mib, max_result_bytes),
        daemon=True,
    )
    try:
        process.start()
        # 부모 쪽 송신 끝을 닫아야 자식이 결과 없이 죽었을 때 받는 쪽이 기다리지 않고 EOFError로 끝난다
        sender.close()
        if not receiver.poll(timeout_s):
            return WorkerOutcome("failed", TIMEOUT)
        try:
            # 자식이 먼저 크기를 재어 보내므로 여기 걸리는 것은 어긋난 자식뿐이다 — 상한 + 틀 여유
            payload = receiver.recv_bytes(max_result_bytes + 4096)
        # 결과 없이 죽으면 EOFError, 결과를 보내다 죽으면(메모리 상한 · OOM kill) 메시지가 잘려 OSError다
        except (EOFError, OSError):
            return WorkerOutcome("failed", CRASHED)
        return _decode_outcome(payload)
    finally:
        sender.close()
        receiver.close()
        _stop_child(process)


async def run_word_worker(data: bytes, limits: WordLimits | None = None, **options: object) -> WorkerOutcome:
    """run_word_worker_sync를 스레드에서 — 이벤트 루프를 막지 않는다."""
    return await asyncio.to_thread(lambda: run_word_worker_sync(data, limits, **options))  # type: ignore[arg-type]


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


class _AllowListUnpickler(pickle.Unpickler):
    """app.word 안의 클래스(와 집합 몇 개)만 되살린다 — 자식이 보낸 글이라도 임의 호출이 부모에서 일어나지 않게."""

    def find_class(self, module: str, name: str) -> object:
        if module.startswith(_ALLOWED_MODULE_PREFIX) or (module == "builtins" and name in _ALLOWED_BUILTINS):
            return super().find_class(module, name)
        raise pickle.UnpicklingError(f"blocked {module}.{name}")


def _load_restricted(payload: bytes) -> object:
    return _AllowListUnpickler(io.BytesIO(payload)).load()


def _decode_outcome(payload: bytes) -> WorkerOutcome:
    try:
        outcome, code, what, limit, error_class, value_bytes = _load_restricted(payload)  # type: ignore[misc]
        value = _load_restricted(value_bytes) if value_bytes is not None else None  # type: ignore[arg-type]
    except (pickle.UnpicklingError, EOFError, ValueError, TypeError, AttributeError, ImportError) as error:
        # 되살릴 수 없는 결과 — 글은 싣지 않고 클래스 이름만
        return WorkerOutcome("failed", PARSE_ERROR, error_class=type(error).__name__)
    return WorkerOutcome(outcome, code, what, limit, value, error_class)


def _serve_child(
    sender: Connection, target: Target, data: bytes, limits: WordLimits, memory_mib: int, max_result_bytes: int
) -> None:
    """자식 프로세스 진입점 — 출력을 막고 메모리 상한을 건 뒤 target을 돌려 결과를 보낸다."""
    # 자식의 stderr는 부모 출력(앱 로그)으로 이어진다 — 읽는 도중 나온 경고 · 트레이스백에 문서 조각이 실릴 수 있어
    # 파일 기술자째 막는다(파이썬 로깅 · 경고 · C 라이브러리 출력 모두). spawn 자식은 따로 뜬 인터프리터라 부모는 그대로다
    devnull = os.open(os.devnull, os.O_WRONLY)
    os.dup2(devnull, 2)
    os.dup2(devnull, 1)
    sys.stderr = sys.stdout = open(os.devnull, "w")  # noqa: SIM115 -- 자식이 끝날 때까지 쓴다
    logging.disable(logging.CRITICAL)
    warnings.simplefilter("ignore")
    _limit_memory(memory_mib)
    outcome, code, what, limit, error_class, value_bytes = _run_target(target, data, limits, max_result_bytes)
    sender.send_bytes(pickle.dumps((outcome, code, what, limit, error_class, value_bytes), protocol=pickle.HIGHEST_PROTOCOL))
    sender.close()


def _run_target(
    target: Target, data: bytes, limits: WordLimits, max_result_bytes: int
) -> tuple[str, str, str, int | None, str | None, bytes | None]:
    try:
        value = target(data, limits)
        value_bytes = pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL)
    except WordRejected as error:
        return "rejected", error.code, error.what, error.limit, None, None
    except MemoryError:
        return "failed", OUT_OF_MEMORY, "", None, "MemoryError", None
    except Exception as error:  # noqa: BLE001 -- 자식의 어떤 실패든 parse_error다. 메시지는 문서 글을 담을 수 있어 클래스 이름만 넘긴다
        return "failed", PARSE_ERROR, "", None, type(error).__name__, None
    if len(value_bytes) > max_result_bytes:
        return "failed", RESULT_TOO_LARGE, "", max_result_bytes, None, None
    return "ok", "", "", None, None, value_bytes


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
