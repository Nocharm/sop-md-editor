"""리비전 0020 — usage_days 표(날 · 사람 · 기능이 기본 키), 내리면 표가 빠지고 다시 올리면 빈 표다."""

from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from tests.hr.test_migration_0010 import make_config

INSERT = "INSERT INTO usage_days (day, login_id, feature, uses, last_at) VALUES ('2026-12-24', :login_id, :feature, 1, '2026-12-24 09:00:00')"


def test_upgrade_creates_the_table_and_downgrade_drops_it(tmp_path: Path) -> None:
    db_path = tmp_path / "m0020.db"
    config = make_config(db_path)
    command.upgrade(config, "0019")
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        assert "usage_days" not in inspect(engine).get_table_names()

        command.upgrade(config, "0020")

        columns = {column["name"]: column["nullable"] for column in inspect(engine).get_columns("usage_days")}
        assert columns == {"day": False, "login_id": False, "feature": False, "uses": False, "last_at": False}  # 어느 문서인지 적을 칸이 없다
        with engine.begin() as conn:
            conn.execute(text(INSERT), [{"login_id": "a", "feature": "write"}, {"login_id": "a", "feature": "pdf"}, {"login_id": "b", "feature": "write"}])
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(text(INSERT), {"login_id": "a", "feature": "write"})

        command.downgrade(config, "0019")

        assert "usage_days" not in inspect(engine).get_table_names()
        command.upgrade(config, "0020")
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM usage_days")).scalar() == 0
    finally:
        engine.dispose()
