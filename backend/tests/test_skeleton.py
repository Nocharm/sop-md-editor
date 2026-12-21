"""Skeleton checks — health, sqlite foreign keys, models vs migrations."""

import asyncio

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.db import SessionLocal, engine
from app.errors import raise_rule
from app.models import Base


async def _read_pragma(name: str) -> int:
    async with SessionLocal() as session:
        return (await session.execute(text(f"PRAGMA {name}"))).scalar_one()


def _diff(connection: Connection) -> list:
    return compare_metadata(MigrationContext.configure(connection), Base.metadata)


async def _compare_metadata() -> list:
    async with engine.connect() as connection:
        return await connection.run_sync(_diff)


def test_health(client: TestClient) -> None:
    assert client.get("/api/health").json() == {"status": "ok"}


def test_sqlite_foreign_keys_on(client: TestClient) -> None:
    assert asyncio.run(_read_pragma("foreign_keys")) == 1


def test_models_match_migrations(client: TestClient) -> None:
    assert asyncio.run(_compare_metadata()) == []


def test_raise_rule_detail() -> None:
    try:
        raise_rule(409, "demo", n=1)
    except HTTPException as exc:
        assert (exc.status_code, exc.detail) == (409, {"code": "demo", "n": 1})
    else:
        raise AssertionError("raise_rule did not raise")
