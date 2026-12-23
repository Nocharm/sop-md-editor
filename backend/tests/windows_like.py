"""윈도우를 흉내 낸 파이썬 — tests/test_windows.py가 `python -m tests.windows_like <폴더>`로 따로 띄워, 앱이 윈도우 개발 PC에서 하는 일(기동 · 그림 검사 · PDF · Word 읽기)을 자식까지 끝까지 돌리고 결과를 JSON 한 줄로 찍는다.

우리 코드가 들이는 표준 모듈만 윈도우의 것처럼 바꾼다: 윈도우에 없는 이름은 없고 os.name은 nt, sys.platform은 win32다. 표준 라이브러리와 남의 패키지는 제 것을 그대로 쓴다(맥의 shutil은
os.O_NONBLOCK 없이 폴더를 못 지운다). 윈도우에서만 다른 것도 흉내 낸다 — stdout의 줄 끝(\\r\\n) · 한국어 윈도우의 로케일(cp949) · SYSTEMROOT 없이는 뜨지 못하는 자식.
진짜 윈도우에서는 아무것도 바꾸지 않는다: 그때는 이 일이 곧 확인이다.
"""

import builtins
import importlib
import json
import locale
import os
import re
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from types import ModuleType

# 윈도우의 파이썬 3.11에 없는 것 — typeshed의 `if sys.platform != "win32"`에서 뽑았다(2026-12-23). 묶음은 윈도우에 있는 것을 빼는 꼴로 적어 여기 없는 새 이름도 걸린다
POSIX_MODULES = {"crypt", "curses", "fcntl", "grp", "nis", "posix", "pty", "pwd", "readline", "resource", "spwd", "syslog", "termios", "tty"}
POSIX_NAMES = {
    "os": (
        r"O_(?!(?:RDONLY|WRONLY|RDWR|APPEND|CREAT|EXCL|TRUNC|BINARY|TEXT|NOINHERIT|RANDOM|SEQUENTIAL|SHORT_LIVED|TEMPORARY)$)\w+|W(?!_)[A-Z]+|EX_(?!OK$)\w+"
        r"|(?:SCHED|RTLD|PRIO|POSIX)_\w+|F_U?LOCK|F_TLOCK|F_TEST|SEEK_(?:DATA|HOLE)|P_(?:ALL|PID|PGID|PIDFD)|(?:posix|sched)_\w+|eventfd\w*|fork(?:pty)?|killpg|nice|wait(?:3|4|id)?|uname"
        r"|[gs]et(?:e|re|res)?[ug]id|[gs]et(?:pgid|pgrp|sid|groups|priority|xattr|_?blocking)|getgrouplist|initgroups|getloadavg|getrandom|(?:list|remove)xattr|[lf]?ch(?:own|flags)|[lf]chmod|chroot|fchdir"
        r"|mkfifo|mknod|makedev|major|minor|f?statvfs|f?pathconf\w*|sysconf\w*|confstr\w*|sync|fdatasync|openpty|login_tty|ttyname|ctermid|tc[gs]etpgrp|p(?:read|write)v?|readv|writev|sendfile|splice"
        r"|copy_file_range|lockf|pipe2|pidfd_open|memfd_create|register_at_fork|spawnv?l?pe?|fwalk|environb|getenvb"
    ),
    "signal": (
        r"SIG(?!(?:ABRT|FPE|ILL|INT|SEGV|TERM|BREAK|_DFL|_IGN)$)\w+|ITIMER_\w+|ItimerError|alarm|pause|[gs]etitimer|siginterrupt|pthread_\w+|sigpending|sigwait\w*|sigtimedwait|pidfd_send_signal"
    ),
    "select": r"(?!(?:select|error)$)[A-Za-z]\w+",
    "socket": r"AF_UNIX|SO_REUSEPORT|MSG_(?:DONTWAIT|NOSIGNAL)|SOCK_(?:NONBLOCK|CLOEXEC)|SCM_\w+|CMSG_\w+|(?:send|recv)_fds|sethostname",
    "time": r"tzset|clock_\w+|CLOCK_\w+|pthread_getcpuclockid",
    "asyncio": r"start_unix_server|open_unix_connection",
}
OUR_PACKAGES = ("app.", "scripts.", "tests.word.")
_CHILD_PRELUDE = "import sys; sys.path.insert(0, sys.argv[1]); from tests.windows_like import become_windows; become_windows(); "


def is_posix_name(module: str, name: str) -> bool:
    return module in POSIX_NAMES and re.fullmatch(POSIX_NAMES[module], name) is not None


def become_windows() -> None:
    """이 뒤에 들이는 우리 모듈과, 우리가 띄우는 파이썬 자식을 윈도우에 있는 것처럼 만든다."""
    if os.name == "nt":
        return
    seen = {name: _build_windows_module(name) for name in POSIX_NAMES}
    seen["os"].name = "nt"  # type: ignore[attr-defined]
    seen["sys"] = _build_windows_module("sys")
    seen["sys"].platform = "win32"  # type: ignore[attr-defined]
    import_module = builtins.__import__

    def import_as_on_windows(name: str, globals: Mapping[str, object] | None = None, *rest: object, **options: object) -> ModuleType:
        if str((globals or {}).get("__name__")).startswith(OUR_PACKAGES):
            if name.split(".")[0] in POSIX_MODULES:
                raise ModuleNotFoundError(f"No module named {name!r}", name=name)
            if name in seen:
                return seen[name]
        return import_module(name, globals, *rest, **options)  # type: ignore[arg-type]

    builtins.__import__ = import_as_on_windows
    subprocess.Popen = _WindowsPopen  # type: ignore[misc]
    sys.stdout.reconfigure(newline="\r\n")  # type: ignore[union-attr]
    try:
        locale.setlocale(locale.LC_ALL, "ko_KR.CP949")
    except locale.Error:  # 리눅스 이미지에는 이 로케일이 없다
        pass


def _build_windows_module(name: str) -> ModuleType:
    module = ModuleType(name)
    vars(module).update({key: value for key, value in vars(importlib.import_module(name)).items() if not is_posix_name(name, key)})
    return module


class _WindowsPopen(subprocess.Popen):  # type: ignore[type-arg]
    def __init__(self, command: Sequence[str], **options: object) -> None:
        if command[0] == sys.executable:  # 남이 띄우는 것(라이브러리가 부르는 바깥 프로그램)은 그대로
            code = list(command).index("-c") + 1
            body = _CHILD_PRELUDE + command[code] if "SYSTEMROOT" in options["env"] else "raise SystemExit(1)"  # type: ignore[operator]
            command = [*command[:code], body, *command[code + 1 :]]
        super().__init__(command, **options)  # type: ignore[call-overload]


def main() -> None:
    os.environ.setdefault("SYSTEMROOT", "C:/Windows")
    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{Path(sys.argv[1], 'windows.db').as_posix()}"  # 앱을 들이기 전에 — 시험 작업자의 DB를 함께 쓰지 않는다
    become_windows()

    import asyncio

    from fastapi import HTTPException
    from fastapi.testclient import TestClient

    from app import child_process
    from app.main import app
    from app.media.images import ensure_printable_image
    from app.pdf.build import build_pdf
    from app.word.worker import run_view_worker_sync, run_word_worker_sync
    from tests.images import make_png
    from tests.pdf import FRONT, read_pdf_text, tree_of
    from tests.word.shapes import build_shapes

    def check_picture(data: bytes) -> str | None:
        try:
            asyncio.run(ensure_printable_image("image/png", data))
        except HTTPException as refused:
            return str(refused.detail["reason"])  # type: ignore[index]
        return None

    picture = make_png(40, 40)
    pdf = build_pdf([tree_of(FRONT + "# 1 목적\n\n원료를 칭량한다.\n\n![저울](asset:a-1)\n")], kind="SOP", draft=False, files={"asset:a-1": ("png", picture)})
    word = build_shapes()["SHAPE_1_band_step_ko_then_en.docx"]
    read, view = run_word_worker_sync(word), run_view_worker_sync(word)
    with TestClient(app) as client:  # 기동 — Alembic · 설정 · 템플릿처럼 뜰 때 읽는 파일을 모두 지난다
        health = client.get("/api/health").status_code
        upload = client.post("/api/imports", headers={"X-Dev-User": "qa.member"}, files={"file": ("a.docx", word)}).status_code
    print(json.dumps({
        "app": [health, upload], "windows way": child_process.IS_WINDOWS, "good picture": check_picture(picture), "broken picture": check_picture(picture[:60]),
        "pdf": "원료를 칭량한다" in read_pdf_text(pdf),
        "word": [read.outcome, read.code, [source.lang for source in read.value.sources] if read.value else None],
        "view": [view.outcome, view.code, view.value is not None],
    }))


if __name__ == "__main__":
    main()
