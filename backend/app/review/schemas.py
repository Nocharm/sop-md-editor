"""검토 API 입출력 꼴 — docs/architecture/review-api.md 그대로(tests/review/test_contract.py가 칸 이름을 대조한다). 글 위치는 UTF-16, 날짜는 KST."""

from datetime import date, datetime
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, Field, StringConstraints, model_validator

from app.dialect import normalize_source
from app.documents.models import Lang
from app.documents.schemas import DocumentRefOut, TextEditOut
from app.review.access import MessageAction, ReviewAction, RoundAction, ThreadAction
from app.review.anchors import AnchorState, ApplyFailure, StaleReason, is_same_suggestion
from app.review.models import RoundCloseReason, RoundState, ThreadKind, ThreadState
from app.text_input import StoredText

MAX_REVIEWERS = 50  # 한 차수의 검토자 수
MAX_MAIL_CHARS = 2_000  # 요청 메일에 넣는 글
MAX_QUOTE_CHARS = 2_000  # 고른 글 — 넘으면 화면이 고르기 도구에서 알린다
MAX_SUGGESTION_CHARS = 4_000
MAX_MESSAGE_CHARS = 4_000  # 의견 · 답글 하나
MAX_CONTEXT_CHARS = 200  # 화면이 보내는 앞뒤 문맥 — 쪽마다 32자(anchors.CONTEXT_CHARS)를 보내고 찾는 데만 쓴다


def _dedupe_reviewers(login_ids: list[str]) -> list[str]:
    """겹친 사람은 하나로(처음 나온 차례) — 한도는 그 뒤에 센다."""
    unique = list(dict.fromkeys(login_ids))
    if len(unique) > MAX_REVIEWERS:
        raise ValueError(f"must not list more than {MAX_REVIEWERS} reviewers")
    return unique


ReviewerIds = Annotated[list[Annotated[StoredText, Field(min_length=1, max_length=100)]], AfterValidator(_dedupe_reviewers)]
MailText = Annotated[StoredText, Field(max_length=MAX_MAIL_CHARS)]
MessageText = Annotated[StoredText, StringConstraints(strip_whitespace=True, max_length=MAX_MESSAGE_CHARS)]
SuggestionText = Annotated[StoredText, Field(max_length=MAX_SUGGESTION_CHARS), AfterValidator(normalize_source)]  # 앞뒤 빈칸도 제안이라 떼지 않는다


class CreateRoundIn(BaseModel):
    reviewers: ReviewerIds
    due_on: date | None
    message: MailText
    send: bool  # 거짓이면 초안으로 둔다


class UpdateRoundIn(BaseModel):
    """보낸 칸만 고친다(model_fields_set) — 기본값은 쓰이지 않는다. due_on의 null은 비우기(초안만)다."""

    reviewers: ReviewerIds = []
    due_on: date | None = None
    message: MailText = ""


class RoundDoneIn(BaseModel):
    done: bool


class PersonOut(BaseModel):
    login_id: str
    name: str = ""  # 직원 행이 없으면 이름 · 부서 넷은 빈 글
    korean_name: str = ""
    department: str = ""
    korean_dept: str = ""


class ReviewerOut(BaseModel):
    person: PersonOut
    requested_at: datetime | None
    done_at: datetime | None


class RoundOut(BaseModel):
    id: int
    no: int
    state: RoundState
    due_on: date | None
    message: str
    reviewers: list[ReviewerOut]
    created_by: PersonOut
    created_at: datetime
    sent_by: PersonOut | None
    sent_at: datetime | None
    closed_by: PersonOut | None
    closed_at: datetime | None
    closed_reason: RoundCloseReason | None
    actions: list[RoundAction]


class OverviewOut(BaseModel):
    rounds: list[RoundOut]  # 새 차수부터
    actions: list[ReviewAction]
    open_counts: dict[Lang, int]
    is_mail_on: bool
    review_url: str | None


class AssignedRoundOut(BaseModel):
    id: int
    no: int
    due_on: date
    sent_at: datetime


class AssignedOut(BaseModel):
    revision_id: int
    document: DocumentRefOut
    seq: int
    rev: str | None
    langs: list[Lang]
    round: AssignedRoundOut
    requested_by: PersonOut
    done_at: datetime | None


class AnchorIn(BaseModel):
    """미리보기에서 고른 글 — 자리는 화면이 본 블록 글 안의 UTF-16. 고른 글이 비면 블록 전체다."""

    block_id: Annotated[StoredText, Field(min_length=1, max_length=20)]
    quote: Annotated[StoredText, Field(max_length=MAX_QUOTE_CHARS)]
    prefix: Annotated[StoredText, Field(max_length=MAX_CONTEXT_CHARS)]
    suffix: Annotated[StoredText, Field(max_length=MAX_CONTEXT_CHARS)]
    start: int = Field(ge=0)


class CreateThreadIn(BaseModel):
    lang: Lang
    kind: Literal["comment", "suggestion"]
    anchor: AnchorIn | None  # null이면 문서 전체 의견
    suggestion_text: SuggestionText | None  # 고침 제안만 — 빈 글은 지우자는 제안
    body: MessageText  # 고침 제안이면 비어도 된다(까닭은 선택)

    @model_validator(mode="after")
    def _check_kind(self) -> Self:
        if self.kind == "comment":
            if not self.body:
                raise ValueError("a comment needs a body")
            if self.suggestion_text is not None:
                raise ValueError("a comment has no suggestion_text")
        elif self.anchor is None or not self.anchor.quote:
            raise ValueError("a suggestion needs selected text")
        elif self.suggestion_text is None or is_same_suggestion(self.anchor.quote, self.suggestion_text):
            raise ValueError("a suggestion needs a suggestion_text that differs from the selected text")
        return self


class ReplyIn(BaseModel):
    body: Annotated[MessageText, Field(min_length=1)]


class UpdateMessageIn(BaseModel):
    body: MessageText
    suggestion_text: SuggestionText | None = None  # 제안의 본문을 고칠 때만


class RejectIn(BaseModel):
    body: MessageText = ""  # 까닭 — 답글로 남는다


class ResolveIn(BaseModel):
    applied: bool  # 참이면 "반영함" — 다른 언어에 따라 고칠 것이 생긴다
    body: MessageText = ""


class UnacceptIn(BaseModel):
    version: int = Field(ge=1)  # 화면이 가진 저장된 원문의 version


class AcceptIn(UnacceptIn):
    suggestion_text: SuggestionText  # 작성자가 화면에서 본 제안 글 — 그 사이 검토자가 고친 글이 모르게 들어가지 않게


class ThreadAnchorOut(BaseModel):
    state: AnchorState
    reason: StaleReason | None
    block_id: str | None
    block_line: int | None
    text_start: int | None
    text_end: int | None
    source_from: int | None
    source_to: int | None


class MessageOut(BaseModel):
    id: int
    author: PersonOut
    body: str
    created_at: datetime
    edited_at: datetime | None
    actions: list[MessageAction]


class ThreadOriginOut(BaseModel):
    thread_id: int
    lang: Lang
    quote: str
    suggestion_text: str | None
    is_undone: bool


class ThreadOut(BaseModel):
    id: int
    revision_id: int
    lang: Lang
    kind: ThreadKind
    state: ThreadState
    round_no: int | None
    anchor: ThreadAnchorOut
    quote: str
    suggestion_text: str | None
    apply_blocked: ApplyFailure | None
    is_applied: bool
    origin: ThreadOriginOut | None
    created_by: PersonOut
    created_at: datetime
    closed_by: PersonOut | None
    closed_at: datetime | None
    messages: list[MessageOut]
    actions: list[ThreadAction]


class ThreadsOut(BaseModel):
    versions: dict[Lang, int]
    threads: list[ThreadOut]


class AppliedOut(BaseModel):
    thread: ThreadOut
    version: int
    edits: list[TextEditOut]  # 보낸 version의 저장된 글 기준
    saved_at: datetime


class DeletedMessageOut(BaseModel):
    thread: ThreadOut | None  # 본문을 지우면 의견째 — null
