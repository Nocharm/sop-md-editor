"""리비전 0017 — 판에 넣은 때와 갈음된 때, 지금 들여오기는 판마다 하나. 전에 만든 판은 판을 만든 때로 채우고, 원래 Word는 건드리지 않는다."""

from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from tests.hr.test_migration_0010 import make_config
from tests.review.test_migration_0012 import SEED

INSERT = (
    "INSERT INTO word_imports (id, file_name, sha256, size, data, state, layout, is_layout_pinned, meta, sources, report, images, icons, choices, counts,"
    " must_count, revision_id, created_by, created_at)"
    " VALUES (:id, 'a.docx', 'x', 3, x'616263', :state, 'ko_only', 0, '[]', NULL, '[]', '[]', '[]', '{}', '{}', 0, :revision_id, 'a', '2026-12-23 10:00:00')"
)


def insert_import(engine: Engine, import_id: int, state: str, revision_id: int | None) -> None:
    with engine.begin() as conn:
        conn.execute(text(INSERT), {"id": import_id, "state": state, "revision_id": revision_id})


def read_marks(engine: Engine) -> dict[int, tuple[str | None, str | None, bytes | None]]:
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT id, applied_at, superseded_at, data FROM word_imports ORDER BY id")).all()
    return {row.id: (row.applied_at, row.superseded_at, row.data) for row in rows}


def test_upgrade_marks_the_import_of_each_revision_and_keeps_one_current(tmp_path: Path) -> None:
    db_path = tmp_path / "m0017.db"
    config = make_config(db_path)
    command.upgrade(config, "0016")
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        with engine.begin() as conn:
            for statement in SEED:
                conn.execute(text(statement))
        insert_import(engine, 1, "created", 1)
        insert_import(engine, 2, "confirmed", 1)  # 옛 앱은 한 판에 하나만 넣지만, 있으면 마지막에 올린 것만 지금 것이다
        insert_import(engine, 3, "read", None)

        command.upgrade(config, "0017")

        assert read_marks(engine) == {
            1: ("2026-12-22 09:00:00", "2026-12-22 09:00:00", b"abc"),
            2: ("2026-12-22 09:00:00", None, b"abc"),
            3: (None, None, b"abc"),
        }
        with pytest.raises(IntegrityError), engine.begin() as conn:  # 판마다 지금 것은 하나
            conn.execute(text("UPDATE word_imports SET applied_at = '2026-12-23 11:00:00', revision_id = 1, state = 'created' WHERE id = 3"))
        with engine.begin() as conn:  # 앞의 것을 갈음하면 넣을 수 있다
            conn.execute(text("UPDATE word_imports SET superseded_at = '2026-12-23 11:00:00' WHERE id = 2"))
            conn.execute(text("UPDATE word_imports SET applied_at = '2026-12-23 11:00:00', revision_id = 1, state = 'created' WHERE id = 3"))

        command.downgrade(config, "0016")

        assert {"applied_at", "superseded_at"}.isdisjoint({column["name"] for column in inspect(engine).get_columns("word_imports")})
        with engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM word_imports WHERE data IS NOT NULL")).scalar() == 3  # 내려도 원래 Word는 남는다

        command.upgrade(config, "0017")

        assert "ix_word_imports_current" in {index["name"] for index in inspect(engine).get_indexes("word_imports")}
    finally:
        engine.dispose()
