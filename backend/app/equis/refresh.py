"""EQUIS 결과 새로 고치기 고리 — 5분마다, 다시 물을 때가 된 문서 번호를 한 바퀴에 20개까지 하나씩 묻는다.

기다리는 사람이 없는 일이라 웹훅을 몰아 부르지 않고, 연달아 세 번 실패하면 그 바퀴를 끝낸다. 문서를 저장하거나 확정하는 길은 이 고리를 부르지 않는다 — 새 번호는 다음 바퀴가 찾는다.
"""

import asyncio
import logging
from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app import clock
from app.db import SessionLocal
from app.equis.models import EquisLookup
from app.equis.service import RECENT, load_document_numbers, load_lookups, lookup_now, read_asked_at

logger = logging.getLogger(__name__)

ROUND_EVERY_SECONDS = 300.0
ROUND_LIMIT = 20  # 한 바퀴에 묻는 번호 수 — 모두 새 번호여도 한 시간에 240개
MAX_FAILURES_IN_A_ROW = 3  # 웹훅이 답하지 않으면 번호마다 10초다 — 스무 번 기다리지 않는다
# 아래 둘을 줄여도 더 새것이 오지는 않는다 — 읽는 표가 EQUIS가 아니라 데이터 창고(EDW)의 사본이라, 창고에 실릴 때 바뀐다
REFRESH_AFTER = timedelta(hours=24)
WAITING_REFRESH_AFTER = timedelta(hours=1)  # 마지막 판이 확정된 문서 — 누가 EQUIS의 승인을 기다린다
RETRY_FAILED_AFTER = RECENT  # 더 짧게 하면 lookup_now가 받아 둔 실패를 그대로 돌려주어 묻지 않는다


def is_due(lookup: EquisLookup | None, moment: datetime, *, is_waiting: bool) -> bool:
    """다시 물을 때인가 — 판정은 여기 한 곳. is_waiting은 그 번호의 문서가 승인을 기다리는 중인가."""
    if lookup is None:
        return True
    age = moment - read_asked_at(lookup)
    if lookup.state == "unavailable":
        return age > RETRY_FAILED_AFTER
    return age > (WAITING_REFRESH_AFTER if is_waiting else REFRESH_AFTER)


async def list_due_numbers(session: AsyncSession, moment: datetime) -> list[str]:
    """이번 바퀴에 물을 번호 — 승인을 기다리는 문서 먼저, 그 안에서 물은 적 없는 것, 물은 지 오래된 것 차례."""
    numbers = await load_document_numbers(session)
    lookups = await load_lookups(session, numbers)
    due = [number for number, is_waiting in numbers.items() if is_due(lookups.get(number), moment, is_waiting=is_waiting)]

    def get_order(number: str) -> tuple[bool, bool, datetime]:
        lookup = lookups.get(number)
        return not numbers[number], lookup is not None, moment if lookup is None else read_asked_at(lookup)

    return sorted(due, key=get_order)[:ROUND_LIMIT]


async def refresh_due_numbers() -> int:
    """한 바퀴 — 물은 번호 수를 돌려준다."""
    async with SessionLocal() as session:
        numbers = await list_due_numbers(session, clock.now())
    asked = failures = 0
    for number in numbers:
        lookup = await lookup_now(number)
        asked += 1
        failures = failures + 1 if lookup.state == "unavailable" else 0
        if failures == MAX_FAILURES_IN_A_ROW:
            logger.warning("EQUIS refresh stopped after %d failures in a row: %d left", failures, len(numbers) - asked, extra={"left": len(numbers) - asked})
            break
    return asked


async def run_equis_refresh_loop() -> None:
    """lifespan이 EQUIS 조회가 켜졌을 때만 띄우는 고리 — 기동 때 한 번, 그 뒤 ROUND_EVERY_SECONDS마다. 끊기(CancelledError)로만 끝난다."""
    while True:
        try:
            if asked := await refresh_due_numbers():
                logger.info("EQUIS refresh done: asked=%d", asked, extra={"asked": asked})
        except Exception as exc:  # noqa: BLE001 -- 한 바퀴의 실패가 고리를 죽이지 않게(다음 바퀴에 다시)
            logger.warning("EQUIS refresh failed: %s", type(exc).__name__, extra={"error": type(exc).__name__})
        await asyncio.sleep(ROUND_EVERY_SECONDS)
