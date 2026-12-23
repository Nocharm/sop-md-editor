"""리비전 0019 — 원래 Word 곁의 출력물 PDF 칸 셋. 전에 들여온 줄은 출력물이 없는 것이고, 내려도 원래 Word는 남는다."""

from pathlib import Path

from alembic import command
from sqlalchemy import create_engine, inspect, text

from tests.hr.test_migration_0010 import make_config
from tests.imports.test_migration_0017 import insert_import

PRINT_COLUMNS = {"print_data", "print_name", "print_size"}


def test_upgrade_adds_an_empty_place_for_the_pdf_and_downgrade_keeps_the_word(tmp_path: Path) -> None:
    db_path = tmp_path / "m0019.db"
    config = make_config(db_path)
    command.upgrade(config, "0018")
    engine = create_engine(f"sqlite:///{db_path}")
    try:
        insert_import(engine, 1, "read", None)

        command.upgrade(config, "0019")

        with engine.begin() as conn:
            assert conn.execute(text("SELECT data, print_data, print_name, print_size FROM word_imports")).one() == (b"abc", None, None, None)
            conn.execute(text("UPDATE word_imports SET print_data = x'25504446', print_name = 'a.pdf', print_size = 4"))

        command.downgrade(config, "0018")

        assert PRINT_COLUMNS.isdisjoint({column["name"] for column in inspect(engine).get_columns("word_imports")})
        with engine.connect() as conn:
            assert conn.execute(text("SELECT data FROM word_imports")).scalar() == b"abc"
        command.upgrade(config, "0019")
        assert PRINT_COLUMNS <= {column["name"] for column in inspect(engine).get_columns("word_imports")}
    finally:
        engine.dispose()
