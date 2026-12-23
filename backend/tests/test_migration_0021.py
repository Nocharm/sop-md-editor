"""리비전 0021 — user_preferences 표(사람마다 한 줄), 내리면 표가 빠지고 다시 올리면 빈 표다."""

from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from tests.hr.test_migration_0010 import make_config

INSERT = text("INSERT INTO user_preferences (login_id, chosen, updated_at) VALUES (:login_id, '{\"accent\": \"rose\"}', '2026-12-24 09:00:00')")


def test_upgrade_creates_the_table_and_downgrade_drops_it(tmp_path: Path) -> None:
    db_path = tmp_path / "m0021.db"
    config = make_config(db_path)
    command.upgrade(config, "0020")
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        assert "user_preferences" not in inspect(engine).get_table_names()

        command.upgrade(config, "0021")

        columns = {column["name"]: column["nullable"] for column in inspect(engine).get_columns("user_preferences")}
        assert columns == {"login_id": False, "chosen": False, "updated_at": False}
        with engine.begin() as conn:
            conn.execute(INSERT, {"login_id": "a"})
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(INSERT, {"login_id": "a"})

        command.downgrade(config, "0020")

        assert "user_preferences" not in inspect(engine).get_table_names()
        command.upgrade(config, "0021")
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM user_preferences")).scalar() == 0
    finally:
        engine.dispose()
