"""자식 프로세스 시험 대상 — 새 인터프리터가 `tests.word.worker_targets`를 import해 부른다(합성 글만 쓴다). 서명은 convert_word와 같다."""

import os
import subprocess
import sys
import time
from typing import NoReturn

from app.word.draft import ImportDraft
from app.word.types import WordLimits, WordRejected

SECRET = "Synthetic secret sentence from the document"
TARGET = "tests.word.worker_targets"


def tiny_draft(text: str = "x") -> ImportDraft:
    return ImportDraft(layout="ko_only", sources=(), meta=(), report=(), images=(), icons=(), counts=(("n", len(text)),))


def echo_name(data: bytes, limits: WordLimits, *, file_name: str = "", lang: str | None = None, icons: dict[str, str] | None = None) -> ImportDraft:
    """파일 이름 · 언어 · 아이콘 · 바이트 수가 한글 그대로 건너왔는지 보인다."""
    return ImportDraft(layout="ko_only", sources=(), meta=(), report=(), images=(), icons=(), counts=((f"{file_name}|{lang}|{sorted(icons or {})}|{len(data)}", 1),))


def sleep_forever(data: bytes, limits: WordLimits, **_rest: object) -> NoReturn:
    while True:
        time.sleep(60)


def exit_hard(data: bytes, limits: WordLimits, **_rest: object) -> NoReturn:
    os._exit(3)


def raise_with_text(data: bytes, limits: WordLimits, **_rest: object) -> NoReturn:
    """메시지에 문서 글이 든 예외 — 부모에는 클래스 이름만 넘어와야 한다."""
    raise ValueError(SECRET)


def chatter_then_raise(data: bytes, limits: WordLimits, **_rest: object) -> NoReturn:
    """stdout · stderr · 파이썬 로깅에 문서 글을 쏟고 죽는다 — 어느 것도 부모 출력에 나오면 안 된다."""
    import logging

    print(SECRET, file=sys.stderr)
    print(SECRET)
    os.write(2, SECRET.encode())  # 파이썬 밖(C 라이브러리)의 출력과 같은 길
    logging.getLogger("x").critical(SECRET)
    raise RuntimeError(SECRET)


def reject_too_large(data: bytes, limits: WordLimits, **_rest: object) -> NoReturn:
    raise WordRejected("too_large", "file", 123)


def allocate_a_lot(data: bytes, limits: WordLimits, **_rest: object) -> NoReturn:
    """리눅스 RLIMIT_AS 시험 — 상한보다 큰 덩어리를 잡는다."""
    len(bytearray(2 * 1024 * 1024 * 1024))
    raise AssertionError("not reached")


def dump_environment(data: bytes, limits: WordLimits, **_rest: object) -> ImportDraft:
    """data가 가리키는 파일에 자식이 본 환경을 적는다 — 리눅스에서는 처음 환경(/proc/self/environ)까지."""
    names = sorted(os.environ)
    lines = ["os.environ=" + ",".join(names)]
    if sys.platform.startswith("linux"):
        with open("/proc/self/environ", "rb") as handle:
            lines.append("proc=" + handle.read().replace(b"\0", b"\n").decode("utf-8", "replace"))
    lines.append(f"cwd={os.getcwd()} path0={sys.path[0]} flags={sys.flags.isolated}")
    with open(data.decode(), "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines))
    return tiny_draft()


def write_pid_and_spawn_grandchild(data: bytes, limits: WordLimits, **_rest: object) -> NoReturn:
    """자식과 손자(오래 사는 sleep)의 pid를 data가 가리키는 파일에 적고 멈춘다."""
    grandchild = subprocess.Popen(["sleep", "300"])  # noqa: S603, S607 -- 시험용
    with open(data.decode(), "w", encoding="utf-8") as handle:
        handle.write(f"{os.getpid()} {grandchild.pid}")
    while True:
        time.sleep(60)
