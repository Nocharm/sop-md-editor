"""검토 메일 일(D39) — 요청 메일 쌓기 · 알림 묶음 · 마감 전날 알림 · 고리. 글은 mail_texts가 짓고 줄은 app.mail.outbox.queue_mail로 넣기만 한다(보내기 · 다시 시도는 app.mail.sender).

묶음은 알림 줄의 sent_at과 queue_mail이 같은 트랜잭션이라 두 번 나가지도 빠지지도 않는다. 사람마다 commit해 한 사람의 실패가 나머지를 막지 않는다.
묶음과 마감 알림은 사람마다 끌 수 있고(설정 — app/preferences.py), 끈 사람에게 보내지 않는 것과 다시 켠 사람에게 그동안의 것을 몰아 보내지 않는 것은 여기서만 정한다. 요청 메일은 끌 수 없다.
로그는 id · 수 · 예외 클래스 이름만 — 글 · 주소는 남기지 않는다.
"""

import asyncio
import logging
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import clock
from app.db import SessionLocal
from app.directory import load_employees
from app.documents.models import Document, Revision, RevisionSource
from app.documents.practice import IS_REAL, is_practice_revision
from app.mail.addresses import build_app_link
from app.mail.models import DEFAULT_EXPIRY, MailOutbox
from app.mail.outbox import queue_mail
from app.models import Employee
from app.preferences import MailSwitch, load_mail_switches
from app.review.mail_texts import DigestDoc, DigestLine, DocInfo, PersonNames, build_digest_mail, build_due_mail, build_request_mail
from app.review.models import ReviewMessage, ReviewNotice, ReviewRound, ReviewRoundReviewer, ReviewThread
from app.settings import settings

logger = logging.getLogger(__name__)

LOOP_INTERVAL_SECONDS = 60.0
DUE_HOUR_KST = 9  # 마감 전날 알림 시각
STALE_NOTICE = DEFAULT_EXPIRY  # 이보다 묵은 알림은 보내지 않고 닫는다 — 메일이 한참 꺼졌다 켜질 때 지난 일이 한꺼번에 나가지 않게(메일 줄과 같은 3일)
NOTICE_KEEP = timedelta(days=30)  # 보낸 알림 줄을 남겨 두는 기간 — 지난 일을 볼 일이 없다


@dataclass(frozen=True)
class RevisionMeta:
    """메일 한 통에 필요한 판의 사실 — 문서 글과 링크 재료."""

    revision_id: int
    document_id: int
    info: DocInfo
    authors: frozenset[str]

    def build_link(self, *, as_author: bool, lang: str | None = None) -> str | None:
        """작성자는 편집 화면, 검토자는 검토 화면. lang이 없으면 쿼리 없이 — 화면이 쓰는 사람의 화면 언어로 연다(묶음만 의견이 달린 언어를 준다)."""
        base = f"/documents/{self.document_id}/revisions/{self.revision_id}"
        return build_app_link(f"{base}{'' if as_author else '/review'}" + (f"?lang={lang}" if lang else ""))


async def queue_review_requests(session: AsyncSession, review_round: ReviewRound, reviewers: Sequence[ReviewRoundReviewer], *, asker_login: str) -> None:
    """사람마다 요청 메일 한 통. 줄이 정말 쌓인 사람만 requested_at을 채운다 — 메일이 꺼졌거나 주소가 안 되면 비워 두어 화면이 링크를 직접 알리게 한다.
    dedupe_key는 쓰지 않는다(사람이 누른 일이라 다시 보내기도 한 통이다). commit은 부르는 쪽."""
    if not reviewers or review_round.due_on is None:
        return
    meta = (await load_revision_metas(session, [review_round.revision_id]))[review_round.revision_id]
    asker = (await load_names(session, [asker_login]))[asker_login]
    for reviewer in reviewers:
        mail = build_request_mail(
            doc=meta.info, asker=asker, due_on=review_round.due_on, message=review_round.message, link=meta.build_link(as_author=False)
        )
        queued = await queue_mail(session, kind="review_request", to_login=reviewer.login_id, subject=mail.subject, body=mail.body)
        if queued.queued and queued.state == "queued":
            reviewer.requested_at = clock.now()


async def send_review_digests(session: AsyncSession) -> int:
    """아직 안 보낸 알림을 받는 사람마다 모아, 가장 오래된 줄이 REVIEW_DIGEST_MINUTES를 넘겼으면 그 사람의 쌓인 것 전부를 한 통으로. 보낸 통 수."""
    moment = clock.now()
    window = timedelta(minutes=max(settings.review_digest_minutes, 0))
    query = select(ReviewNotice.to_login, func.min(ReviewNotice.created_at)).where(ReviewNotice.sent_at.is_(None)).group_by(ReviewNotice.to_login)
    oldest = [(login_id, created_at) for login_id, created_at in (await session.execute(query)).tuples()]
    sent = 0
    for login_id in sorted(login_id for login_id, created_at in oldest if moment - clock.as_kst(created_at) >= window):
        try:
            sent += await _send_digest_to(session, login_id, moment)
            await session.commit()
        except Exception as exc:  # noqa: BLE001 -- 한 사람의 실패(줄은 그대로 남아 다음 바퀴에 다시)가 나머지를 막지 않게
            await session.rollback()
            logger.warning("review digest failed: %s", type(exc).__name__, extra={"error": type(exc).__name__})
    return sent


async def send_review_due_mails(session: AsyncSession) -> int:
    """열린 차수에서 '검토 끝'을 안 누른 검토자에게 마감 전날 09:00(KST)부터 마감일이 끝나기 전까지 한 통 — 서버가 꺼져 있었으면 따라잡는다.
    그 09:00보다 늦게 부탁받은 사람은 뺀다(부탁 메일과 거의 같이 가지 않게). 같은 마감일은 dedupe_key가 한 통으로 막고, 마감일이 바뀌면 새 날짜로 다시."""
    moment = clock.now()
    today = moment.date()
    targets = await _list_due_targets(session, moment, today)
    sent = 0
    for target in targets:
        try:
            sent += await _queue_due_mail(session, target, moment, today)
            await session.commit()
        except Exception as exc:  # noqa: BLE001 -- 한 사람의 실패가 나머지를 막지 않게(dedupe가 없으면 다음 바퀴에 다시)
            await session.rollback()
            logger.warning("review due mail failed: %s", type(exc).__name__, extra={"error": type(exc).__name__, "round_id": target.round_id})
    return sent


async def queue_changed_due_mails(session: AsyncSession, review_round: ReviewRound, *, skip: Collection[str]) -> int:
    """열린 차수의 마감이 바뀌었고 새 마감의 알림 때(전날 09:00)가 이미 지났으면, 안 끝낸 검토자에게 같은 dedupe_key로 그 자리에서 쌓는다 —
    아니면 아무도 새 마감을 메일로 듣지 못한다. 때가 아직이면 고리가 때에 보낸다. 방금 부탁받은 사람(skip)은 요청 메일이 새 마감을 말했다. commit은 부르는 쪽."""
    if review_round.due_on is None or not settings.is_mail_configured() or await is_practice_revision(session, review_round.revision_id):
        return 0
    moment = clock.now()
    trigger, end = build_due_window(review_round.due_on)
    if not trigger <= moment < end:
        return 0
    query = select(ReviewRoundReviewer.login_id).where(ReviewRoundReviewer.round_id == review_round.id, ReviewRoundReviewer.done_at.is_(None))
    login_ids = list(await session.scalars(query.order_by(ReviewRoundReviewer.id)))
    switches = await load_mail_switches(session, "is_due_mail_on", login_ids)
    sent = 0
    for login_id in login_ids:
        if login_id not in skip and switches[login_id].is_on:  # 지금 바뀐 마감이라 켜기 전의 일이 아니다
            target = DueTarget(review_round.id, review_round.revision_id, review_round.due_on, login_id)
            sent += await _queue_due_mail(session, target, moment, moment.date(), is_changed=True)
    return sent


async def purge_sent_notices(session: AsyncSession) -> int:
    """보낸 지 NOTICE_KEEP이 지난 알림 줄을 지운다."""
    result = await session.execute(delete(ReviewNotice).where(ReviewNotice.sent_at.is_not(None), ReviewNotice.sent_at < clock.now() - NOTICE_KEEP))
    await session.commit()
    return result.rowcount or 0  # type: ignore[attr-defined]


async def run_review_mail_round() -> None:
    """한 바퀴 — 일마다 따로 세션을 열고, 하나가 죽어도 나머지는 돈다. 로그는 예외 클래스 이름만."""
    for job in (send_review_digests, send_review_due_mails, purge_sent_notices):
        try:
            async with SessionLocal() as session:
                await job(session)
        except Exception as exc:  # noqa: BLE001 -- 한 바퀴의 예외가 고리를 죽이지 않게
            logger.warning("review mail round failed: %s", type(exc).__name__, extra={"job": job.__name__, "error": type(exc).__name__})


async def run_review_mail_loop() -> None:
    """lifespan이 메일이 설정됐을 때만 띄우는 고리 — 끊기(CancelledError)로만 끝난다."""
    while True:
        await run_review_mail_round()
        await asyncio.sleep(LOOP_INTERVAL_SECONDS)


async def load_names(session: AsyncSession, login_ids: Collection[str]) -> dict[str, PersonNames]:
    """직원 행이 없는 id도 로그인 id로 이름을 대신한다."""
    employees = await load_employees(session, set(login_ids))
    return {login_id: _build_names(login_id, employees.get(login_id)) for login_id in login_ids}


async def load_revision_metas(session: AsyncSession, revision_ids: Collection[int]) -> dict[int, RevisionMeta]:
    rows = (
        await session.execute(
            select(Revision.id, Revision.rev_label, Document.id, Document.title, Document.doc_no)
            .join(Document, Document.id == Revision.document_id)
            .where(Revision.id.in_(revision_ids))
        )
    ).tuples().all()
    sources: dict[int, dict[str, str]] = {revision_id: {} for revision_id in revision_ids}
    query = select(RevisionSource.revision_id, RevisionSource.lang, RevisionSource.author_login).where(RevisionSource.revision_id.in_(revision_ids))
    for revision_id, lang, author in (await session.execute(query.order_by(RevisionSource.lang))).tuples():
        sources[revision_id][lang] = author
    metas = {}
    for revision_id, rev_label, document_id, title, doc_no in rows:
        metas[revision_id] = RevisionMeta(revision_id, document_id, DocInfo(title, doc_no, rev_label), frozenset(sources[revision_id].values()))
    return metas


def _build_names(login_id: str, employee: Employee | None) -> PersonNames:
    if employee is None:
        return PersonNames(login_id)
    return PersonNames(login_id, name=employee.name, korean_name=employee.korean_name)


async def _send_digest_to(session: AsyncSession, login_id: str, moment: datetime) -> int:
    notices = list(await session.scalars(select(ReviewNotice).where(ReviewNotice.to_login == login_id, ReviewNotice.sent_at.is_(None)).order_by(ReviewNotice.id)))
    for notice in notices:
        notice.sent_at = moment
    employee = (await load_employees(session, [login_id])).get(login_id)
    if employee is not None and not employee.active:  # 떠난 사람에게는 보내지 않고 줄만 닫는다 — 행이 없는 사람은 떠난 것이 아니다(계약직 등 HR 밖)
        return 0
    switch = (await load_mail_switches(session, "is_comment_mail_on", [login_id]))[login_id]
    if not switch.is_on:  # 끈 사람도 줄은 닫는다
        return 0
    stale_before = moment - STALE_NOTICE
    fresh = [notice for notice in notices if (at := clock.as_kst(notice.created_at)) >= stale_before and not _was_off(switch, at)]  # 서버의 메일을 껐다 켠 뒤 묵은 알림 · 이 사람이 꺼 둔 동안의 알림은 닫기만
    docs = await _build_digest_docs(session, login_id, fresh)
    if not docs:
        return 0
    mail = build_digest_mail(docs)
    await queue_mail(session, kind="review_digest", to_login=login_id, subject=mail.subject, body=mail.body)
    return 1


async def _build_digest_docs(session: AsyncSession, login_id: str, notices: Sequence[ReviewNotice]) -> list[DigestDoc]:
    threads = {thread.id: thread for thread in await session.scalars(select(ReviewThread).where(ReviewThread.id.in_({n.thread_id for n in notices})))}
    origin_ids = {thread.origin_thread_id for thread in threads.values() if thread.kind == "follow_up" and thread.origin_thread_id is not None}
    origins = {thread.id: thread for thread in await session.scalars(select(ReviewThread).where(ReviewThread.id.in_(origin_ids)))} if origin_ids else {}
    message_ids = {n.message_id for n in notices if n.message_id is not None}
    bodies = dict((await session.execute(select(ReviewMessage.id, ReviewMessage.body).where(ReviewMessage.id.in_(message_ids)))).tuples().all()) if message_ids else {}
    names = await load_names(session, {n.actor for n in notices})
    metas = await load_revision_metas(session, {n.revision_id for n in notices})
    lines: dict[int, list[DigestLine]] = {}
    langs: dict[int, str] = {}
    for notice in notices:  # 알림 차례(id) 그대로 — 문서는 처음 나온 차례
        thread = threads.get(notice.thread_id)
        if thread is None or notice.revision_id not in metas:
            continue
        target = origins.get(thread.origin_thread_id or 0, thread) if thread.kind == "follow_up" else thread
        lines.setdefault(notice.revision_id, []).append(
            DigestLine(
                notice_kind=notice.kind,  # type: ignore[arg-type]
                actor=names[notice.actor],
                thread_kind=target.kind if target.kind != "follow_up" else "comment",  # type: ignore[arg-type]
                is_document_wide=target.block_id is None,
                quote=target.quote,
                suggestion_text=thread.suggestion_text if thread.kind == "follow_up" and thread.is_undone else target.suggestion_text,  # 되돌릴 일은 취소한 글
                body=bodies.get(notice.message_id) if notice.message_id is not None else None,
                is_applied=thread.is_applied,
                is_undone=thread.kind == "follow_up" and thread.is_undone,
            )
        )
        langs.setdefault(notice.revision_id, thread.lang)
    return [
        DigestDoc(metas[revision_id].info, metas[revision_id].build_link(as_author=login_id in metas[revision_id].authors, lang=langs[revision_id]), found)
        for revision_id, found in lines.items()
    ]


@dataclass(frozen=True)
class DueTarget:
    round_id: int
    revision_id: int
    due_on: date
    login_id: str

    def build_key(self) -> str:
        return f"review_due:{self.round_id}:{self.login_id}:{self.due_on.isoformat()}"


def build_due_window(due_on: date) -> tuple[datetime, datetime]:
    """마감 전날 09:00 ~ 마감일이 끝나는 때(다음 날 00:00) KST."""
    return (
        datetime.combine(due_on - timedelta(days=1), time(DUE_HOUR_KST), tzinfo=clock.KST),
        datetime.combine(due_on + timedelta(days=1), time(0), tzinfo=clock.KST),
    )


def _was_off(switch: MailSwitch, at: datetime) -> bool:
    """지금은 켠 사람이 그때는 이 메일을 꺼 두고 있었나 — 마지막으로 꺼 둔 동안만 안다. 끈 때를 모르면 켤 때까지 줄곧 꺼져 있던 것으로 본다."""
    return switch.off_until is not None and at < switch.off_until and (switch.off_from is None or switch.off_from <= at)


def _wants_due_mail(switch: MailSwitch, trigger: datetime) -> bool:
    """켜져 있고, 알림 때가 다시 켠 뒤인가 — 꺼 둔 동안의 것이 켜자마자 몰려오지 않게(차수마다 한 통이라 여럿일 수 있다). 끈 때는 보지 않는다: 꺼 둔 동안 당긴 마감은 알림 때가 끄기 전일 수 있다."""
    return switch.is_on and (switch.off_until is None or switch.off_until <= trigger)


async def _list_due_targets(session: AsyncSession, moment: datetime, today: date) -> list[DueTarget]:
    """알림 때가 됐고 아직 줄이 없는 (차수, 검토자) — 이미 쌓은 줄은 한 번에 걸러 매 바퀴 질의가 늘지 않게. 연습 문서의 차수는 뺀다."""
    rounds = (
        await session.execute(
            select(ReviewRound.id, ReviewRound.revision_id, ReviewRound.due_on)
            .join(Revision, Revision.id == ReviewRound.revision_id)
            .join(Document, Document.id == Revision.document_id)
            .where(IS_REAL, ReviewRound.state == "open", ReviewRound.due_on.in_([today, today + timedelta(days=1)]))
        )
    ).tuples().all()
    targets: list[DueTarget] = []
    for round_id, revision_id, due_on in rounds:
        trigger, end = build_due_window(due_on)
        if not trigger <= moment < end:
            continue
        query = select(ReviewRoundReviewer.login_id, ReviewRoundReviewer.requested_at).where(ReviewRoundReviewer.round_id == round_id, ReviewRoundReviewer.done_at.is_(None))
        for login_id, requested_at in (await session.execute(query.order_by(ReviewRoundReviewer.id))).tuples():
            if requested_at is None or clock.as_kst(requested_at) <= trigger:  # 메일이 꺼져 부탁 메일이 없던 사람은 알림이 오히려 도움이 된다
                targets.append(DueTarget(round_id, revision_id, due_on, login_id))
    switches = await load_mail_switches(session, "is_due_mail_on", {target.login_id for target in targets})
    targets = [target for target in targets if _wants_due_mail(switches[target.login_id], build_due_window(target.due_on)[0])]
    if not targets:
        return targets
    keys = {target.build_key() for target in targets}
    existing = set(await session.scalars(select(MailOutbox.dedupe_key).where(MailOutbox.dedupe_key.in_(keys))))
    return [target for target in targets if target.build_key() not in existing]


async def _queue_due_mail(session: AsyncSession, target: DueTarget, moment: datetime, today: date, *, is_changed: bool = False) -> int:
    employee = (await load_employees(session, [target.login_id])).get(target.login_id)
    if employee is not None and not employee.active:
        return 0
    meta = (await load_revision_metas(session, [target.revision_id]))[target.revision_id]
    mail = build_due_mail(doc=meta.info, due_on=target.due_on, is_due_today=target.due_on == today, link=meta.build_link(as_author=False), is_changed=is_changed)
    _, end = build_due_window(target.due_on)
    queued = await queue_mail(
        session, kind="review_due", to_login=target.login_id, subject=mail.subject, body=mail.body, dedupe_key=target.build_key(), expires_in=end - moment
    )
    return 1 if queued.queued else 0
