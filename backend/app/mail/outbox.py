"""메일 줄 쌓기 — queue_mail은 commit하지 않는다(부르는 쪽 트랜잭션에 함께 들어간다)."""

from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.dialects.postgresql import Insert as PostgresInsert
from sqlalchemy.dialects.sqlite import Insert as SqliteInsert
from sqlalchemy.ext.asyncio import AsyncSession

from app import clock
from app.mail.addresses import build_mail_address
from app.mail.models import DEFAULT_EXPIRY, MailKind, MailOutbox
from app.settings import settings

ERROR_MAIL_OFF = "mail_off"
ERROR_BAD_ADDRESS = "bad_address"
SUBJECT_MAX = 300  # 표 칸 길이 — 넘으면 자른다(제목은 앱이 짓는다)


@dataclass(frozen=True)
class QueuedMail:
    """queued=False면 같은 dedupe_key의 줄이 이미 있어 넣지 않았다 — id는 그 줄. state는 그 줄의 지금 상태."""

    id: int
    queued: bool
    state: str


async def queue_mail(
    session: AsyncSession,
    *,
    kind: MailKind,
    to_login: str,
    subject: str,
    body: str,
    dedupe_key: str | None = None,
    expires_in: timedelta = DEFAULT_EXPIRY,
) -> QueuedMail:
    """메일 한 통을 줄로 쌓는다. 꺼졌으면 skipped(mail_off), 주소로 쓸 수 없는 id면 skipped(bad_address) — 줄은 남긴다.

    expires_in 안에 못 보낸 줄은 보내지 않고 skipped 'expired'가 된다(기본 3일 — 마감 전날 알림처럼 때가 지나면 쓸모없는 메일은 짧게).
    commit은 부르는 쪽이 한다. 같은 dedupe_key가 이미 있으면 넣지 않는다 — 두 요청이 동시에 넣는 경합은 유일 제약 +
    ON CONFLICT DO NOTHING이 막는다(savepoint를 쓰지 않는다: sqlite 드라이버는 첫 문장이 SAVEPOINT면 RELEASE가 부르는 쪽
    트랜잭션을 확정해 버린다).
    """
    if dedupe_key is not None:
        existing = await _find_by_dedupe_key(session, dedupe_key)
        if existing is not None:
            return QueuedMail(existing.id, False, existing.state)

    now = clock.now()
    address: str | None = None
    state, last_error, next_attempt_at = "queued", None, now
    if not settings.is_mail_configured():
        state, last_error, next_attempt_at = "skipped", ERROR_MAIL_OFF, None
    else:
        address = build_mail_address(to_login, settings.read_mail_domain())
        if address is None:
            state, last_error, next_attempt_at = "skipped", ERROR_BAD_ADDRESS, None
    values = {
        "kind": kind,
        "to_login": to_login,
        "to_address": address,
        "subject": subject[:SUBJECT_MAX],
        "body": body,
        "dedupe_key": dedupe_key,
        "state": state,
        "attempts": 0,
        "next_attempt_at": next_attempt_at,
        "last_error": last_error,
        "expires_at": now + expires_in,
        "created_at": now,
        "sent_at": None,
    }

    if dedupe_key is None:
        row = MailOutbox(**values)
        session.add(row)
        await session.flush()
        return QueuedMail(row.id, True, state)

    insert_cls = _pick_insert(session)
    statement = insert_cls(MailOutbox).values(**values).on_conflict_do_nothing(index_elements=["dedupe_key"]).returning(MailOutbox.id)
    inserted_id = (await session.execute(statement)).scalar_one_or_none()
    if inserted_id is not None:
        return QueuedMail(inserted_id, True, state)
    existing = await _find_by_dedupe_key(session, dedupe_key)  # 사이에 다른 요청이 먼저 넣었다
    if existing is None:  # 그 요청이 롤백했다 — 거의 없는 틈이라 부르는 쪽이 다시 시도하게 올린다
        raise RuntimeError("mail dedupe conflict vanished")
    return QueuedMail(existing.id, False, existing.state)


def _pick_insert(session: AsyncSession) -> type[SqliteInsert] | type[PostgresInsert]:
    name = session.get_bind().dialect.name
    if name == "postgresql":
        return postgresql.insert  # type: ignore[return-value]
    if name == "sqlite":
        return sqlite.insert  # type: ignore[return-value]
    raise RuntimeError(f"unsupported database dialect: {name}")


async def _find_by_dedupe_key(session: AsyncSession, dedupe_key: str) -> MailOutbox | None:
    return await session.scalar(select(MailOutbox).where(MailOutbox.dedupe_key == dedupe_key))
