"""윈도우 개발 PC에서도 뜨고 도는지 — 윈도우 파이썬에 없는 이름이 새로 들어오지 않게 소스를 보고, 그 이름들이 없는 것처럼 꾸민 프로세스에서 기동 · 그림 검사 · PDF · Word 읽기를 끝까지 돌린다.

여기에는 윈도우가 없다. 윈도우 PC에서 이 파일을 돌리면(README) 꾸미는 일 없이 진짜로 같은 일을 한다.
"""

import ast
import json
import re
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.pdf import typst_process
from tests.windows_like import POSIX_MODULES, is_posix_name

BACKEND_DIR = Path(__file__).resolve().parents[1]
SOURCES = ("app/**/*.py", "scripts/*.py", "alembic/**/*.py", "tests/word/docx_factory.py", "tests/word/shapes.py")  # 끝의 둘은 scripts/make_import_samples가 들인다
PIPE_BLIND_MODULES = {"select"}  # 윈도우에도 있지만 소켓에만 된다 — 자식의 파이프를 기다리면 오류다
POSIX_METHODS = {"add_signal_handler", "remove_signal_handler", "create_unix_server", "create_unix_connection", "sendmsg", "recvmsg"}  # 고리 · 소켓에 붙은 것
POSIX_OPTIONS = {"preexec_fn", "pass_fds"}  # subprocess.Popen의 칸 — 윈도우에서는 오류다
POSIX_PATH_RE = re.compile(r"/(?:proc|dev|tmp|etc|bin|usr|var|sys)(?:/|$)")
# 파일 → 그 파일에서만 써도 되는 것. 더하려면 그 파일이 윈도우에서 그것을 비켜 가야 한다 — 비켜 가지 않으면 아래의 꾸민 프로세스가 깨진다
ALLOWED = {
    "app/child_process.py": {"os.O_NOFOLLOW", "os.O_NONBLOCK", "os.killpg", "os.set_blocking", "select", "select.POLLIN", "select.POLLOUT", "select.poll", "signal.SIGKILL"},
    "app/pdf/typst_child.py": {"/proc/self/oom_score_adj", "resource", "signal.alarm"},
    "app/word/child.py": {"/proc/self/oom_score_adj", "resource", "signal.SIGXFSZ"},
}


def find_posix_names(source: str) -> Iterator[tuple[str, int]]:
    """소스가 쓰는 윈도우에 없는 것과 그 줄 — 모듈 · 모듈.이름 · 메서드 · Popen의 칸 · 경로. 이름을 바꿔 들여도 원래 이름으로. hasattr(os, "이름")으로 묻는 것은 비켜 가는 길이라 세지 않는다."""
    tree = ast.parse(source)
    docstrings = {id(node.body[0].value) for node in ast.walk(tree) if isinstance(node, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) and node.body and isinstance(node.body[0], ast.Expr)}
    # import os.path가 묶는 이름은 os다
    aliases = {alias.asname or alias.name.split(".")[0]: alias.name if alias.asname else alias.name.split(".")[0] for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    banned = POSIX_MODULES | PIPE_BLIND_MODULES
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from ((alias.name, node.lineno) for alias in node.names if alias.name.split(".")[0] in banned)
        elif isinstance(node, ast.ImportFrom) and not node.level:
            module = node.module or ""
            if module.split(".")[0] in banned:
                yield module, node.lineno
            yield from ((f"{module}.{alias.name}", node.lineno) for alias in node.names if is_posix_name(module, alias.name))
        elif isinstance(node, ast.Attribute):
            owner = aliases.get(node.value.id, "") if isinstance(node.value, ast.Name) else ""
            if is_posix_name(owner, node.attr):
                yield f"{owner}.{node.attr}", node.lineno
            elif node.attr in POSIX_METHODS:
                yield node.attr, node.lineno
        elif isinstance(node, ast.keyword) and node.arg in POSIX_OPTIONS:
            yield str(node.arg), node.lineno
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings and POSIX_PATH_RE.match(node.value):
            yield node.value, node.lineno


def test_what_windows_python_lacks_is_used_only_in_the_files_that_step_around_it() -> None:
    paths = sorted({path for pattern in SOURCES for path in BACKEND_DIR.glob(pattern)})
    found = [(path.relative_to(BACKEND_DIR).as_posix(), line, name) for path in paths for name, line in find_posix_names(path.read_text(encoding="utf-8"))]
    strangers = [f"{file}:{line} {name}" for file, line, name in found if name not in ALLOWED.get(file, ())]
    unused = {(file, name) for file, names in ALLOWED.items() for name in names} - {(file, name) for file, _, name in found}

    assert len(paths) > 100
    assert not strangers, (
        f"{strangers} do not exist in Python on the Windows development PC. To wait for a child, write to it or kill it, use app/child_process.py. "
        "For work only Linux needs, return early unless sys.platform is linux, then add the name to ALLOWED in tests/test_windows.py."
    )
    assert not unused, f"remove {sorted(unused)} from ALLOWED in tests/test_windows.py: nothing uses them any more"


@pytest.mark.parametrize(
    "bad",
    [
        "import os\nos.killpg(1, 9)\n", "import os as o\no.set_blocking(0, False)\n", "from os import fork\n", "from os import O_NONBLOCK as flag\n", "import os\nos.O_NOFOLLOW\n", "import os\nos.WNOHANG\n",
        "import os\nos.geteuid()\n", "import signal\nsignal.SIGKILL\n", "import signal\nsignal.alarm(1)\n", "import os.path\nos.killpg(1, 9)\n", "import select\nselect.select([], [], [])\n", "from select import poll\n", "import select\nselect.epoll()\n", "import resource\n",
        "def read():\n    import fcntl\n", "from resource import setrlimit\n", "import time\ntime.tzset()\n", "import socket\nsocket.AF_UNIX\n", "loop.add_signal_handler(1, print)\n",
        "import subprocess\nsubprocess.Popen([], preexec_fn=print)\n", "open('/proc/self/status')\n", "ROOT = '/tmp/x'\n",
    ],
)  # fmt: skip
def test_the_source_check_catches_each_kind(bad: str) -> None:
    assert list(find_posix_names(bad))


@pytest.mark.parametrize(
    "good",
    [
        "import os\nos.open('x', os.O_RDONLY | os.O_CREAT)\nos.W_OK\nos.kill(1, 2)\nos.getpid()\nos.path.join('a')\n", "import signal\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\nsignal.Signals\n",
        "import os.path\nos.path.join('a')\n", "import time\ntime.monotonic()\n", 'def read():\n    """/proc/self/status를 읽는다."""\n', "import signal\nhasattr(signal, 'alarm')\n", "PATH = '/api/health'\n",
        "import socket\nsocket.SOCK_STREAM\nsocket.SHUT_RDWR\n", "from app.os import fork\n", "from . import resource\n",
    ],
)  # fmt: skip
def test_the_source_check_leaves_what_windows_has(good: str) -> None:
    assert list(find_posix_names(good)) == []


def test_the_app_starts_and_reads_and_prints_where_those_names_do_not_exist(tmp_path: Path) -> None:
    ended = subprocess.run([sys.executable, "-m", "tests.windows_like", str(tmp_path)], cwd=BACKEND_DIR, capture_output=True, encoding="utf-8", errors="replace", timeout=120, check=False)

    assert ended.returncode == 0, ended.stderr[-3000:]
    assert json.loads(ended.stdout) == {
        "app": [200, 201], "windows way": True, "good picture": None, "broken picture": "unprintable", "pdf": True, "word": ["ok", "", ["en", "ko"]], "view": ["ok", "", True],
    }  # fmt: skip


def test_text_files_are_opened_with_their_encoding() -> None:
    """인코딩을 안 적은 파일 열기는 한국어 윈도우에서 cp949가 되어 한글 파일에서 죽는다 — ruff의 preview 규칙이라 설정에 켜지 않고(다른 규칙까지 바뀐다) 여기서 이것만 돌린다."""
    checked = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--isolated", "--preview", "--select", "PLW1514", "app", "scripts", "alembic"], cwd=BACKEND_DIR, capture_output=True, encoding="utf-8", timeout=120, check=False
    )

    assert checked.returncode == 0, 'write encoding="utf-8" where these files are opened:\n' + checked.stdout[-3000:]


def test_alembic_ini_has_no_korean() -> None:
    """Alembic은 이 파일을 PC의 로케일로 읽는다 — 한국어 윈도우(cp949)에서 한글 주석 하나로 backend가 뜨지 못했다."""
    assert (BACKEND_DIR / "alembic.ini").read_bytes().isascii(), "keep alembic.ini ASCII; write the notes in alembic/env.py"


def test_a_typst_child_without_alarm_still_leaves_when_its_parent_is_gone(tmp_path: Path) -> None:
    """윈도우의 조판 자식 — alarm이 없어도 조판에 매달린 채 홀로 남지 않는다."""
    stuck = "import signal, sys, time, types; vars(signal).pop('alarm', None); sys.modules['typst'] = types.SimpleNamespace(compile=lambda *a, **k: time.sleep(60)); "
    arguments = [str(BACKEND_DIR), str(tmp_path), "fonts", "0", "1", "1024", "256", "a.typ"]  # 넷째가 기한(초)

    ended = subprocess.run([sys.executable, "-I", "-B", "-c", stuck + typst_process._CHILD_CODE, *arguments], capture_output=True, timeout=30, check=False)

    assert (ended.returncode, ended.stdout) == (1, b"")
