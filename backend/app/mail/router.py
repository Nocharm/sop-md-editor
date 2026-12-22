"""관리자 메일 API — 최근 메일 줄 목록(본문 · 주소 없이) · 시험 메일 한 통 · 실패한 줄 다시 보내기. 전부 시스템 관리자만."""

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import as_kst
from app.db import get_session
from app.errors import raise_rule
from app.ids import PathId
from app.mail.addresses import build_app_link, build_mail_address
from app.mail.models import DEFAULT_EXPIRY, MailOutbox
from app.mail.outbox import queue_mail
from app import clock
from app.settings import settings
from app.sysadmin import require_sysadmin

router = APIRouter(prefix="/api/admin/mail", tags=["admin-mail"])

LIST_LIMIT_DEFAULT = 50
LIST_LIMIT_MAX = 200


class MailRowOut(BaseModel):
    """받는 주소 · 본문은 싣지 않는다 — 받는 사람은 로그인 id만."""

    id: int
    kind: str
    to_login: str
    subject: str
    state: str
    attempts: int
    last_error: str | None
    created_at: datetime
    sent_at: datetime | None
    next_attempt_at: datetime | None
    can_retry: bool  # 다시 보내기 단추를 그릴지 — 판정은 _can_retry 하나(retry_mail이 같은 것을 본다)


class MailListOut(BaseModel):
    """configured: 메일이 켜졌다. missing: 비어 있는 env 이름, problems: 채워졌지만 쓸 수 없는 설정의 짧은 코드(값은 없다)."""

    configured: bool
    missing: list[str]
    problems: list[str]
    mails: list[MailRowOut]


class MailTestOut(BaseModel):
    id: int
    state: str


def _can_retry(row: MailOutbox) -> bool:
    return row.state in ("failed", "skipped")


def _as_row_out(row: MailOutbox) -> MailRowOut:
    return MailRowOut(
        id=row.id,
        kind=row.kind,
        to_login=row.to_login,
        subject=row.subject,
        state=row.state,
        attempts=row.attempts,
        last_error=row.last_error,
        created_at=as_kst(row.created_at),
        sent_at=None if row.sent_at is None else as_kst(row.sent_at),
        next_attempt_at=None if row.next_attempt_at is None else as_kst(row.next_attempt_at),
        can_retry=_can_retry(row),
    )


@router.get("", response_model=MailListOut)
async def list_mails(
    limit: int = Query(LIST_LIMIT_DEFAULT, ge=1, le=LIST_LIMIT_MAX),
    _login_id: str = Depends(require_sysadmin),
    session: AsyncSession = Depends(get_session),
) -> MailListOut:
    rows = await session.scalars(select(MailOutbox).order_by(MailOutbox.id.desc()).limit(limit))
    return MailListOut(
        configured=settings.is_mail_configured(),
        missing=settings.list_missing_mail_settings(),
        problems=settings.list_mail_problems(),
        mails=[_as_row_out(row) for row in rows],
    )


@router.post("/test", status_code=202, response_model=MailTestOut)
async def send_test_mail(login_id: str = Depends(require_sysadmin), session: AsyncSession = Depends(get_session)) -> MailTestOut:
    """부른 관리자 자신에게 시험 메일 한 통 — 회사에서 SMTP를 처음 켤 때 검토 차수 없이 확인한다. state가 skipped면 주소로 쓸 수 없는 id."""
    if not settings.is_mail_configured():
        raise_rule(409, "mail_not_configured")
    link = build_app_link("/") or ""
    queued = await queue_mail(
        session,
        kind="test",
        to_login=login_id,
        subject="[SOP MD Editor] 메일 시험 / Mail test",
        body=(
            "SOP 마크다운 편집기에서 보낸 시험 메일입니다. 이 메일이 보이면 메일 보내기가 켜진 것입니다.\n"
            "이 메일에 회신하지 마세요.\n\n"
            "This is a test mail from the SOP Markdown Editor. If you can read it, outgoing mail works.\n"
            "Please do not reply.\n\n"
            f"{link}\n"
        ),
    )
    await session.commit()
    return MailTestOut(id=queued.id, state=queued.state)


@router.post("/{mail_id}/retry", status_code=202, response_model=MailTestOut)
async def retry_mail(mail_id: PathId, _login_id: str = Depends(require_sysadmin), session: AsyncSession = Depends(get_session)) -> MailTestOut:
    """failed · skipped 줄을 다시 보낼 줄로 — 회사에서 SMTP 설정을 고친 뒤 실패한 요청 메일을 되살린다(시도 0, 묵은 기한 다시)."""
    row = await session.get(MailOutbox, mail_id)
    if row is None:
        raise_rule(404, "mail_not_found")
    if not settings.is_mail_configured():
        raise_rule(409, "mail_not_configured")
    if not _can_retry(row):
        raise_rule(409, "mail_not_retryable", state=row.state)
    now = clock.now()
    address = build_mail_address(row.to_login, settings.read_mail_domain())
    row.to_address = address
    row.attempts = 0
    row.expires_at = now + DEFAULT_EXPIRY
    if address is None:  # 로그인 id가 주소로 쓸 수 없는 글이면 다시 해도 같다
        row.state, row.next_attempt_at, row.last_error = "skipped", None, "bad_address"
    else:
        row.state, row.next_attempt_at, row.last_error = "queued", now, None
    await session.commit()
    return MailTestOut(id=row.id, state=row.state)
