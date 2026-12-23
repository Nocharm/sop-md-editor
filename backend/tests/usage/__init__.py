"""사용량 시험 도우미 — 멈춘 시계와 usage_days의 줄."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.db import SessionLocal
from app.usage.models import UsageDay
from tests.documents import run_async


@dataclass
class FakeClock:
    """app.clock.now를 갈음하는 멈춘 시계."""

    at: datetime

    def __call__(self) -> datetime:
        return self.at

    def move(self, **delta: float) -> None:
        self.at += timedelta(**delta)


async def clear_usage() -> None:
    async with SessionLocal() as session:
        await session.execute(delete(UsageDay))
        await session.commit()


def read_rows(client: TestClient) -> dict[tuple[date, str, str], int]:
    async def work() -> dict[tuple[date, str, str], int]:
        async with SessionLocal() as session:
            return {(row.day, row.login_id, row.feature): row.uses for row in await session.scalars(select(UsageDay))}

    return run_async(client, work)
