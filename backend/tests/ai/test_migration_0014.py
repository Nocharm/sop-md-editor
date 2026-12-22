"""리비전 0014 — 저장 기록의 까닭에 ai_draft를 더하고, 내리면 그 기록은 restore로 남는다(글은 잃지 않는다)."""

from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError

from tests.hr.test_migration_0010 import make_config
from tests.review.test_migration_0012 import SEED, insert_snapshot


def test_upgrade_allows_the_reason_and_downgrade_keeps_the_text_as_restore(tmp_path: Path) -> None:
    db_path = tmp_path / "m0014.db"
    config = make_config(db_path)
    command.upgrade(config, "0013")
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        with engine.begin() as conn:
            for statement in SEED:
                conn.execute(text(statement))
        with pytest.raises(IntegrityError):
            insert_snapshot(engine, "ai_draft")

        command.upgrade(config, "0014")

        insert_snapshot(engine, "ai_draft")
        insert_snapshot(engine, "review")
        with pytest.raises(IntegrityError):
            insert_snapshot(engine, "bogus")

        command.downgrade(config, "0013")

        with engine.connect() as conn:
            assert list(conn.execute(text("SELECT source, reason FROM source_snapshots ORDER BY id")).tuples()) == [
                ("text before ai_draft", "restore"),
                ("text before review", "review"),
            ]
        with pytest.raises(IntegrityError):
            insert_snapshot(engine, "ai_draft")

        command.upgrade(config, "0014")
        insert_snapshot(engine, "ai_draft")
    finally:
        engine.dispose()
