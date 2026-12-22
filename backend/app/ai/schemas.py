"""AI API 입출력 꼴 — docs/architecture/ai-api.md 그대로(tests/ai/test_contract.py가 칸 이름을 대조한다)."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.ai.replies import DraftFailure
from app.ai.targets import MAX_BATCH_PIECES
from app.documents.models import Lang
from app.pairs.schemas import PairRowOut
from app.text_input import StoredText

MAX_RUN_CHARS = 40  # 화면이 만든 임의 글(한 번 돌리기의 이름)
MAX_SETTLED_BLOCKS = 2_000  # 한 번에 확인 · 버릴 블록 수 — "이 장 확인"이 보내는 것(1,700행 문서의 한 장보다 넉넉하게)

BlockId = Annotated[StoredText, Field(min_length=1, max_length=20)]
TextHash = Annotated[StoredText, Field(max_length=64)]


class DraftStateOut(BaseModel):
    lang: Lang
    blocks: int
    batches: list[list[str]]


class CheckStateOut(BaseModel):
    """번역 확인(A6)이 채운다."""

    seen: int = 0
    suspects: int = 0
    batches: list[list[str]] = []


class AiStateOut(BaseModel):
    is_on: bool
    can_check: bool
    drafts: list[DraftStateOut]
    check: CheckStateOut


class DraftIn(BaseModel):
    lang: Lang
    block_ids: Annotated[list[BlockId], Field(min_length=1, max_length=MAX_BATCH_PIECES)]  # 서버가 나눠 준 한 묶음 — 블록마다 조각이 하나는 있다
    run: Annotated[StoredText, Field(min_length=1, max_length=MAX_RUN_CHARS)]


class DraftFailureOut(BaseModel):
    block_id: str
    reason: DraftFailure


class AiRunOut(BaseModel):
    rows: list[PairRowOut]
    failed: list[DraftFailureOut]
    state: AiStateOut


class SettledBlockIn(BaseModel):
    """화면에서 나란히 읽은 두 글의 해시 — 한쪽이라도 그 뒤로 바뀌었으면 그 블록은 확인하지도 버리지도 않는다."""

    block_id: BlockId
    hash: TextHash
    partner_hash: TextHash | None  # 다른 언어의 글, 그 언어에 없는 블록이면 null — 빠뜨리면 422(한쪽만 보고 확인하는 화면이 없게)


class SettleDraftsIn(BaseModel):
    action: Literal["confirm", "discard"]
    blocks: Annotated[list[SettledBlockIn], Field(min_length=1, max_length=MAX_SETTLED_BLOCKS)]


class SettledDraftsOut(BaseModel):
    rows: list[PairRowOut]
    changed: list[str]
    state: AiStateOut
