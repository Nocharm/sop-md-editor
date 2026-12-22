"""저장된 번역 확인 결과를 한 번에 읽는다(D80) — 문서 하나의 줄 모두를 질의 하나로 읽어 해시 열쇠로 둔다. 짝 보기 · 상태 · 미리보기가 1,700행에서도 행마다 묻지 않는다. DB를 읽으므로 순수 app.pairs 밖에 둔다."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.models import AiPairCheck
from app.pairs.verdicts import HashKey, PairVerdict


async def load_verdicts(session: AsyncSession, document_id: int) -> dict[HashKey, PairVerdict]:
    """문서의 결과 모두 — (영어 글 해시, 한국어 글 해시) → 결과. 옛 판의 글에 붙은 줄도 든다(그 글이 다시 나오면 다시 쓰이게)."""
    query = select(AiPairCheck).where(AiPairCheck.document_id == document_id).execution_options(populate_existing=True)
    return {
        (row.en_hash, row.ko_hash): PairVerdict(row.id, row.verdict, row.en_word, row.ko_word, row.note_en, row.note_ko, row.dismissed_by, row.dismissed_at)
        for row in await session.scalars(query)
    }
