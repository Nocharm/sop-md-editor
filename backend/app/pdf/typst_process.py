"""Typst를 자식 프로세스에서 — 조판이 끝나면 푼 그림의 메모리가 함께 돌아오고, 조판이 죽거나 매달려도 앱은 산다.

Typst는 푼 그림을 최근 조판 여럿까지 쥐고 있다: 화면 캡처 20장씩 든 서로 다른 문서를 앱 안에서 차례로 조판하면 열한 문서에 1.4 GiB가 남아 backend 한도(1G)를 넘었다
(2026-12-23 실측, typst 0.15.2). 자식을 띄우는 값은 조판마다 25 ms쯤이다(맥). 블로킹 — 부르는 쪽이 build.typst_slots 안에서 스레드로 돌린다.
**자식은 올린 그림을 푸는 프로세스라 믿지 않는다**: 답은 한도까지만 받고, 남긴 파일은 보통 파일인지와 크기를 보고 읽으며, 끝나면 묶음째 죽인다(app/word/worker.py와 같은 경계).
"""

import math
import os
import select
import signal
import stat
import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from app.pdf import FONT_DIR
from app.pdf.typst_child import DONE

TYPST_TIMEOUT_SECONDS = 60  # 한 번 부름의 기한 — 40만 자 · 314쪽이 0.4초(맥). nginx /api/의 120초보다 짧아야 까닭이 화면까지 간다
TYPST_MEMORY_MIB = 1024  # 자식의 주소 공간(리눅스) — backend 한도(compose 1G)와 같다: 화면 캡처(2 MP) 120장쯤까지. 줄이면 그림 많은 문서가 먼저 거절되고, 늘려도 컨테이너가 먼저 막는다
MAX_PDF_MIB = 256  # 자식이 쓸 수 있는 PDF 하나 — 앱이 통째로 읽어 보관본 행에 넣는다. 사진 많은 문서도 수십 MiB다
_MAX_ANSWER_BYTES = 64 * 1024  # 답 전체 — 글감마다 짧은 한 줄이다. 넘으면 약속 밖의 자식이다
_EXIT_GRACE_SECONDS = 5  # 답을 덜 하고 입을 닫은 자식이 끝나기를 기다리는 시간
# 우리 환경(DB · SMTP 시크릿)은 하나도 넘기지 않는다. 앞의 것은 스레드마다 64 MiB씩 잡아 두는 주소 공간 때문에 실제로는 450 MiB만 쓰고도 한도에 걸리던 것을 막고
# (2 MP 그림 60장 → 120장, 2026-12-23 실측), 뒤의 것은 조판 하나가 서버 CPU를 다 쓰지 않게 한다
_CHILD_ENV = {"MALLOC_ARENA_MAX": "2", "RAYON_NUM_THREADS": "2"}
KILLED = "killed"  # 신호로 끝남 — 메모리 한도의 abort나 커널의 OOM kill
CRASHED = "crashed"
TIMEOUT = "timeout"
_CLOSED = "closed"  # 답을 덜 하고 입을 닫음 — 왜 끝났는지는 종료 상태가 말한다
_CHILD_CODE = "import sys; sys.path.insert(0, sys.argv[1]); from app.pdf.typst_child import main; main()"
_BACKEND_ROOT = str(Path(__file__).resolve().parents[2])


class TypstFailed(RuntimeError):
    """조판하지 못했다 — reason은 Typst 예외의 클래스 이름이거나 위의 까닭. 메시지에 원문 글이 없다."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason

    @property
    def is_too_heavy(self) -> bool:
        return is_too_heavy(self.reason)


def is_too_heavy(reason: str) -> bool:
    return reason in (KILLED, "MemoryError")


def compile_pdf(root: Path, name: str, *, timeout_s: float = TYPST_TIMEOUT_SECONDS) -> bytes:
    """root 폴더의 글감 하나 → PDF 바이트. 글감은 root 아래 파일만 읽는다."""
    (reason,) = run_typst(root, [name], keep_output=True, timeout_s=timeout_s)
    if reason is not None:
        raise TypstFailed(reason)
    return _read_pdf(root / f"{name}.pdf")


def run_typst(root: Path, names: Sequence[str], *, keep_output: bool, timeout_s: float = TYPST_TIMEOUT_SECONDS, memory_mib: int = TYPST_MEMORY_MIB) -> list[str | None]:
    """글감마다 None(됨 — keep_output이면 <글감>.pdf를 남긴다) 또는 못 한 까닭. 자식이 한 글감에서 죽으면 나머지는 새 자식이 잇고, 기한이 지나면 남은 것은 모두 timeout."""
    deadline = time.monotonic() + timeout_s
    reasons: list[str | None] = []
    while len(reasons) < len(names):
        answers, ending = _run_child(root, names[len(reasons) :], keep_output, deadline, memory_mib)
        reasons += [None if answer == DONE else answer for answer in answers]
        if ending == TIMEOUT:
            return reasons + [TIMEOUT] * (len(names) - len(reasons))
        if ending is not None:
            reasons.append(ending)
    return reasons


def _run_child(root: Path, names: Sequence[str], keep_output: bool, deadline: float, memory_mib: int) -> tuple[list[str], str | None]:
    """자식 하나 — 받은 답과, 다 답하지 못하고 끝났으면 그 까닭."""
    seconds = max(math.ceil(deadline - time.monotonic()), 0) + _EXIT_GRACE_SECONDS
    command = [
        sys.executable, "-I", "-B", "-c", _CHILD_CODE, _BACKEND_ROOT,
        str(root), str(FONT_DIR), "1" if keep_output else "0", str(seconds), str(memory_mib), str(MAX_PDF_MIB), *names,
    ]
    process = subprocess.Popen(  # noqa: S603 -- 인자는 우리 인터프리터 · 고정 코드 · 우리가 만든 임시 폴더의 파일 이름뿐이다
        command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=_CHILD_ENV, cwd=root, start_new_session=True, close_fds=True, bufsize=0
    )
    try:
        answers, ending = _receive_answers(process, names, deadline)
        if ending == _CLOSED:
            try:
                ending = KILLED if process.wait(timeout=_EXIT_GRACE_SECONDS) < 0 else CRASHED
            except subprocess.TimeoutExpired:
                ending = CRASHED
        return answers, ending
    finally:
        _stop_group(process)


def _receive_answers(process: subprocess.Popen[bytes], names: Sequence[str], deadline: float) -> tuple[list[str], str | None]:
    """글감 수만큼의 줄을 받는다 — 다 받으면 자식이 끝나기를(손자가 파이프를 놓기를) 기다리지 않는다. 예외 이름이 아닌 줄이나 한도를 넘는 답은 약속 밖이라 CRASHED."""
    assert process.stdout is not None  # noqa: S101 -- PIPE로 띄웠다
    fd = process.stdout.fileno()
    poller = select.poll()  # select()는 기술자 번호가 1024를 넘으면 ValueError다
    poller.register(fd, select.POLLIN)
    answers: list[str] = []
    rest = b""
    received = 0
    while len(answers) < len(names):
        left = deadline - time.monotonic()
        if left <= 0:
            return answers, TIMEOUT
        if not poller.poll(math.ceil(left * 1000)):
            continue
        chunk = os.read(fd, 4096)
        received += len(chunk)
        if not chunk:
            return answers, _CLOSED
        if received > _MAX_ANSWER_BYTES:
            return answers, CRASHED
        *lines, rest = (rest + chunk).split(b"\n")
        for line in lines[: len(names) - len(answers)]:
            answer = line.decode("ascii", "replace")
            if not answer.isidentifier():
                return answers, CRASHED
            answers.append(answer)
    return answers, None


def _stop_group(process: subprocess.Popen[bytes]) -> None:
    """묶음째 죽이고 거둔다 — 어떤 길로 끝나든(성공 포함) 손자가 남지 않게."""
    try:
        os.killpg(process.pid, signal.SIGKILL)  # start_new_session이라 묶음 번호 = 자식 pid
    except (ProcessLookupError, PermissionError):
        pass  # 묶음이 이미 비었다(맥은 거두지 않은 자식만 남은 묶음에 EPERM)
    process.wait()
    if process.stdout is not None:
        process.stdout.close()


def _read_pdf(path: Path) -> bytes:
    """자식이 남긴 파일 — 링크 · 파이프 · 너무 큰 파일이면 앱이 매달리거나 메모리를 잃는다."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        raise TypstFailed(CRASHED) from None
    with os.fdopen(fd, "rb") as output:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_PDF_MIB * 1024 * 1024:
            raise TypstFailed(CRASHED)
        return output.read(info.st_size)
