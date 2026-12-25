"""연습 문서 만들기 — 한 사람에 하나이고, 시작할 때마다 앞의 것을 지우고 새로 넣는다("처음부터 다시"가 곧 새로 만들기다)."""

from datetime import timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import now
from app.dialect import apply_edits, parse_document
from app.directory import PRACTICE_PARTNER
from app.documents.freeze_checks import gather_freeze_issues
from app.documents.models import Document, Lang, Revision, RevisionSource
from app.documents.service import add_document, add_snapshot, lock_revision, write_source
from app.errors import raise_rule
from app.pairs import build_pair_side
from app.practice.content import PracticeRole, build_texts, get_round_message, list_seeded_threads
from app.review import build_anchor, build_review_source
from app.review.models import ReviewMessage, ReviewRound, ReviewRoundReviewer, ReviewThread
from app.review.stored_anchors import write_anchor
from app.templates.models import TemplateRuleSet
from app.templates.service import load_rules

KIND = "SOP"
DUE_IN = timedelta(days=7)  # 연습 차수의 검토 기한 — 메일이 가지 않아 화면에 보이는 날짜일 뿐이다
MAX_FIXES = 60  # 한 번에 얹을 고침 — 연습 글의 문단보다 넉넉하다. 넘으면 온전한 글로 되돌린다


async def start_practice(session: AsyncSession, *, login_id: str, role: PracticeRole, lang: Lang) -> Revision:
    """이 사람의 연습 문서를 새로 만든다. lang은 주로 쓰는 언어 — 작성자 연습이면 그 사람이, 검토자 연습이면 연습 동료가 작성자다. commit까지 한다."""
    try:
        return await _replace(session, login_id=login_id, role=role, lang=lang)
    except IntegrityError:  # 두 탭이 함께 시작했다(practice_of는 하나뿐) — 먼저 만든 것을 갈아 끼운다
        await session.rollback()
        return await _replace(session, login_id=login_id, role=role, lang=lang)


async def settle_practice(session: AsyncSession, *, login_id: str) -> None:
    """확정을 막는 것을 모두 정리한다 — 건너뛴 장면이 있어도 확정 장면까지 가게. 검사마다의 고침(번호 지우기 · 번역 확인 · 빠진 문단 복사)을 얹어 그 사람이 쓴 글을 남기고,
    고침이 없는 오류가 있으면 온전한 연습 글로 갈아 끼운다. 바꾸기 전 글은 저장 기록에 남는다. commit까지 한다."""
    query = select(Revision.id).join(Document, Document.id == Revision.document_id).where(Document.practice_of == login_id, Document.created_by == login_id)
    revision_id = await session.scalar(query.order_by(Revision.seq.desc()).limit(1))
    if revision_id is None:
        raise_rule(404, "practice_not_found")
    revision = await lock_revision(session, revision_id)
    if revision.state != "draft":
        return  # 이미 확정했다 — 정리할 것이 없다
    sources = {row.lang: row for row in await session.scalars(select(RevisionSource).where(RevisionSource.revision_id == revision_id).with_for_update())}
    texts = await _fix_blocking(session, revision, {lang: row.source for lang, row in sources.items()}) or build_texts("reviewer", "ko")
    at = now()
    for lang, row in sources.items():
        if texts[lang] == row.source:
            continue
        add_snapshot(session, row, reason="restore", actor=login_id, at=at)
        await write_source(session, revision=revision, source=row, actor=login_id, text=texts[lang], base_version=row.version, at=at, is_other_text=True)
    await session.commit()


async def _fix_blocking(session: AsyncSession, revision: Revision, texts: dict[str, str]) -> dict[str, str] | None:
    """막는 검사가 없어질 때까지 고침을 하나씩 얹은 두 글 — 고침이 없는 오류가 있으면 None."""
    steps = (await load_rules(session, revision.rule_set_id)).numbering_steps
    for _ in range(MAX_FIXES):
        sides = [build_pair_side(lang, text, steps=steps) for lang, text in sorted(texts.items())]
        found = await gather_freeze_issues(session, revision, sides)
        blocking = [(lang, issue) for lang, issues in found.items() for issue in issues if issue.severity == "block"]
        if not blocking:
            return texts
        fixable = next(((lang, issue.fix) for lang, issue in blocking if issue.fix), None)
        if fixable is None:
            return None
        lang, fix = fixable
        texts = {**texts, lang: apply_edits(parse_document(texts[lang]).source, list(fix))}
    return None


async def _replace(session: AsyncSession, *, login_id: str, role: PracticeRole, lang: Lang) -> Revision:
    old_ids = list(await session.scalars(select(Document.id).where(Document.practice_of == login_id)))
    # 새것을 넣은 뒤에 지운다 — 지우고 넣으면 sqlite가 같은 id를 다시 써서, 열려 있던 옛 화면과 (원문 id, version)으로 둔 해석이 새 문서의 것으로 보인다
    await session.execute(update(Document).where(Document.practice_of == login_id).values(practice_of=None))
    texts = build_texts(role, lang)
    parsed = parse_document(texts[lang])
    author = login_id if role == "author" else PRACTICE_PARTNER
    document, revision = await add_document(
        session, actor=author, rule_set=await _load_rule_set(session), dept_code=None, title=parsed.front_matter["title"], created_lang=lang,
        sources=texts, front_matter=parsed.front_matter, event="created", payload={}, practice_of=login_id,
    )  # fmt: skip
    review_round = await _add_round(session, revision, asker=author, reviewer=PRACTICE_PARTNER if role == "author" else login_id, lang=lang)
    if role == "author":
        await _add_threads(session, revision, review_round, lang=lang, text=texts[lang])
    await session.execute(delete(Document).where(Document.id.in_(old_ids)))
    await session.commit()
    return revision


async def _load_rule_set(session: AsyncSession) -> TemplateRuleSet:
    """SOP 규칙의 첫 판 — 연습 글의 장은 이 규칙에 맞춰 썼다. 관리자가 템플릿을 고쳐도 연습은 막히지 않는다(판은 쌓기만 하고 지우지 않는다)."""
    query = select(TemplateRuleSet).where(TemplateRuleSet.kind == KIND).order_by(TemplateRuleSet.version).limit(1)
    rule_set = await session.scalar(query)
    if rule_set is None:
        raise_rule(422, "kind_unknown", kind=KIND)
    return rule_set


async def _add_round(session: AsyncSession, revision: Revision, *, asker: str, reviewer: str, lang: Lang) -> ReviewRound:
    """열린 차수 하나 — 메일을 부르지 않으려고 review.rounds를 거치지 않고 행을 넣는다."""
    at = now()
    review_round = ReviewRound(
        revision_id=revision.id, no=1, state="open", due_on=at.date() + DUE_IN, message=get_round_message(lang),
        created_by=asker, created_at=at, sent_by=asker, sent_at=at,
    )  # fmt: skip
    session.add(review_round)
    await session.flush()
    session.add(ReviewRoundReviewer(round_id=review_round.id, login_id=reviewer, added_by=asker))
    return review_round


async def _add_threads(session: AsyncSession, revision: Revision, review_round: ReviewRound, *, lang: Lang, text: str) -> None:
    source = build_review_source(text)
    for seeded in list_seeded_threads(lang):
        block = source.get_block(seeded.block_id)
        if block is None:
            raise ValueError(f"the practice text has no block {seeded.block_id}")
        start = block.text.index(seeded.quote)
        thread = ReviewThread(
            revision_id=revision.id, round_id=review_round.id, lang=lang, kind="suggestion" if seeded.suggestion is not None else "comment",
            suggestion_text=seeded.suggestion, created_by=PRACTICE_PARTNER, created_at=now(),
        )  # fmt: skip
        write_anchor(thread, build_anchor(block, start, start + len(seeded.quote)))
        session.add(thread)
        await session.flush()
        session.add(ReviewMessage(thread_id=thread.id, author=PRACTICE_PARTNER, body=seeded.body, created_at=now()))
