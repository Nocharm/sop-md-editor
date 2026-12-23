"""Alembic environment — async engine; URL from the run_migrations argument or settings."""
# 출처: sop-archivist backend/alembic/env.py (2026-12-21 복사 후 수정)
#
# alembic.ini의 설명은 여기에 적는다 — Alembic은 그 파일을 PC의 로케일로 읽어, 한국어 윈도우(cp949)에서는 한글 주석 하나로 backend가 뜨지 못한다.
# - 접속 URL은 ini에 두지 않는다: run_migrations(url) 인자 또는 settings.database_url(.env · compose 환경 변수). CLI는 backend/ 에서:
#     .venv/bin/alembic upgrade head
#     .venv/bin/alembic revision --autogenerate --rev-id 0002 -m "add xxx"   (리비전 id는 0002, 0003 ... 순번 문자열)
# - %(here)s = ini가 있는 폴더 — cwd와 무관하게 같은 경로로 풀리고, 그 폴더(backend/)를 sys.path 앞에 두어 아래의 `from app...`이 된다.
# - 로깅 설정은 CLI 실행에만 쓴다 — 앱 안에서 부르면 아래에서 건너뛴다.

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from app.ai import models as _ai_models  # noqa: F401  # Base.metadata에 표를 올린다
from app.documents import models as _document_models  # noqa: F401  # Base.metadata에 표를 올린다
from app.equis import models as _equis_models  # noqa: F401  # Base.metadata에 표를 올린다
from app.imports import models as _import_models  # noqa: F401  # Base.metadata에 표를 올린다
from app.mail import models as _mail_models  # noqa: F401  # Base.metadata에 표를 올린다
from app.media import models as _media_models  # noqa: F401  # Base.metadata에 표를 올린다
from app.models import Base
from app.pdf import models as _pdf_models  # noqa: F401  # Base.metadata에 표를 올린다
from app.review import models as _review_models  # noqa: F401  # Base.metadata에 표를 올린다
from app.templates import models as _template_models  # noqa: F401  # Base.metadata에 표를 올린다
from app.usage import models as _usage_models  # noqa: F401  # Base.metadata에 표를 올린다
from app.settings import settings

config = context.config

# 앱이 부른 경우(run_migrations)에는 uvicorn·루트 로거 설정을 덮어쓰지 않도록 건너뛴다.
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def get_url() -> str:
    # run_migrations(url)로 넘긴 값이 우선, 없으면 앱 설정(DATABASE_URL)
    return config.get_main_option("sqlalchemy.url") or settings.database_url


def run_migrations_offline() -> None:
    """Run migrations without a DB connection, emitting SQL to stdout."""
    context.configure(
        url=get_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,  # SQLite는 ALTER가 제한적이라 배치(테이블 재생성)로 렌더
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=True,  # SQLite는 ALTER가 제한적이라 배치(테이블 재생성)로 렌더
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    # 마이그레이션 전용 일회성 엔진 — 앱 엔진(app.db.engine)과 풀을 공유하지 않는다. 오류 메시지에 바인딩 값을 싣지 않는 것은 같다.
    connectable = create_async_engine(get_url(), poolclass=pool.NullPool, hide_parameters=True)

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations against a live DB (asyncio.run — call from a thread if a loop is running)."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
