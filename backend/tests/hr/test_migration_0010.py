"""리비전 0010 — 이미 있는 부서는 dev로, 새 부서는 기본값 hr, hr_sync_runs 표, 내리면 둘 다 빠진다."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, inspect, text

ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"
INSERT_OLD = text(
    "INSERT INTO departments (dept_code, parent_dept_code, level, name, name_ko, updated_at)"
    " VALUES ('OLD-1', NULL, 1, 'Old', 'Old ko', '2026-12-21 09:00:00')"
)


def make_config(db_path: Path) -> Config:
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")
    config.attributes["configure_logger"] = False  # 시험 로깅을 덮지 않게 — app.db.run_migrations와 같다
    return config


def read_department_columns(engine: Engine) -> set[str]:
    return {column["name"] for column in inspect(engine).get_columns("departments")}


def test_existing_departments_become_dev_and_new_rows_default_to_hr(tmp_path: Path) -> None:
    db_path = tmp_path / "m0010.db"
    config = make_config(db_path)
    command.upgrade(config, "0009")
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        with engine.begin() as conn:
            conn.execute(INSERT_OLD)

        command.upgrade(config, "0010")

        with engine.begin() as conn:
            old = conn.execute(text("SELECT source FROM departments WHERE dept_code = 'OLD-1'")).scalar_one()
            conn.execute(text(
                "INSERT INTO departments (dept_code, level, name, name_ko, updated_at) VALUES ('NEW-1', 1, 'New', 'New ko', '2026-12-22 09:00:00')"
            ))
            new = conn.execute(text("SELECT source FROM departments WHERE dept_code = 'NEW-1'")).scalar_one()
        assert (old, new) == ("dev", "hr")
        assert "hr_sync_runs" in inspect(engine).get_table_names()
    finally:
        engine.dispose()


def test_downgrade_drops_what_0010_added(tmp_path: Path) -> None:
    db_path = tmp_path / "m0010-down.db"
    config = make_config(db_path)
    command.upgrade(config, "0010")
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        with engine.begin() as conn:
            conn.execute(INSERT_OLD)

        command.downgrade(config, "0009")

        assert "hr_sync_runs" not in inspect(engine).get_table_names()
        assert "source" not in read_department_columns(engine)
        with engine.connect() as conn:
            assert conn.execute(text("SELECT name FROM departments WHERE dept_code = 'OLD-1'")).scalar_one() == "Old"
    finally:
        engine.dispose()
