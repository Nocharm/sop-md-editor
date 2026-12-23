"""AI API 입출력 꼴 — docs/architecture/ai-api.md 그대로(tests/ai/test_contract.py가 칸 이름을 대조한다)."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.ai.replies import DraftFailure
from app.ai.targets import MAX_BATCH_PIECES, MAX_CHECK_PAIRS
from app.documents.models import Lang
from app.pairs.schemas import PairRowOut, TextHash
from app.text_input import StoredText

MAX_RUN_CHARS = 40  # 화면이 만든 임의 글(한 번 돌리기의 이름)
MAX_SETTLED_BLOCKS = 2_000  # 한 번에 확인 · 버릴 블록 수 — "이 장 확인"이 보내는 것(1,700행 문서의 한 장보다 넉넉하게)

BlockId = Annotated[StoredText, Field(min_length=1, max_length=20)]


class DraftStateOut(BaseModel):
    lang: Lang
    blocks: int
    batches: list[list[str]]


class CheckStateOut(BaseModel):
    """번역 확인 — 본 짝(의심이 없는 것도) · 닫지 않은 의심 · 아직 안 본 짝의 묶음(물을 수 있는 사람에게만)."""

    seen: int = 0
    suspects: int = 0
    unseen: int = 0  # 권한과 상관없이 센 안 본 짝 — batches가 비어도 "다 봤다"와 "이제 물을 수 없다"를 가른다
    skipped: dict[str, int] = {}  # 묻지 않는 짝의 수 — missing · same_text · other_kind · other_shape · draft · too_long, 0인 까닭은 없다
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


class CheckIn(BaseModel):
    block_ids: Annotated[list[BlockId], Field(min_length=1, max_length=MAX_CHECK_PAIRS)]  # 서버가 나눠 준 한 묶음


class DismissIn(BaseModel):
    dismissed: bool  # 참이면 "문제없음"으로 닫고 거짓이면 되돌린다


class DismissedOut(BaseModel):
    rows: list[PairRowOut]  # 그 의심이 선 행 모두 — 글이 같은 짝이 여럿이면 여럿
    state: AiStateOut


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


class BothLangsOut(BaseModel):
    ko: str
    en: str


class ReportFixOut(BaseModel):
    """한 문단의 수정안 — 앱이 얹어 보고 알린 문제가 사라진 것만. texts를 그대로 조각 고치기(PUT …/pieces)에 보낼 수 있다."""

    block_id: str
    lang: Lang
    hash: str
    partner_hash: str
    note: BothLangsOut
    before: list[str]
    texts: list[str]


class TermPlaceOut(BaseModel):
    block_id: str
    en: str
    number: str  # 든 조항의 번호


class ReportTermOut(BaseModel):
    ko: str
    en: list[str]
    places: list[TermPlaceOut]


class ReportHelpOut(BaseModel):
    summary: BothLangsOut | None
    fixes: list[ReportFixOut]
    terms: list[ReportTermOut]
    failed: Literal["timeout", "refused", "bad_reply"] | None  # 물음 하나를 못 받은 까닭 — 나머지는 들어 있다
