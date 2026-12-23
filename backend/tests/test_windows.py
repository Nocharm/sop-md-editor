"""윈도우 개발 PC에서도 뜨고 도는지 — 여기에는 윈도우가 없어, 거기서만 깨지는 것을 소스와 흉내로 본다."""

import subprocess
import sys
from pathlib import Path

from app.pdf import typst_process

BACKEND_DIR = Path(__file__).resolve().parents[1]


def test_alembic_ini_has_no_korean() -> None:
    """Alembic은 이 파일을 PC의 로케일로 읽는다 — 한국어 윈도우(cp949)에서 한글 주석 하나로 backend가 뜨지 못했다."""
    assert (BACKEND_DIR / "alembic.ini").read_bytes().isascii(), "keep alembic.ini ASCII; write the notes in alembic/env.py"


def test_a_typst_child_without_alarm_still_leaves_when_its_parent_is_gone(tmp_path: Path) -> None:
    """윈도우의 조판 자식 — alarm이 없어도 조판에 매달린 채 홀로 남지 않는다."""
    stuck = "import signal, sys, time, types; vars(signal).pop('alarm', None); sys.modules['typst'] = types.SimpleNamespace(compile=lambda *a, **k: time.sleep(60)); "
    arguments = [str(BACKEND_DIR), str(tmp_path), "fonts", "0", "1", "1024", "256", "a.typ"]  # 넷째가 기한(초)

    ended = subprocess.run([sys.executable, "-I", "-B", "-c", stuck + typst_process._CHILD_CODE, *arguments], capture_output=True, timeout=30, check=False)

    assert (ended.returncode, ended.stdout) == (1, b"")
