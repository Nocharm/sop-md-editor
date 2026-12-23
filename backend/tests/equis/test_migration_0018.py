"""리비전 0018 — equis_lookups 표(번호가 기본 키 · 상태 CHECK), 내리면 표가 빠지고 다시 올리면 빈 표다."""

from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from tests.hr.test_migration_0010 import make_config

INSERT = "INSERT INTO equis_lookups (doc_number, state, facts, fetched_at) VALUES (:number, :state, '{}', '2026-12-23 09:00:00')"


def test_upgrade_creates_the_table_and_downgrade_drops_it(tmp_path: Path) -> None:
    db_path = tmp_path / "m0018.db"
    config = make_config(db_path)
    command.upgrade(config, "0017")
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        assert "equis_lookups" not in inspect(engine).get_table_names()

        command.upgrade(config, "0018")

        columns = {column["name"]: column["nullable"] for column in inspect(engine).get_columns("equis_lookups")}
        assert columns == {"doc_number": False, "state": False, "facts": True, "fetched_at": True, "failed_at": True, "failure": True}
        with engine.begin() as conn:
            for state in ("found", "not_found", "unavailable"):
                conn.execute(text(INSERT), {"number": f"SOP-{state}", "state": state})
        for values in ({"number": "SOP-found", "state": "found"}, {"number": "SOP-NEW", "state": "pending"}):  # 번호마다 한 줄, pending은 줄이 없는 것이다
            with pytest.raises(IntegrityError), engine.begin() as conn:
                conn.execute(text(INSERT), values)

        command.downgrade(config, "0017")

        assert "equis_lookups" not in inspect(engine).get_table_names()
        command.upgrade(config, "0018")
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM equis_lookups")).scalar() == 0
    finally:
        engine.dispose()
