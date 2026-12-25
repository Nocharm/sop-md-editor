"""리비전 0022 — documents.practice_of. 올릴 때 있던 문서와 그 판은 그대로이고, 내리면 연습 문서만 사라진다."""

from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from tests.hr.test_migration_0010 import make_config

DOCUMENT = "INSERT INTO documents (id, kind, title, created_lang, created_by, created_at) VALUES (:id, 'SOP', '글', 'ko', 'a', '2026-12-25 09:00:00')"
RULES = "INSERT INTO template_rule_sets (id, kind, version, rules, skeleton, created_by, created_at) VALUES (1, 'SOP', 1, '{}', '{}', 'seed', '2026-12-25 09:00:00')"
REVISION = "INSERT INTO revisions (id, document_id, seq, state, rule_set_id, created_by, created_at) VALUES (1, 1, 1, 'draft', 1, 'a', '2026-12-25 09:00:00')"


def test_upgrade_keeps_documents_and_downgrade_drops_only_practice(tmp_path: Path) -> None:
    db_path = tmp_path / "m0022.db"
    config = make_config(db_path)
    command.upgrade(config, "0021")
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        with engine.begin() as conn:
            conn.execute(text(RULES))
            conn.execute(text(DOCUMENT), {"id": 1})
            conn.execute(text(REVISION))

        command.upgrade(config, "0022")

        assert "practice_of" in {column["name"] for column in inspect(engine).get_columns("documents")}
        with engine.begin() as conn:
            assert conn.execute(text("SELECT id, practice_of FROM documents")).all() == [(1, None)]
            assert conn.execute(text("SELECT count(*) FROM revisions")).scalar() == 1
            conn.execute(text(DOCUMENT), [{"id": 2}, {"id": 3}, {"id": 4}])
            conn.execute(text("UPDATE documents SET practice_of = 'a' WHERE id = 2"))
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(text("UPDATE documents SET practice_of = 'a' WHERE id = 3"))

        command.downgrade(config, "0021")

        assert "practice_of" not in {column["name"] for column in inspect(engine).get_columns("documents")}
        with engine.connect() as conn:
            assert conn.execute(text("SELECT id FROM documents ORDER BY id")).scalars().all() == [1, 3, 4]
    finally:
        engine.dispose()
