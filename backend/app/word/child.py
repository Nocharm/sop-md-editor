"""격리 자식 프로세스의 본체 — 부모가 `python -I -B`로 띄워 stdin으로 요청을 받고 stdout으로 답한다(5단계 W1b).

요청: 고정 머리 + 설정 JSON + 파일 바이트. 답: 고정 머리 + 머리 JSON(초안의 글 · 보고 · 수, 보기용 사본의 크기, 또는 거절 · 실패의 까닭 코드) + 덩이들(그림 · 사본). 피클을 쓰지 않는다(wire.py).
부르는 함수는 둘이다 — `convert_word`(초안)와 `build_view_copy`(보기용 사본). 부모가 다른 대상을 주는 길은 worker의 시험용 인자뿐이다. 자식은 환경 변수가 이미 비워져 뜨고, 출력은 파일 기술자째 막는다
(읽는 도중 나온 경고 · 트레이스백에 문서 조각이 앱 로그로 새지 않게 — 답은 따로 복제해 둔 기술자로만 나간다). 컨테이너 메모리가 모자라면 앱보다 먼저 끝난다.
"""

import importlib
import json
import logging
import os
import sys
import warnings
from dataclasses import fields

from app.word import wire
from app.word.types import WordLimits, WordRejected

DEFAULT_TARGET = ("app.word.convert", "convert_word")
VIEW_TARGET = ("app.word.view_copy", "build_view_copy")
_MIB = 1024 * 1024
_OUT_OF_MEMORY = "out_of_memory"
_PARSE_ERROR = "parse_error"
_RESULT_TOO_LARGE = "result_too_large"


def main() -> None:
    """요청을 읽어 바꾸고 답을 쓴 뒤 끝낸다 — 어떤 실패든 까닭 코드로 답한다(예외 글은 싣지 않는다)."""
    out_fd = os.dup(1)  # 답은 이 기술자로만 — 아래에서 1 · 2를 막는다
    _silence()
    _volunteer_for_oom_kill()
    reply = _Reply(out_fd)
    try:
        config, data = _read_request(0)
        _limit_memory(config["memory_mib"])
        _limit_process()
        limits = _read_limits(config["limits"])
        if len(data) > limits.max_file_bytes:
            reply.refuse(wire.STATUS_REJECTED, "too_large", "file", limits.max_file_bytes)
        else:
            _run(config, limits, data, reply)
    except WordRejected as error:
        reply.refuse(wire.STATUS_REJECTED, error.code, error.what, error.limit)
    except MemoryError:
        reply.refuse(wire.STATUS_FAILED, _OUT_OF_MEMORY, error_class="MemoryError")
    except Exception as error:  # noqa: BLE001 -- 자식의 어떤 실패든 parse_error다. 메시지는 문서 글을 담을 수 있어 클래스 이름만 넘긴다
        reply.refuse(wire.STATUS_FAILED, _PARSE_ERROR, error_class=type(error).__name__)
    os._exit(0)  # 남은 스레드 · atexit이 끝을 늦추지 않게


def _run(config: dict[str, object], limits: WordLimits, data: bytes, reply: "_Reply") -> None:
    module_name, function_name = config["target"]  # type: ignore[misc]
    target = getattr(importlib.import_module(module_name), function_name)
    if config["reply"] == wire.REPLY_VIEW:
        view = target(data, limits, is_plain=config["is_plain"] is True)
        max_view = wire.get_max_view_bytes(limits)
        if len(view) > max_view:
            reply.refuse(wire.STATUS_FAILED, _RESULT_TOO_LARGE, "view", max_view)
        else:
            reply.send(wire.STATUS_OK, wire.encode_view(view), [view])
        return
    draft = target(data, limits, file_name=config["file_name"], layout=config["layout"], icons=config["icons"], steps=config["steps"])
    meta, blobs = wire.encode_draft(draft)
    max_meta = int(config["max_meta_bytes"])  # type: ignore[call-overload]
    if len(meta) > max_meta:
        reply.refuse(wire.STATUS_FAILED, _RESULT_TOO_LARGE, "meta", max_meta)
    elif sum(len(blob) for blob in blobs) > limits.max_image_bytes:
        reply.refuse(wire.STATUS_FAILED, _RESULT_TOO_LARGE, "images", limits.max_image_bytes)
    else:
        reply.send(wire.STATUS_OK, meta, blobs)


class _Reply:
    def __init__(self, fd: int) -> None:
        self._fd = fd

    def refuse(self, status: int, code: str, what: str = "", limit: int | None = None, error_class: str | None = None) -> None:
        body = {"code": code, "what": what, "limit": limit, "error_class": error_class}
        self.send(status, json.dumps(body, ensure_ascii=True).encode("ascii"), [])

    def send(self, status: int, meta: bytes, blobs: list[bytes]) -> None:
        _write_all(self._fd, wire.RESPONSE_HEAD.pack(wire.RESPONSE_MAGIC, status, len(meta), len(blobs)))
        _write_all(self._fd, meta)
        for blob in blobs:
            _write_all(self._fd, blob)


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view[: 1 << 20]) :]


def _read_exact(fd: int, size: int) -> bytes:
    chunks = []
    while size > 0:
        chunk = os.read(fd, min(size, 1 << 20))
        if not chunk:
            raise EOFError("request cut short")
        chunks.append(chunk)
        size -= len(chunk)
    return b"".join(chunks)


def _read_request(fd: int) -> tuple[dict[str, object], bytes]:
    magic, config_size, data_size = wire.REQUEST_HEAD.unpack(_read_exact(fd, wire.REQUEST_HEAD.size))
    if magic != wire.REQUEST_MAGIC or config_size > wire.MAX_CONFIG_BYTES:
        raise ValueError("bad request head")
    config = json.loads(_read_exact(fd, config_size))
    if not isinstance(config, dict):
        raise ValueError("bad request config")
    return config, _read_exact(fd, data_size)


def _read_limits(values: object) -> WordLimits:
    names = {field.name for field in fields(WordLimits)}
    if not isinstance(values, dict) or set(values) != names or not all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in values.values()):
        raise ValueError("bad limits")
    return WordLimits(**values)


def _silence() -> None:
    """stdout · stderr · 로깅 · 경고를 막는다 — 파이썬 밖(C 라이브러리)의 출력도 기술자째."""
    devnull = os.open(os.devnull, os.O_WRONLY)
    os.dup2(devnull, 1)
    os.dup2(devnull, 2)
    sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115 -- 자식이 끝날 때까지 쓴다
    logging.disable(logging.CRITICAL)
    warnings.simplefilter("ignore")


def _volunteer_for_oom_kill() -> None:
    """컨테이너 메모리가 모자라면 커널이 앱이 아니라 이 자식을 고르게 한다(리눅스)."""
    if not sys.platform.startswith("linux"):
        return
    try:
        with open("/proc/self/oom_score_adj", "w", encoding="ascii") as score:
            score.write("1000")
    except OSError:  # /proc을 막은 컨테이너 — 읽기는 그대로 할 수 있다
        return


def _limit_memory(memory_mib: object) -> None:
    """리눅스에서 가상 메모리 상한(RLIMIT_AS)을 건다 — 넘는 할당은 MemoryError가 되어 컨테이너 OOM으로 번지지 않는다.

    macOS는 RLIMIT_AS를 강제하지 않고 Windows에는 resource 모듈이 없어 리눅스에서만 건다(서버는 리눅스 컨테이너).
    """
    if not sys.platform.startswith("linux") or not isinstance(memory_mib, int) or memory_mib <= 0:
        return
    import resource  # noqa: PLC0415 -- 리눅스에만 있는 모듈

    limit = memory_mib * _MIB
    _, hard = resource.getrlimit(resource.RLIMIT_AS)
    if hard != resource.RLIM_INFINITY:
        limit = min(limit, hard)  # 이미 더 낮은 상한이 있으면 올릴 수 없다(ValueError)
    resource.setrlimit(resource.RLIMIT_AS, (limit, limit))


def _limit_process() -> None:
    """요청을 다 읽은 뒤 새 프로세스 · 파일 쓰기를 막는다(리눅스) — 자식이 부모와 같은 사용자라 뚫리면 `/proc/<pid>/environ`을 읽거나 파일을 쓸 수 있다.
    RLIMIT_NPROC 0은 fork · 스레드를 막고, RLIMIT_FSIZE 0은 일반 파일 쓰기를 막는다(파이프 쓰기는 그대로 — 답은 파이프로 나간다).
    SIGXFSZ는 무시해 쓰기 시도가 조용한 종료가 아니라 OSError로 보이게 한다. 한도는 하향만 한다(hard도 0)."""
    if not sys.platform.startswith("linux"):
        return
    import resource  # noqa: PLC0415 -- 리눅스에만 있는 모듈
    import signal  # noqa: PLC0415

    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    resource.setrlimit(resource.RLIMIT_NPROC, (0, 0))
