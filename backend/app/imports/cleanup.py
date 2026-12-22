"""묵은 들여오기 지우기 — 만들지 않은 것은 7일 뒤 파일째(D65). 원래 Word(대외비)가 지울 때를 넘겨 남지 않게, 쓰는 사람이 없어도 시계로 돈다."""

import asyncio
import logging
from datetime import timedelta

from sqlalchemy import delete

from app import clock
from app.db import SessionLocal
from app.imports.models import WordImport

logger = logging.getLogger(__name__)

STALE_AFTER = timedelta(days=7)  # 화면 문구(rule.import_not_found)와 계약에도 적힌 날수다
PURGE_EVERY_SECONDS = 3600  # 지울 때에서 늦어지는 최대 시간


async def purge_stale_imports() -> int:
    """만들지 않은 채 STALE_AFTER가 지난 들여오기를 지우고 수를 돌려준다 — 그림까지(FK CASCADE)."""
    async with SessionLocal() as session:
        result = await session.execute(delete(WordImport).where(WordImport.state == "read", WordImport.created_at < clock.now() - STALE_AFTER))
        await session.commit()
    return int(result.rowcount or 0)  # type: ignore[attr-defined]  # DML 결과의 rowcount


async def run_import_cleanup_loop() -> None:
    """lifespan이 띄우는 고리 — 기동 때 한 번, 그 뒤 PURGE_EVERY_SECONDS마다. 끊기(CancelledError)로만 끝난다."""
    while True:
        try:
            if count := await purge_stale_imports():
                logger.info("stale word imports purged: %d", count, extra={"count": count})
        except Exception as exc:  # noqa: BLE001 -- 한 바퀴의 실패가 고리를 죽이지 않게(다음 바퀴에 다시)
            logger.warning("word import purge failed: %s", type(exc).__name__, extra={"error": type(exc).__name__})
        await asyncio.sleep(PURGE_EVERY_SECONDS)
