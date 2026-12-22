"""리비전 0011 — mail_outbox 표 · state CHECK · dedupe_key 유일 · 색인, 내리면 표가 빠진다."""

from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from tests.hr.test_migration_0010 import make_config

INSERT = text(
    "INSERT INTO mail_outbox (kind, to_login, subject, body, dedupe_key, state, attempts, expires_at, created_at)"
    " VALUES ('test', 'a', 's', 'b', :key, :state, 0, '2026-12-25 09:00:00', '2026-12-22 09:00:00')"
)


def test_upgrade_creates_the_table_with_its_constraints_and_downgrade_drops_it(tmp_path: Path) -> None:
    db_path = tmp_path / "m0011.db"
    config = make_config(db_path)
    command.upgrade(config, "0010")
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        assert "mail_outbox" not in inspect(engine).get_table_names()

        command.upgrade(config, "0011")

        inspector = inspect(engine)
        assert {column["name"] for column in inspector.get_columns("mail_outbox")} == {
            "id", "kind", "to_login", "to_address", "subject", "body", "dedupe_key", "state",
            "attempts", "next_attempt_at", "last_error", "expires_at", "created_at", "sent_at",
        }
        assert [index["column_names"] for index in inspector.get_indexes("mail_outbox") if index["name"] == "ix_mail_outbox_state_next_attempt_at"] == [
            ["state", "next_attempt_at"]
        ]
        with engine.begin() as conn:
            conn.execute(INSERT, {"key": "k", "state": "queued"})
            conn.execute(INSERT, {"key": None, "state": "skipped"})
            conn.execute(INSERT, {"key": None, "state": "sent"})  # null은 여럿이어도 된다
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(INSERT, {"key": "k", "state": "queued"})
        with pytest.raises(IntegrityError), engine.begin() as conn:
            conn.execute(INSERT, {"key": "other", "state": "bogus"})

        command.downgrade(config, "0010")

        assert "mail_outbox" not in inspect(engine).get_table_names()
    finally:
        engine.dispose()
