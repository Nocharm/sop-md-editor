"""리비전 0015 — 들여오기 표 둘 · 아이콘 별칭 · 그림 폭 · 넓힌 CHECK, 내리면 다시 들여오기 전 글과 만든 사건은 남는다."""

from pathlib import Path
from typing import get_args

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from app.db import SessionLocal
from app.documents.models import EventKind, SnapshotReason
from tests.documents import post_doc, run_async
from tests.hr.test_migration_0010 import make_config
from tests.review.test_migration_0012 import SEED, insert_event, insert_snapshot

IMPORT_TABLES = {"word_imports", "word_import_images", "icon_aliases"}


def insert_import(engine: Engine, state: str) -> None:
    with engine.begin() as conn:
        conn.execute(text("PRAGMA foreign_keys=ON"))
        conn.execute(
            text(
                "INSERT INTO word_imports (id, file_name, sha256, size, data, state, layout, is_layout_pinned, meta, sources, report, images, icons, choices, counts,"
                " must_count, revision_id, created_by, created_at)"
                " VALUES (1, 'a.docx', :sha, 3, x'616263', :state, 'ko_only', 0, '[]', NULL, '[]', '[]', '[]', '{}', '{}', 0, 1, 'a', '2026-12-23 09:00:00')"
            ),
            {"sha": "0" * 64, "state": state},
        )
        conn.execute(text("INSERT INTO word_import_images (import_id, asset_id, media_type, data, size, is_given_up) VALUES (1, 'a-00000000', NULL, x'00', 1, 0)"))


def test_upgrade_adds_the_import_tables_and_downgrade_keeps_the_saved_texts(tmp_path: Path) -> None:
    db_path = tmp_path / "m0015.db"
    config = make_config(db_path)
    command.upgrade(config, "0014")
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        with engine.begin() as conn:
            for statement in SEED:
                conn.execute(text(statement))
            conn.execute(text(
                "INSERT INTO assets (id, document_id, filename, media_type, data, sha256, size, created_by, created_at)"
                " VALUES ('a-11111111', 1, 'p.png', 'image/png', x'00', 'x', 1, 'a', '2026-12-23 09:00:00')"
            ))
        with pytest.raises(IntegrityError):
            insert_event(engine, "import")
        with pytest.raises(IntegrityError):
            insert_snapshot(engine, "import")

        command.upgrade(config, "0015")

        assert IMPORT_TABLES <= set(inspect(engine).get_table_names())
        with engine.connect() as conn:
            assert conn.execute(text("SELECT width_mm FROM assets")).scalars().all() == [None]  # 전에 올린 그림은 폭을 모른다
        insert_snapshot(engine, "import")
        insert_event(engine, "import")
        insert_event(engine, "import_confirm")
        insert_import(engine, "read")
        with pytest.raises(IntegrityError):
            insert_import(engine, "bogus")
        with engine.begin() as conn:  # 판을 지우면 원래 Word와 그림도 남지 않는다
            conn.execute(text("PRAGMA foreign_keys=ON"))
            conn.execute(text("DELETE FROM revisions"))
            assert [conn.execute(text(f"SELECT count(*) FROM {table}")).scalar() for table in ("word_imports", "word_import_images")] == [0, 0]
            for statement in SEED[2:]:
                conn.execute(text(statement))
        insert_snapshot(engine, "ai_draft")
        insert_snapshot(engine, "import")
        insert_event(engine, "import")
        insert_event(engine, "import_confirm")

        command.downgrade(config, "0014")

        assert not IMPORT_TABLES & set(inspect(engine).get_table_names())
        assert "width_mm" not in {column["name"] for column in inspect(engine).get_columns("assets")}
        with engine.connect() as conn:
            assert list(conn.execute(text("SELECT source, reason FROM source_snapshots ORDER BY id")).tuples()) == [
                ("text before ai_draft", "ai_draft"),  # 앞 리비전의 값은 그대로 — 옛 목록에서 빠지면 여기서 내려가지 못한다
                ("text before import", "restore"),
            ]
            assert list(conn.execute(text("SELECT kind FROM revision_events")).scalars()) == ["created"]
        insert_snapshot(engine, "ai_draft")
        with pytest.raises(IntegrityError):
            insert_snapshot(engine, "import")

        command.upgrade(config, "0015")

        assert IMPORT_TABLES <= set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_the_migrated_database_takes_every_value_the_models_list(client: TestClient) -> None:
    """CHECK 목록은 리비전에 글로 적혀 있다 — 두 브랜치가 저마다 넓힌 목록을 합치다 하나를 잃으면 여기서 걸린다."""
    ids = post_doc(client, "qa.member")
    statements = [
        *(("UPDATE revision_events SET kind = :value WHERE revision_id = :rid", value) for value in get_args(EventKind)),
        *(
            ("UPDATE source_snapshots SET reason = :value WHERE source_id IN (SELECT id FROM revision_sources WHERE revision_id = :rid)", value)
            for value in get_args(SnapshotReason)
        ),
    ]

    async def try_all() -> list[str]:
        refused = []
        async with SessionLocal() as session:
            for statement, value in statements:
                try:
                    await session.execute(text(statement), {"rid": ids.revision_id, "value": value})
                except IntegrityError:
                    refused.append(value)
                await session.rollback()
        return refused

    assert run_async(client, try_all) == []
