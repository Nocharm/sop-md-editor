"""의견 행의 닻 — 읽기 · 쓰기와, 저장이 문서 안 링크의 이름표를 새 번호로 바꿀 때 그 블록의 닻을 함께 옮기기.
documents.service가 부르므로 documents의 service · lifecycle을 들이지 않는다(순환 import)."""

from collections.abc import Sequence
from dataclasses import asdict, fields

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dialect import ParsedDocument, parse_document
from app.review.anchors import Anchor, AppliedSuggestion, follow_label_numbers, follow_suggestion_numbers
from app.review.blocks import ReviewSource
from app.review.models import ReviewThread

ANCHOR_FIELDS = tuple(field.name for field in fields(Anchor))  # 닻의 모든 칸 — review_threads에 같은 이름의 칸이 있다
APPLIED_FIELDS = tuple(field.name for field in fields(AppliedSuggestion))  # review_threads.applied의 칸 — 그 옆에 "covered"(그 제안에 덮인 다른 의견)가 있다


def read_anchor(thread: ReviewThread) -> Anchor:
    """지금 원문에서 찾을 닻 — 받은 제안이면 넣은 글의 것."""
    applied = read_applied(thread)
    return applied.anchor if applied is not None else Anchor(**{name: getattr(thread, name) for name in ANCHOR_FIELDS})


def read_applied(thread: ReviewThread) -> AppliedSuggestion | None:
    stored = thread.applied
    if stored is None:
        return None
    kept = {name: stored[name] for name in APPLIED_FIELDS if name in stored}  # 나중에 더한 칸은 앞서 받은 의견에 없다 — 기본값으로
    return AppliedSuggestion(**{**kept, "anchor": Anchor(**stored["anchor"])})


def write_anchor(thread: ReviewThread, anchor: Anchor) -> None:
    """지금 원문에서 찾을 닻을 바꾼다 — read_anchor가 읽는 그 자리에."""
    if thread.applied is not None:
        thread.applied = {**thread.applied, "anchor": asdict(anchor)}
        return
    for name in ANCHOR_FIELDS:
        setattr(thread, name, getattr(anchor, name))


async def carry_over_labels(session: AsyncSession, *, revision_id: int, lang: str, before: ParsedDocument, text: str) -> None:
    """before의 링크 이름표를 새 번호로 바꾼 글이 text다 — 그 언어의 의견 가운데 번호가 바뀐 블록에 달린 것만 옮긴다. 판을 잠근 채 부르고 commit은 부르는 쪽이 한다."""
    query = select(ReviewThread).where(ReviewThread.revision_id == revision_id, ReviewThread.lang == lang, ReviewThread.block_id.is_not(None), ReviewThread.quote != "")
    threads = (await session.scalars(query.execution_options(populate_existing=True))).all()
    if not threads:
        return
    anchors = [read_anchor(thread) for thread in threads]
    for thread, old, new in zip(threads, anchors, await run_in_threadpool(_follow_all, before, text, anchors), strict=True):
        if new == old:
            continue
        write_anchor(thread, new)
        if thread.kind == "suggestion" and thread.applied is None and thread.suggestion_text is not None:
            thread.suggestion_text = follow_suggestion_numbers(thread.suggestion_text, old.quote, new.quote)


def _follow_all(parsed: ParsedDocument, text: str, anchors: Sequence[Anchor]) -> list[Anchor]:
    before, after = ReviewSource(parsed), ReviewSource(parse_document(text))
    followed: list[Anchor] = []
    for anchor in anchors:
        old, new = (source.get_block(anchor.block_id or "") for source in (before, after))
        followed.append(anchor if old is None or new is None else follow_label_numbers(old, new, anchor))
    return followed
