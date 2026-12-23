"""윈도우 개발 PC에서도 뜨고 도는지 — 여기에는 윈도우가 없어, 거기서만 깨지는 것을 소스와 흉내로 본다."""

from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]


def test_alembic_ini_has_no_korean() -> None:
    """Alembic은 이 파일을 PC의 로케일로 읽는다 — 한국어 윈도우(cp949)에서 한글 주석 하나로 backend가 뜨지 못했다."""
    assert (BACKEND_DIR / "alembic.ini").read_bytes().isascii(), "keep alembic.ini ASCII; write the notes in alembic/env.py"
