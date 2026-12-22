"""리비전 0016 — ai_pair_checks 표(문서마다 해시 둘이 유일 · 판정 CHECK · 문서를 지우면 함께 지워짐), 내리면 표가 빠진다. 0015(5단계)가 없는 head 0014 위에서도 올라간다."""

from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from tests.hr.test_migration_0010 import make_config

DOCUMENT = "INSERT INTO documents (id, kind, title, created_lang, created_by, created_at) VALUES (1, 'SOP', 't', 'ko', 'u', '2026-12-23 09:00:00')"
INSERT = (
    "INSERT INTO ai_pair_checks (document_id, en_hash, ko_hash, verdict, en_word, ko_word, note_en, note_ko, model, prompt_version, created_at)"
    " VALUES (1, :en, :ko, :verdict, '', '', '', '', 'm', 2, '2026-12-23 09:00:00')"
)


def test_upgrade_creates_the_table_and_downgrade_drops_it(tmp_path: Path) -> None:
    db_path = tmp_path / "m0016.db"
    config = make_config(db_path)
    command.upgrade(config, "0014")
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        assert "ai_pair_checks" not in inspect(engine).get_table_names()

        command.upgrade(config, "0016")

        assert {column["name"] for column in inspect(engine).get_columns("ai_pair_checks")} == {
            "id", "document_id", "en_hash", "ko_hash", "verdict", "en_word", "ko_word", "note_en", "note_ko", "model", "prompt_version", "created_at", "dismissed_by", "dismissed_at",
        }
        assert [unique["column_names"] for unique in inspect(engine).get_unique_constraints("ai_pair_checks")] == [["document_id", "en_hash", "ko_hash"]]
        with engine.begin() as conn:
            conn.execute(text("PRAGMA foreign_keys=ON"))
            conn.execute(text(DOCUMENT))
            conn.execute(text(INSERT), {"en": "a", "ko": "b", "verdict": "meaning"})
            conn.execute(text(INSERT), {"en": "a", "ko": "c", "verdict": "ok"})  # 한쪽만 같으면 다른 짝이다
        for values in ({"en": "a", "ko": "b", "verdict": "ok"}, {"en": "x", "ko": "y", "verdict": "bogus"}):
            with pytest.raises(IntegrityError), engine.begin() as conn:
                conn.execute(text(INSERT), values)
        with engine.begin() as conn:
            conn.execute(text("PRAGMA foreign_keys=ON"))
            conn.execute(text("DELETE FROM documents WHERE id = 1"))
            assert conn.execute(text("SELECT count(*) FROM ai_pair_checks")).scalar() == 0

        command.downgrade(config, "0014")

        assert "ai_pair_checks" not in inspect(engine).get_table_names()
        command.upgrade(config, "0016")
        assert "ai_pair_checks" in inspect(engine).get_table_names()
    finally:
        engine.dispose()
