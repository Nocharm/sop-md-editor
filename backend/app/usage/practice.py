"""센 요청이 연습 문서(설계 §15 S36)에 한 일인가 — 길에 적힌 id로 그 문서를 읽는다. 답이 나간 뒤에 부르므로 요청은 기다리지 않는다."""

import logging
from collections.abc import Mapping
from typing import Any

from sqlalchemy import Select, select

from app.ai.models import AiPairCheck
from app.db import SessionLocal
from app.documents.models import Document, Revision
from app.review.models import ReviewMessage, ReviewThread

logger = logging.getLogger(__name__)

_OF_REVISION = select(Document.practice_of).join(Revision, Revision.document_id == Document.id)
_OF_THREAD = _OF_REVISION.join(ReviewThread, ReviewThread.revision_id == Revision.id)
# 길에 적힌 이름 → (그 문서의 practice_of를 읽는 질의, 그 id의 칸) — features.py의 라우트가 쓰는 이름 모두(tests/usage/test_features.py가 본다)
DOCUMENT_BY_PARAM: Mapping[str, tuple[Select[tuple[str | None]], Any]] = {
    "revision_id": (_OF_REVISION, Revision.id),
    "thread_id": (_OF_THREAD, ReviewThread.id),
    "message_id": (_OF_THREAD.join(ReviewMessage, ReviewMessage.thread_id == ReviewThread.id), ReviewMessage.id),
    "check_id": (select(Document.practice_of).join(AiPairCheck, AiPairCheck.document_id == Document.id), AiPairCheck.id),
}


async def is_about_practice(path_params: Mapping[str, Any]) -> bool:
    """방금 지운 글은 어느 문서였는지 모르고, 못 읽은 것도 여느 때처럼 센다(답은 이미 나갔다)."""
    name = next((name for name in DOCUMENT_BY_PARAM if name in path_params), None)
    if name is None:
        return False
    query, column = DOCUMENT_BY_PARAM[name]
    try:
        async with SessionLocal() as session:
            return await session.scalar(query.where(column == int(path_params[name]))) is not None
    except Exception as exc:  # noqa: BLE001 -- 세기의 실패가 이미 나간 답을 오류로 만들지 않게
        logger.warning("usage lookup failed: %s", type(exc).__name__, extra={"error": type(exc).__name__})
        return False
