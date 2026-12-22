"""리비전 0010 — dev 시드 부서만 dev로(나머지 · 새 부서는 기본값 hr), hr_sync_runs 표, 내리면 둘 다 빠지고 다시 올려도 HR 부서는 hr."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, inspect, text

ALEMBIC_INI = Path(__file__).resolve().parents[2] / "alembic.ini"
INSERT_DEPARTMENT = text(
    "INSERT INTO departments (dept_code, parent_dept_code, level, name, name_ko, updated_at)"
    " VALUES (:code, NULL, 1, :code, :code, '2026-12-21 09:00:00')"
)


def make_config(db_path: Path) -> Config:
    config = Config(str(ALEMBIC_INI))
    config.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")
    config.attributes["configure_logger"] = False  # 시험 로깅을 덮지 않게 — app.db.run_migrations와 같다
    return config


def read_department_columns(engine: Engine) -> set[str]:
    return {column["name"] for column in inspect(engine).get_columns("departments")}


def read_sources(engine: Engine) -> dict[str, str]:
    with engine.connect() as conn:
        return {code: source for code, source in conn.execute(text("SELECT dept_code, source FROM departments")).tuples()}


def test_only_the_dev_seed_departments_become_dev(tmp_path: Path) -> None:
    db_path = tmp_path / "m0010.db"
    config = make_config(db_path)
    command.upgrade(config, "0009")
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        with engine.begin() as conn:
            for code in ("CORP", "TEAM-QA1", "OLD-1"):
                conn.execute(INSERT_DEPARTMENT, {"code": code})

        command.upgrade(config, "0010")

        with engine.begin() as conn:
            conn.execute(INSERT_DEPARTMENT, {"code": "NEW-1"})
        assert read_sources(engine) == {"CORP": "dev", "TEAM-QA1": "dev", "OLD-1": "hr", "NEW-1": "hr"}
        assert "hr_sync_runs" in inspect(engine).get_table_names()
    finally:
        engine.dispose()


def test_down_and_up_again_keeps_hr_departments_hr(tmp_path: Path) -> None:
    db_path = tmp_path / "m0010-cycle.db"
    config = make_config(db_path)
    command.upgrade(config, "0010")
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        with engine.begin() as conn:
            conn.execute(INSERT_DEPARTMENT, {"code": "HR-1"})  # 맞추기가 넣은 부서(기본값 hr)
            conn.execute(INSERT_DEPARTMENT, {"code": "CORP"})
            conn.execute(text("UPDATE departments SET source = 'dev' WHERE dept_code = 'CORP'"))

        command.downgrade(config, "0009")
        command.upgrade(config, "0010")

        # 조건 없이 모두 dev로 바꾸면 HR 부서가 dev가 되어 맞추기가 영영 건너뛴다(이름 바꾸기 · 지우기 안 됨)
        assert read_sources(engine) == {"HR-1": "hr", "CORP": "dev"}
    finally:
        engine.dispose()


def test_downgrade_drops_what_0010_added(tmp_path: Path) -> None:
    db_path = tmp_path / "m0010-down.db"
    config = make_config(db_path)
    command.upgrade(config, "0010")
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        with engine.begin() as conn:
            conn.execute(INSERT_DEPARTMENT, {"code": "OLD-1"})

        command.downgrade(config, "0009")

        assert "hr_sync_runs" not in inspect(engine).get_table_names()
        assert "source" not in read_department_columns(engine)
        with engine.connect() as conn:
            assert conn.execute(text("SELECT name FROM departments WHERE dept_code = 'OLD-1'")).scalar_one() == "OLD-1"
    finally:
        engine.dispose()
