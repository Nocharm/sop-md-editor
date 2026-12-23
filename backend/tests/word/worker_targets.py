"""자식 프로세스 시험 대상 — 새 인터프리터가 `tests.word.worker_targets`를 import해 부른다(합성 글만 쓴다). 서명은 convert_word와 같다."""

import os
import subprocess
import sys
import time
from typing import NoReturn

from app.word.draft import DraftField, DraftSource, ImportDraft
from app.word.types import WordLimits, WordRejected

SECRET = "Synthetic secret sentence from the document"
TARGET = "tests.word.worker_targets"


def tiny_draft(text: str = "x") -> ImportDraft:
    return ImportDraft(layout="ko_only", layout_origin="read", sources=(), meta=(), report=(), images=(), icons=(), counts=(("n", len(text)),))


def echo_name(
    data: bytes, limits: WordLimits, *, file_name: str = "", layout: str | None = None, icons: dict[str, str] | None = None, steps: dict[str, str] | None = None
) -> ImportDraft:
    """파일 이름 · 배치 · 아이콘 · 종류마다의 번호 규칙 · 바이트 수가 한글 그대로 건너왔는지 보인다."""
    return ImportDraft(layout="ko_only", layout_origin="read", sources=(), meta=(), report=(), images=(), icons=(), counts=((f"{file_name}|{layout}|{sorted(icons or {})}|{steps}|{len(data)}", 1),))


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
    """자식이 본 환경을 원문 글로 돌려준다(리눅스에서는 처음 환경 /proc/self/environ까지) — 자식은 파일을 쓸 수 없다."""
    names = sorted(os.environ)
    lines = ["os.environ=" + ",".join(names)]
    if sys.platform.startswith("linux"):
        with open("/proc/self/environ", "rb") as handle:
            lines.append("proc=" + handle.read().replace(b"\0", b"\n").decode("utf-8", "replace"))
    lines.append(f"cwd={os.getcwd()} path0={sys.path[0]} flags={sys.flags.isolated}")
    return ImportDraft(layout="ko_only", layout_origin="read", sources=(DraftSource("ko", "\n".join(lines), ()),), meta=(), report=(), images=(), icons=(), counts=())


def read_oom_score(data: bytes, limits: WordLimits, **_rest: object) -> ImportDraft:
    """커널이 메모리가 모자랄 때 이 자식을 고를 정도(-1000 ~ 1000) — 리눅스만."""
    with open("/proc/self/oom_score_adj", encoding="ascii") as handle:
        return tiny_draft("x" * int(handle.read()))


def try_forbidden_things(data: bytes, limits: WordLimits, **_rest: object) -> ImportDraft:
    """리눅스에서 요청을 읽은 뒤의 자식이 새 프로세스를 만들거나 파일에 쓸 수 있는지 — 결과를 counts에 적는다(1 = 막힘)."""
    results = {}
    try:
        subprocess.Popen(["true"]).wait()  # noqa: S603, S607 -- 시험용
        results["fork_blocked"] = 0
    except OSError:
        results["fork_blocked"] = 1
    try:
        with open("/tmp/smde-word-fsize-test", "wb") as handle:  # noqa: S108 -- 시험용
            handle.write(b"x")
            handle.flush()
        results["write_blocked"] = 0
    except OSError:
        results["write_blocked"] = 1
    return ImportDraft(layout="ko_only", layout_origin="read", sources=(), meta=(), report=(), images=(), icons=(), counts=tuple(sorted(results.items())))


def view_too_big(data: bytes, limits: WordLimits, **_rest: object) -> bytes:
    """한도(파일 한도의 두 배)를 1바이트 넘는 사본."""
    return bytes(2 * limits.max_file_bytes + 1)


def long_title(data: bytes, limits: WordLimits, **_rest: object) -> ImportDraft:
    """제목이 2,000자를 훨씬 넘는 문서 — 문서 전체가 parse_error가 되면 안 된다."""
    return ImportDraft(layout="ko_only", layout_origin="read", sources=(), meta=(DraftField("title", "긴 제목 " * 5000, "line", "ko"),), report=(), images=(), icons=(), counts=())
