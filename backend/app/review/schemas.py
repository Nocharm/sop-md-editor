"""검토 API 입출력 꼴 — docs/architecture/review-api.md 그대로(tests/review/test_contract.py가 칸 이름을 대조한다). 글 위치는 UTF-16, 날짜는 KST."""

from datetime import date, datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field

from app.documents.models import Lang
from app.documents.schemas import DocumentRefOut
from app.review.access import ReviewAction, RoundAction
from app.review.models import RoundCloseReason, RoundState
from app.text_input import StoredText

MAX_REVIEWERS = 50  # 한 차수의 검토자 수
MAX_MAIL_CHARS = 2_000  # 요청 메일에 넣는 글


def _dedupe_reviewers(login_ids: list[str]) -> list[str]:
    """겹친 사람은 하나로(처음 나온 차례) — 한도는 그 뒤에 센다."""
    unique = list(dict.fromkeys(login_ids))
    if len(unique) > MAX_REVIEWERS:
        raise ValueError(f"must not list more than {MAX_REVIEWERS} reviewers")
    return unique


ReviewerIds = Annotated[list[Annotated[StoredText, Field(min_length=1, max_length=100)]], AfterValidator(_dedupe_reviewers)]
MailText = Annotated[StoredText, Field(max_length=MAX_MAIL_CHARS)]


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
