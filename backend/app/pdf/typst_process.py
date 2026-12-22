"""Typst를 자식 프로세스에서 — 조판이 끝나면 푼 그림의 메모리가 함께 돌아오고, 조판이 죽거나 매달려도 앱은 산다.

Typst는 푼 그림을 최근 조판 여럿까지 쥐고 있다: 화면 캡처 20장씩 든 서로 다른 문서를 앱 안에서 차례로 조판하면 열한 문서에 1.4 GiB가 남아 backend 한도(1G)를 넘었다
(2026-12-23 실측, typst 0.15.2). 자식을 띄우는 값은 조판마다 20 ms쯤이다(맥). 블로킹 — 부르는 쪽이 build.typst_slots 안에서 스레드로 돌린다.
"""

import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from app.pdf import FONT_DIR
from app.pdf.typst_child import DONE

TYPST_TIMEOUT_SECONDS = 60  # 한 번 부름의 기한 — 40만 자 · 314쪽이 0.4초(맥). nginx /api/의 120초보다 짧아야 까닭이 화면까지 간다
TYPST_MEMORY_MIB = 1024  # 자식의 주소 공간(리눅스) — backend 한도(compose 1G)와 같다: 화면 캡처(2 MP) 120장쯤까지. 줄이면 그림 많은 문서가 먼저 거절되고, 늘려도 컨테이너가 먼저 막는다
# 우리 환경(DB · SMTP 시크릿)은 하나도 넘기지 않는다. 앞의 것은 스레드마다 64 MiB씩 잡아 두는 주소 공간 때문에 실제로는 450 MiB만 쓰고도 한도에 걸리던 것을 막고
# (2 MP 그림 60장 → 120장, 2026-12-23 실측), 뒤의 것은 조판 하나가 서버 CPU를 다 쓰지 않게 한다
_CHILD_ENV = {"MALLOC_ARENA_MAX": "2", "RAYON_NUM_THREADS": "2"}
KILLED = "killed"  # 신호로 끝남 — 메모리 한도의 abort나 커널의 OOM kill
CRASHED = "crashed"
TIMEOUT = "timeout"
_CHILD_CODE = "import sys; sys.path.insert(0, sys.argv[1]); from app.pdf.typst_child import main; main()"
_BACKEND_ROOT = str(Path(__file__).resolve().parents[2])


class TypstFailed(RuntimeError):
    """조판하지 못했다 — reason은 Typst 예외의 클래스 이름이거나 위의 까닭. 메시지에 원문 글이 없다."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason

    @property
    def is_too_heavy(self) -> bool:
        return self.reason in (KILLED, "MemoryError")


def compile_pdf(root: Path, name: str, *, timeout_s: float = TYPST_TIMEOUT_SECONDS) -> bytes:
    """root 폴더의 글감 하나 → PDF 바이트. 글감은 root 아래 파일만 읽는다."""
    (reason,) = run_typst(root, [name], keep_output=True, timeout_s=timeout_s)
    if reason is not None:
        raise TypstFailed(reason)
    return (root / f"{name}.pdf").read_bytes()


def run_typst(root: Path, names: Sequence[str], *, keep_output: bool, timeout_s: float = TYPST_TIMEOUT_SECONDS, memory_mib: int = TYPST_MEMORY_MIB) -> list[str | None]:
    """글감마다 None(됨 — keep_output이면 <글감>.pdf를 남긴다) 또는 못 한 까닭. 자식이 한 글감에서 죽으면 나머지는 새 자식이 잇고, 기한이 지나면 남은 것은 모두 timeout."""
    deadline = time.monotonic() + timeout_s
    reasons: list[str | None] = []
    while len(reasons) < len(names):
        answers, ending = _run_child(root, names[len(reasons) :], keep_output, max(deadline - time.monotonic(), 0.0), memory_mib)
        reasons += [None if answer == DONE else answer for answer in answers]
        if ending == TIMEOUT:
            return reasons + [TIMEOUT] * (len(names) - len(reasons))
        if ending is not None and len(reasons) < len(names):
            reasons.append(ending)
    return reasons


def _run_child(root: Path, names: Sequence[str], keep_output: bool, timeout_s: float, memory_mib: int) -> tuple[list[str], str | None]:
    """자식 하나 — 받은 답과, 다 답하지 못하고 끝났으면 그 까닭."""
    command = [sys.executable, "-I", "-B", "-c", _CHILD_CODE, _BACKEND_ROOT, str(root), str(FONT_DIR), "1" if keep_output else "0", str(memory_mib), *names]
    try:
        done = subprocess.run(  # noqa: S603 -- 인자는 우리 인터프리터 · 고정 코드 · 우리가 만든 임시 폴더의 파일 이름뿐이다
            command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=_CHILD_ENV, cwd=root, close_fds=True, timeout=timeout_s, check=False
        )
    except subprocess.TimeoutExpired as exc:
        return _read_answers(exc.stdout, names), TIMEOUT
    answers = _read_answers(done.stdout, names)
    if len(answers) == len(names):
        return answers, None
    return answers, KILLED if done.returncode < 0 else CRASHED


def _read_answers(output: bytes | None, names: Sequence[str]) -> list[str]:
    """끝까지 적힌 줄만 — 예외 이름이 아닌 것이 섞이면(약속 밖) 그 앞까지만 믿는다."""
    answers: list[str] = []
    for line in (output or b"").decode("ascii", "replace").split("\n")[:-1][: len(names)]:
        if not line.isidentifier():
            break
        answers.append(line)
    return answers
