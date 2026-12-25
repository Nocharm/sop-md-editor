"""오래 멈춘 문서 — 마지막 판이 초안인데 STUCK_AFTER_DAYS일 동안 아무도 손대지 않은 것. 무엇을 손댄 것으로 치는지는 여기 한 곳이 정한다."""

from datetime import date, datetime, time, timedelta

from sqlalchemy import and_, func, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import KST, as_kst
from app.directory import select_department_tree
from app.documents.models import Document, Revision, RevisionEvent, RevisionSource
from app.documents.practice import IS_REAL
from app.documents.schemas import DocumentRefOut
from app.review.models import ReviewMessage, ReviewThread
from app.usage.schemas import StuckDocumentOut, StuckOut

STUCK_AFTER_DAYS = 30  # 화면 문구(usage.stuck.*)와 계약에도 적힌 날수다
MAX_STUCK = 10  # 목록에 싣는 수 — 모두 몇인지는 count가 말한다


async def find_stuck_documents(session: AsyncSession, *, today: date, dept_code: str | None) -> StuckOut:
    """글을 저장한 것만 보지 않는다 — 검토 의견이 오가거나, 확정을 풀었거나, 작성자를 바꾼 문서는 멈춘 것이 아니다."""
    touches = union_all(
        select(RevisionSource.revision_id, RevisionSource.updated_at.label("at")),
        select(RevisionEvent.revision_id, RevisionEvent.at),
        select(ReviewThread.revision_id, ReviewThread.created_at),
        select(ReviewThread.revision_id, ReviewThread.closed_at).where(ReviewThread.closed_at.is_not(None)),
        select(ReviewThread.revision_id, ReviewMessage.created_at).join(ReviewThread, ReviewThread.id == ReviewMessage.thread_id),
    ).subquery()
    touched = select(touches.c.revision_id, func.max(touches.c.at).label("at")).group_by(touches.c.revision_id).subquery()
    latest = select(Revision.document_id, func.max(Revision.seq).label("seq")).group_by(Revision.document_id).subquery()
    untouched_from = datetime.combine(today - timedelta(days=STUCK_AFTER_DAYS - 1), time.min, tzinfo=KST)  # 이 자정 앞에 멈췄으면 달력으로 STUCK_AFTER_DAYS일이 지났다
    query = (
        select(Document, Revision.id, touched.c.at)
        .join(latest, latest.c.document_id == Document.id)
        .join(Revision, and_(Revision.document_id == Document.id, Revision.seq == latest.c.seq))
        .join(touched, touched.c.revision_id == Revision.id)
        .where(IS_REAL, Revision.state == "draft", touched.c.at < untouched_from)
        .order_by(touched.c.at, Document.id)
    )
    if dept_code is not None:
        query = query.where(Document.dept_code.in_(select_department_tree(dept_code)))
    rows = (await session.execute(query)).tuples().all()
    return StuckOut(count=len(rows), documents=[_build_stuck(document, revision_id, as_kst(at), today) for document, revision_id, at in rows[:MAX_STUCK]])


def _build_stuck(document: Document, revision_id: int, touched_at: datetime, today: date) -> StuckDocumentOut:
    ref = DocumentRefOut(id=document.id, doc_no=document.doc_no, title=document.title, kind=document.kind)
    return StuckDocumentOut(document=ref, revision_id=revision_id, touched_at=touched_at, days=(today - touched_at.date()).days)
