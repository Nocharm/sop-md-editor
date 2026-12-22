"""리비전 0013 — ai_calls 표 · created_at 색인, 내리면 표가 빠진다."""

from pathlib import Path

from alembic import command
from sqlalchemy import create_engine, inspect, text

from tests.hr.test_migration_0010 import make_config


def test_upgrade_creates_the_table_and_downgrade_drops_it(tmp_path: Path) -> None:
    db_path = tmp_path / "m0013.db"
    config = make_config(db_path)
    command.upgrade(config, "0012")
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        assert "ai_calls" not in inspect(engine).get_table_names()

        command.upgrade(config, "0013")

        inspector = inspect(engine)
        assert {column["name"] for column in inspector.get_columns("ai_calls")} == {
            "id", "created_at", "login_id", "feature", "model", "prompt_tokens", "completion_tokens", "duration_ms", "code", "pieces", "failed",
        }
        assert [index["column_names"] for index in inspector.get_indexes("ai_calls") if index["name"] == "ix_ai_calls_created_at"] == [["created_at"]]
        with engine.begin() as conn:
            conn.execute(text(
                "INSERT INTO ai_calls (created_at, login_id, feature, model, duration_ms, code, pieces, failed)"
                " VALUES ('2026-12-22 09:00:00', 'u', 'draft', 'm', 10, 'ok', 3, '{\"same\": 1}')"
            ))
            assert conn.execute(text("SELECT count(*) FROM ai_calls")).scalar() == 1

        command.downgrade(config, "0012")

        assert "ai_calls" not in inspect(engine).get_table_names()
    finally:
        engine.dispose()
