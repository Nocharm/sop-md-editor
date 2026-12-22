"""리비전 0012 — 검토 표 다섯 · 한 판에 하나뿐인 초안/열린 차수 · 넓힌 CHECK(사건 · 저장 기록), 내리면 받기 전 글은 restore로 남는다."""

from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import Engine, create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from tests.hr.test_migration_0010 import make_config

REVIEW_TABLES = {"review_rounds", "review_round_reviewers", "review_threads", "review_messages", "review_notices"}
SEED = (
    "INSERT INTO template_rule_sets (id, kind, version, rules, skeleton, created_by, created_at) VALUES (1, 'SOP', 1, '{}', '{}', 'a', '2026-12-22 09:00:00')",
    "INSERT INTO documents (id, kind, title, created_lang, created_by, created_at) VALUES (1, 'SOP', 't', 'ko', 'a', '2026-12-22 09:00:00')",
    "INSERT INTO revisions (id, document_id, seq, state, rule_set_id, created_by, created_at) VALUES (1, 1, 1, 'draft', 1, 'a', '2026-12-22 09:00:00')",
    "INSERT INTO revision_sources (id, revision_id, lang, source, version, author_login, updated_by, updated_at)"
    " VALUES (1, 1, 'ko', 'x', 1, 'a', 'a', '2026-12-22 09:00:00')",
)


def insert_round(engine: Engine, no: int, state: str) -> None:
    query = text(
        "INSERT INTO review_rounds (revision_id, no, state, message, created_by, created_at) VALUES (1, :no, :state, '', 'a', '2026-12-22 09:00:00')"
    )
    with engine.begin() as conn:
        conn.execute(query, {"no": no, "state": state})


def insert_snapshot(engine: Engine, reason: str) -> None:
    query = text(
        "INSERT INTO source_snapshots (source_id, version, source, reason, saved_by, saved_at) VALUES (1, 1, :source, :reason, 'a', '2026-12-22 09:00:00')"
    )
    with engine.begin() as conn:
        conn.execute(query, {"source": f"text before {reason}", "reason": reason})


def insert_event(engine: Engine, kind: str) -> None:
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO revision_events (revision_id, kind, actor, at, payload) VALUES (1, :kind, 'a', '2026-12-22 09:00:00', '{}')"), {"kind": kind})


def test_upgrade_adds_the_review_tables_and_downgrade_keeps_the_saved_texts(tmp_path: Path) -> None:
    db_path = tmp_path / "m0012.db"
    config = make_config(db_path)
    command.upgrade(config, "0011")
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        with engine.begin() as conn:
            for statement in SEED:
                conn.execute(text(statement))
        insert_event(engine, "language")
        with pytest.raises(IntegrityError):
            insert_event(engine, "review_round")
        with pytest.raises(IntegrityError):
            insert_snapshot(engine, "review")

        command.upgrade(config, "0012")

        assert REVIEW_TABLES <= set(inspect(engine).get_table_names())
        insert_snapshot(engine, "review")
        insert_snapshot(engine, "autosave")
        for kind in ("review_round", "review_accept", "review_unaccept"):
            insert_event(engine, kind)
        with pytest.raises(IntegrityError):
            insert_event(engine, "bogus")

        command.downgrade(config, "0011")

        assert not REVIEW_TABLES & set(inspect(engine).get_table_names())
        with engine.connect() as conn:
            assert list(conn.execute(text("SELECT source, reason FROM source_snapshots ORDER BY id")).tuples()) == [
                ("text before review", "restore"),
                ("text before autosave", "autosave"),
            ]
            assert list(conn.execute(text("SELECT kind FROM revision_events")).scalars()) == ["language"]
        with pytest.raises(IntegrityError):
            insert_event(engine, "review_round")

        command.upgrade(config, "0012")

        assert REVIEW_TABLES <= set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_one_draft_or_open_round_and_one_number_per_revision(tmp_path: Path) -> None:
    db_path = tmp_path / "m0012-rounds.db"
    command.upgrade(make_config(db_path), "0012")
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        with engine.begin() as conn:
            for statement in SEED:
                conn.execute(text(statement))
        insert_round(engine, 1, "closed")
        insert_round(engine, 2, "closed")  # 닫힌 차수는 여럿이어도 된다
        insert_round(engine, 3, "open")

        with pytest.raises(IntegrityError):
            insert_round(engine, 4, "draft")
        with pytest.raises(IntegrityError):
            insert_round(engine, 3, "closed")  # 번호는 판마다 하나씩
        with pytest.raises(IntegrityError):
            insert_round(engine, 5, "bogus")
    finally:
        engine.dispose()
