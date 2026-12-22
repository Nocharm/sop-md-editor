"""저장된 번역 확인 결과를 읽는다(D80) — 질의 하나로, 해시 열쇠로. 짝 보기 · 상태는 **지금 글의 영어 해시에 붙은 줄만**(옛 글의 줄이 쌓여도 읽는 양이 글 크기를 못 넘는다), 미리보기는 열린 의심만
읽는다(ok · 닫은 의심은 미리보기가 쓰지 않는다). DB를 읽으므로 순수 app.pairs 밖에 둔다."""

from collections.abc import Collection

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.models import AiPairCheck
from app.pairs.verdicts import HashKey, PairVerdict

_COLUMNS = (
    AiPairCheck.en_hash, AiPairCheck.ko_hash, AiPairCheck.id, AiPairCheck.verdict, AiPairCheck.en_word, AiPairCheck.ko_word, AiPairCheck.note_en,
    AiPairCheck.note_ko, AiPairCheck.dismissed_by, AiPairCheck.dismissed_at, AiPairCheck.prompt_version,
)  # 줄 전체가 아니라 필요한 칸만 — ORM 행을 만들지 않는다


async def load_verdicts(
    session: AsyncSession, document_id: int, *, en_hashes: Collection[str] | None = None, only_open: bool = False
) -> dict[HashKey, PairVerdict]:
    """(영어 글 해시, 한국어 글 해시) → 결과. en_hashes가 있으면 그 영어 글의 줄만(부르는 쪽이 한국어 쪽을 짝지을 때 열쇠가 안 맞는 줄은 쓰이지 않는다), only_open이면 닫지 않은 의심만."""
    query = select(*_COLUMNS).where(AiPairCheck.document_id == document_id)
    if en_hashes is not None:
        query = query.where(AiPairCheck.en_hash.in_(set(en_hashes)))
    if only_open:
        query = query.where(AiPairCheck.verdict != "ok", AiPairCheck.dismissed_by.is_(None))
    return {(row[0], row[1]): PairVerdict(*row[2:]) for row in await session.execute(query)}
