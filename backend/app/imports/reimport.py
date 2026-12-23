"""다시 들여오기(D66) — 이미 있는 판에 이어진 읽기를 그 판의 원문으로 넣는다. 확정 전 초안이면 그 원문을 바꾸고(앞 글은 저장 기록 import), 발행된 마지막 판이면 다음 판을
열어 거기 넣는다.

**언어는 사람이 더하겠다고 했을 때만 는다** — 더한 언어는 뺄 수 없다. 겹치는 언어가 하나도 없는 Word는 넣지 않고, 지금 판에 없는 언어도 든 Word는 그 언어를
더할지 넣지 않을지(leave_out) 고른 것을 함께 받는다.

적용하면 생길 원문은 `build_outcome` 하나가 셈한다 — 읽은 초안에 고른 것을 얹고(compose), 글이 같은 블록은 지금 판의 표지를, 문서 머리는 지금 판의 값을 지킨다(inherit).
미리보기와 적용이 같은 함수를 써서 본 것과 들어가는 것이 갈리지 않는다. 이번 Word에 없는 언어의 원문은 지우지 않고 그대로 두고 알린다.
"""

import hashlib
from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from fastapi import UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import now
from app.dialect import ParsedDocument
from app.documents.lifecycle import add_next_revision, suggest_next_rev, write_rev
from app.documents.models import Document, Revision, RevisionSource
from app.documents.service import SourceMeta, add_snapshot, load_document, load_revision, load_revision_views, lock_revision, record_event, write_source
from app.errors import raise_rule
from app.imports.access import ReimportMode, ReimportRefusal, find_reimport_mode, find_reimport_refusal
from app.imports.compose import REDRAWN_KINDS, Composed, Draft, Picture, ReportLine, rank_blocks, sort_report
from app.imports.current import check_seen_versions, load_current_import, load_situation, lock_imports, supersede_imports
from app.imports.inherit import ASSET_NAME_RE, Inherited, inherit_ids, keep_head, rename_blocks, rename_marks
from app.imports.leave_out import NewLangChoice, leave_out_language
from app.imports.models import WordImport, WordImportImage
from app.imports.report import locate_report
from app.imports.service import (
    ICON_WIDTH_MM,
    FinalSource,
    add_assets,
    add_icons,
    compose_draft,
    finish_source,
    load_draft,
    load_import,
    lock_draft_row,
    read_head,
    read_upload,
)
from app.media.assets import draw_asset_id
from app.media.models import Asset
from app.pairs import PairSide, build_pair_side
from app.sysadmin import is_sysadmin
from app.templates.models import TemplateRuleSet
from app.templates.rules import parse_rules
from app.templates.service import get_active_rule_set, get_rule_set
from app.text_input import MAX_SOURCE_CHARS
from app.word.audit import MUST, NOTE

# 다시 들여오기가 만드는 보고 코드 → 무게(읽기 · 고름의 것은 audit · compose). 화면 문구는 import.<code>
REIMPORT_REPORT_LEVELS: Mapping[str, str] = {
    "lang_kept": MUST,  # 이번 Word에 없어 그대로 둔 언어 — 바뀐 쪽과 뜻이 갈렸을 수 있다
    "lang_left_out": NOTE,  # 이번 Word에 있지만 사람이 넣지 않기로 한 언어 — 조용히 사라지지 않게
    "head_kept_doc_no": MUST,  # Word의 문서 번호가 지금 판과 다르다 — 다른 문서의 파일일 수 있다(text = Word의 값)
    "head_kept_title": NOTE,
    "head_kept_dept": NOTE,
}
KEPT_HEAD_NAMES = ("doc_no", "title", "rev", "dept")  # 지금 판의 값을 지키는 머리 칸 — Rev.가 다른 것은 늘 있는 일이라 보고하지 않는다


@dataclass(frozen=True)
class Target:
    """다시 들여올 판의 지금 모습."""

    revision: Revision
    document: Document
    mode: ReimportMode  # 적용하면 — 지금 할 수 없으면(refusal) 그 판의 상태로 짐작한 것
    refusal: ReimportRefusal | None  # 판의 때와 이 사람의 권한만 — 이번 Word의 언어는 has_shared_lang이 본다
    edited_revs: Sequence[str]  # 마지막으로 Word에서 온 판 뒤에 앱에서 고쳐 발행한 판들의 Rev. — 거기서 고친 것은 이번 Word에 없다
    metas: Sequence[SourceMeta]  # 원문마다 version · 작성자 · 고친 때 — 화면이 본 것
    sources: Mapping[str, str]  # 언어 → 지금 저장된 원문
    rule_set: TemplateRuleSet  # 적용한 뒤의 판이 쓸 규칙 — 새 판이면 지금 활성 묶음
    asset_files: Mapping[str, str]  # 이 문서의 그림 id → 파일 sha256


@dataclass(frozen=True)
class HeadChange:
    """Word의 머리 칸이 지금 판의 값과 다르다 — 지금 값을 지킨다."""

    lang: str
    name: str
    current: str
    word: str


@dataclass(frozen=True)
class Outcome:
    """적용하면 생길 것."""

    finals: Mapping[str, FinalSource]  # 이번 Word로 바뀌거나 더해지는 언어의 원문
    kept: Mapping[str, PairSide]  # 이번 Word에 없어 그대로 두는 언어의 원문(지금 글)
    report: list[ReportLine]
    head_changes: tuple[HeadChange, ...]
    broken_pairs: int  # 그대로 두는 언어에서 짝을 잃는 문단 수 — 다른 언어의 글이 바뀌거나 빠졌다
    inherited: Inherited


# --- 셈하기(순수) ---


def build_outcome(composed: Composed, target: Target, heads: Mapping[str, Mapping[str, str]], files: Mapping[str, str], *, left_out: str | None = None) -> Outcome:
    """heads는 언어마다 Word에서 읽은 머리 칸, files는 composed의 그림 이름 → 파일 sha256, left_out은 composed에서 이미 뺀 언어(넣지 않았다고 알린다)."""
    steps = parse_rules(target.rule_set.rules).numbering_steps
    new = {lang: build_pair_side(lang, text, steps=steps) for lang, text in composed.sources.items()}
    old = {lang: build_pair_side(lang, text, steps=steps) for lang, text in target.sources.items()}
    inherited = inherit_ids(new, old, new_files=files, old_files=target.asset_files)
    first = old.get(target.document.created_lang) or next(iter(old.values()))
    finals: dict[str, FinalSource] = {}
    for lang, side in new.items():
        text = rename_blocks(side.parsed, lang, inherited)
        if lang in old:
            finals[lang] = finish_source(keep_head(text, side.parsed, old[lang].parsed), {})
        else:  # 처음 생기는 언어 — 번호 · Rev.는 두 언어가 같아야 하니 지금 판의 것을, 제목 · 부서는 그 언어의 Word 것을
            shared = {name: _read_head_value(first.parsed, name) for name in ("doc_no", "rev")}
            finals[lang] = finish_source(text, {**heads.get(lang, {}), **shared, "type": target.document.kind})
    kept = {lang: side for lang, side in old.items() if lang not in new}
    changes = tuple(change for lang in new if lang in old for change in _list_head_changes(lang, heads.get(lang, {}), old[lang].parsed))
    added = [
        *(_make_line("lang_kept", lang) for lang in kept),
        *([_make_line("lang_left_out", left_out)] if left_out is not None else []),
        *(_make_line(f"head_kept_{change.name}", change.lang, change.word) for change in changes if f"head_kept_{change.name}" in REIMPORT_REPORT_LEVELS),
    ]
    report = [{**item, "block_id": inherited.get_name(item["lang"], item["block_id"])} for item in composed.report]
    broken = _count_broken_pairs(old, kept, {block.id for final in finals.values() for block in final.parsed.blocks})
    return Outcome(finals, kept, sort_report([*report, *added], rank_blocks([final.text for final in finals.values()])), changes, broken, inherited)


def _count_broken_pairs(old: Mapping[str, PairSide], kept: Mapping[str, PairSide], new_ids: Collection[str | None]) -> int:
    if len(old) != 2 or not kept:  # 두 언어를 함께 바꾸면 짝은 새로 읽은 것이라 짝 검사가 센다
        return 0
    first, second = (side.blocks.keys() for side in old.values())
    return sum(block_id not in new_ids for block_id in first & second)


def has_shared_lang(target: Target, langs: Collection[str]) -> bool:
    """이번 Word에 지금 판의 언어가 하나라도 있나 — 없으면 넣지 않는다(import_no_shared_lang)."""
    return any(lang in target.sources for lang in langs)


def list_added_langs(target: Target, langs: Collection[str]) -> list[str]:
    """지금 판에 없는데 이번 Word에 있는 언어 — 더할지 넣지 않을지 사람이 고른다(import_new_lang). 문서 언어는 둘이고 하나는 겹쳐야 하니 많아야 하나다."""
    return [lang for lang in langs if lang not in target.sources]


def _list_head_changes(lang: str, head: Mapping[str, str], old: ParsedDocument) -> Iterator[HeadChange]:
    """Word에서 읽은 값이 있고 지금 판의 값과 다른 칸 — 빈칸의 수만 다른 것은 같다."""
    for name in KEPT_HEAD_NAMES:
        word, current = " ".join(head.get(name, "").split()), _read_head_value(old, name)
        if word and word != current:
            yield HeadChange(lang, name, current, word)


def _read_head_value(parsed: ParsedDocument, name: str) -> str:
    return " ".join(parsed.front_matter.get(name, "").split())


def _make_line(code: str, lang: str, text: str = "") -> ReportLine:
    return {"code": code, "level": REIMPORT_REPORT_LEVELS[code], "lang": lang, "block_id": "", "text": text, "count": 1}


def list_picture_files(draft: Draft) -> dict[str, str]:
    """초안의 그림 이름 → 파일 sha256(읽은 그대로의 이름). 브라우저가 다시 그린 그림은 Word 속 파일의 해시라, 올린 PNG와 견줄 수 없다."""
    return {asset_id: picture.file_sha256 for asset_id, picture in draft.pictures.items()}


# --- 올리기 · 지금 판 읽기 ---


async def read_reimport(session: AsyncSession, *, revision_id: int, actor: str, file: UploadFile) -> WordImport:
    """그 판에 이어진 읽기로 올린다 — 할 수 없는 때나 사람이면 파일을 읽기 전에 거절한다. 적용(apply)할 때 다시 본다."""
    await check_allowed(session, await load_revision(session, revision_id), actor)
    return await read_upload(session, actor=actor, file=file, revision_id=revision_id)


async def check_allowed(session: AsyncSession, revision: Revision, login_id: str) -> ReimportMode:
    """다시 들여올 수 있는지 — 아니면 권한(403)이나 때(409 import_not_allowed_now)의 거절. 쓰기는 판을 잠근 뒤 부른다."""
    situation = await load_situation(session, revision, await load_current_import(session, revision.id))
    refusal = find_reimport_refusal(situation, login_id=login_id, sysadmin=is_sysadmin(login_id))
    if refusal == "not_allowed":
        raise_rule(403, "not_allowed")
    mode = find_reimport_mode(situation)
    if refusal is not None or mode is None:
        raise_rule(409, "import_not_allowed_now")
    return mode


async def load_target(session: AsyncSession, row: WordImport) -> Target:
    """읽기가 이어진 판의 지금 모습 — 화면이 볼 때마다(그 사이 누가 고치거나 확정했을 수 있다)."""
    if row.revision_id is None:
        raise_rule(409, "import_not_allowed_now")
    revision = await load_revision(session, row.revision_id)
    document = await load_document(session, revision.document_id)
    situation = await load_situation(session, revision, await load_current_import(session, revision.id))
    mode = find_reimport_mode(situation) or ("next" if revision.state == "published" else "replace")
    [view] = await load_revision_views(session, document, [revision])
    edited_revs = await _list_edited_revs(session, document.id) if mode == "next" else []
    query = select(RevisionSource.lang, RevisionSource.source).where(RevisionSource.revision_id == revision.id).order_by(RevisionSource.lang)
    rule_set = await get_active_rule_set(session, document.kind) if mode == "next" else await get_rule_set(session, revision.rule_set_id)
    if rule_set is None:
        raise_rule(422, "kind_unknown", kind=document.kind)
    sources: dict[str, str] = dict((await session.execute(query)).tuples().all())
    if mode == "next" and (next_rev := suggest_next_rev(revision.rev_label)):  # 새 판이 물려받을 머리 — add_next_revision이 붙이는 번호와 같다
        sources = {lang: write_rev(source, next_rev) for lang, source in sources.items()}
    return Target(
        revision=revision, document=document, mode=mode,
        refusal=find_reimport_refusal(situation, login_id=row.created_by, sysadmin=is_sysadmin(row.created_by)), edited_revs=edited_revs,
        metas=view.sources, sources=sources, rule_set=rule_set,
        asset_files=dict((await session.execute(select(Asset.id, Asset.sha256).where(Asset.document_id == document.id))).tuples().all()),
    )  # fmt: skip


async def _list_edited_revs(session: AsyncSession, document_id: int) -> list[str]:
    from_word = select(func.max(Revision.seq)).join(WordImport, WordImport.revision_id == Revision.id).where(Revision.document_id == document_id, WordImport.applied_at.is_not(None))
    query = select(Revision.rev_label).where(Revision.document_id == document_id, Revision.state == "published", Revision.seq > from_word.scalar_subquery()).order_by(Revision.seq)
    return [rev or "" for rev in await session.scalars(query)]


# --- 적용 ---


async def apply_import(
    session: AsyncSession, *, import_id: int, actor: str, versions: Mapping[str, int], layout: str, seen_mode: ReimportMode, new_lang: NewLangChoice | None
) -> tuple[int, int]:
    """읽기를 그 판에 넣고 (문서 id, 판 id) — 한 트랜잭션이라 어디서 틀리든 아무것도 바뀌지 않는다. versions는 화면이 본 지금 원문들의 version, layout · seen_mode는 화면이
    본 배치와 갈래(그 사이 발행됐으면 "이 초안의 글을 바꾼다"고 본 사람에게 새 판이 생기지 않게). new_lang은 지금 판에 없는 언어가 이번 Word에 있을 때 고른 것 — 고르지 않았으면
    거절한다(묻지 않고 더하는 길이 없게). 그런 언어가 없으면 뜻이 없다.
    두 언어의 원문을 함께 바꾸므로 원문마다의 작성자가 아니라 이 판의 판정(access)을 본다 — 작성자는 바꾸지 않는다."""
    row = await load_import(session, import_id, actor)
    if row.revision_id is None:  # 새 문서를 만들 읽기다 — 만들기(document)만 한다
        raise_rule(409, "import_not_allowed_now")
    revision = await lock_revision(session, row.revision_id)
    await lock_imports(session, revision.id)
    row = await lock_draft_row(session, import_id, actor)
    if row.layout != layout:
        raise_rule(409, "import_changed")
    mode = await check_allowed(session, revision, actor)
    if mode != seen_mode:
        raise_rule(409, "import_changed")
    await check_seen_versions(session, revision.id, versions)
    claimed = await session.execute(update(WordImport).where(WordImport.id == import_id, WordImport.state == "read").values(state="created"))
    if claimed.rowcount == 0:  # type: ignore[attr-defined]  # FOR UPDATE가 없는 sqlite에서 둘이 함께 누른 것
        raise_rule(409, "import_used")
    target = await load_target(session, row)
    draft = await load_draft(session, row)
    if not has_shared_lang(target, draft.sources):
        raise_rule(409, "import_no_shared_lang")
    added = list_added_langs(target, draft.sources)
    if added and new_lang is None:
        raise_rule(409, "import_new_lang")
    left_out = added[0] if added and new_lang == "leave_out" else None
    if left_out is not None:
        draft = leave_out_language(draft, left_out, row.marks or {})
    names, icon_names, digests = await _name_assets(session, row.id, draft, target)
    composed = await compose_draft(session, draft, asset_names=names, icon_asset_names=icon_names)
    if composed.pending:
        raise_rule(409, "import_images_pending", count=len(composed.pending))
    heads = {lang: read_head(row, lang) for lang in composed.sources}
    outcome = await run_in_threadpool(lambda: build_outcome(composed, target, heads, digests, left_out=left_out))
    if any(len(final.text) > MAX_SOURCE_CHARS for final in outcome.finals.values()):
        raise_rule(422, "import_too_large", reason="source", max=MAX_SOURCE_CHARS)
    if mode == "next":
        revision = await add_next_revision(session, document_id=target.document.id, actor=actor)
    at = now()
    written = await _write_sources(session, revision, outcome, mode=mode, actor=actor, at=at)
    used = {asset_id for final in outcome.finals.values() for asset_id in final.asset_ids}
    await add_assets(session, row, draft, names, icon_names, used, target.document.id, actor, existing=target.asset_files.keys())
    await add_icons(session, row, composed, {key for final in outcome.finals.values() for key in final.icon_keys}, actor)
    await supersede_imports(session, revision.id, at)  # 넣은 때를 적기 앞에 — 판의 지금 들여오기는 하나다. 새로 연 판이면 갈음할 것이 없다
    row.report = locate_report(outcome.report, {lang: final.parsed for lang, final in outcome.finals.items()})
    row.must_count = sum(item["level"] == MUST for item in row.report)
    # 넣지 않은 언어의 것은 표지 표에도 머리 칸에도 남기지 않는다 — 이 들여오기는 넣은 언어의 것이다
    row.marks = rename_marks({lang: places for lang, places in (row.marks or {}).items() if lang in outcome.finals}, outcome.inherited)
    row.meta = [field for field in row.meta if field["lang"] in outcome.finals]
    row.revision_id, row.applied_at, row.sources, row.images, row.icons, row.choices = revision.id, at, None, [], [], {}
    await session.execute(delete(WordImportImage).where(WordImportImage.import_id == row.id))
    # versions — 언어마다 이 Word의 글이 시작된 version. 저장 기록으로 되돌릴 때 그 글이 어느 Word의 것인지 이것으로 안다(current.find_text_import)
    payload = {"import_id": row.id, "layout": row.layout, "langs": sorted(outcome.finals), "kept_langs": sorted(outcome.kept), "mode": mode, "versions": written}
    await record_event(session, revision.id, "import", actor, payload)
    await session.commit()
    return target.document.id, revision.id


async def _write_sources(session: AsyncSession, revision: Revision, outcome: Outcome, *, mode: ReimportMode, actor: str, at: datetime) -> dict[str, int]:
    """원문마다 저장과 같은 길(write_source — 표지 확인 · 조건부 UPDATE · 목록 사본)로 바꾸고 언어마다 새 version을 돌려준다. 앞 글은 먼저 기록 import로 — 새 판이면 앞 판이 갖고 있다.
    처음 생기는 언어는 원문을 더한다 — 작성자는 더한 사람(둘째 언어 더하기와 같다)."""
    query = select(RevisionSource).where(RevisionSource.revision_id == revision.id).with_for_update().execution_options(populate_existing=True)
    rows = {source.lang: source for source in await session.scalars(query)}
    versions: dict[str, int] = {}
    for lang, final in sorted(outcome.finals.items()):
        source = rows.get(lang)
        if source is None:
            source = RevisionSource(revision_id=revision.id, lang=lang, source=final.text, version=1, author_login=actor, updated_by=actor, updated_at=at)
            session.add(source)
            await session.flush()
            add_snapshot(session, source, reason="created", actor=actor, at=at)
            versions[lang] = source.version
            continue
        if mode == "replace":
            add_snapshot(session, source, reason="import", actor=actor, at=at)
        saved = await write_source(session, revision=revision, source=source, actor=actor, text=final.text, base_version=source.version, at=at, is_other_text=True)
        versions[lang] = saved.version
    return versions


async def _name_assets(session: AsyncSession, import_id: int, draft: Draft, target: Target) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    """초안의 그림마다 문서의 자산 이름(그림으로 · 아이콘 크기로)과, 그 이름들의 파일 sha256. 이 문서에 바이트와 폭이 같은 그림이 이미 있으면 그것을 쓴다 — 원문이
    그대로라야 비교가 "같음"이고, 같은 그림이 문서에 쌓이지 않는다. 지금 원문이 쓰는 것을 먼저 고른다."""
    in_use = {name for source in target.sources.values() for name in ASSET_NAME_RE.findall(source)}
    query = select(Asset.id, Asset.sha256, Asset.width_mm).where(Asset.document_id == target.document.id).order_by(Asset.created_at, Asset.id)
    known: dict[tuple[str, float | None], str] = {}
    for asset_id, sha256, width_mm in sorted((await session.execute(query)).tuples(), key=lambda item: item[0] not in in_use):
        known.setdefault((sha256, _round_width(width_mm)), asset_id)
    names: dict[str, str] = {}
    icon_names: dict[str, str] = {}
    digests: dict[str, str] = {}
    for name, picture in draft.pictures.items():
        digest = await _read_picture_digest(session, import_id, picture)
        for table, width_mm in ((names, picture.width_mm or None), (icon_names, ICON_WIDTH_MM)):
            table[name] = known.get((digest, _round_width(width_mm))) or await draw_asset_id(session)
            digests[table[name]] = digest
    return names, icon_names, digests


async def _read_picture_digest(session: AsyncSession, import_id: int, picture: Picture) -> str:
    """담을 바이트의 sha256 — 그대로 쓰는 그림은 Word 속 파일의 것, 브라우저가 PNG로 바꾼 것은 그 PNG의 것."""
    if picture.kind not in REDRAWN_KINDS or picture.media_type is None:
        return picture.file_sha256
    query = select(WordImportImage.data).where(WordImportImage.import_id == import_id, WordImportImage.asset_id == picture.asset_id)
    return hashlib.sha256(await session.scalar(query) or b"").hexdigest()


def _round_width(width_mm: float | None) -> float | None:
    return None if width_mm is None else round(width_mm, 1)
