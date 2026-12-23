"""PDF 서비스 — 판의 PDF 한 파일(원문마다 한 세트, 영어 → 한국어 — D28)을 Typst로 조판(초안은 그때그때 DRAFT 물자국과 함께,
얼린 · 발행 판은 보관본)하고 판마다 하나인 보관본을 쓰고 읽는다."""

import asyncio
import hashlib
import logging
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import now
from app.dialect import DocTree, build_doc_tree, parse_document
from app.dialect.numbers import StepNumbers
from app.documents import service as documents
from app.documents.models import Lang, Revision, RevisionSource
from app.errors import raise_rule
from app.media.assets import load_asset_ids, read_asset
from app.media.icons import load_icon_views, read_icon_image
from app.pdf.build import FILE_EXTENSIONS, build_pdf, has_print_form, typst_slots
from app.pdf.models import RevisionPdf
from app.pdf.typst_process import TIMEOUT, TypstFailed
from app.templates.service import load_rules

logger = logging.getLogger(__name__)

PRINT_ORDER: tuple[Lang, ...] = documents.PRINT_LANGS  # 세트 차례 — 영어 → 한국어(U13). 값은 더할 언어 차례와 같은 한 곳(documents.service)
FILENAME_PART_MAX = 100  # 파일 이름 조각(문서 번호 · Rev.) 길이 — 머리 값은 길이 제한이 없다
_FILENAME_UNSAFE_RE = re.compile(r'[\\/:*?"<>|\s\x00-\x1f\x7f]')  # 경로 · Windows가 막는 글자 · 공백 · 제어 글자


@dataclass(frozen=True)
class RenderedPdf:
    data: bytes
    filename: str
    draft: bool


async def render_revision_pdf(session: AsyncSession, *, revision_id: int) -> RenderedPdf:
    """판의 PDF 한 파일 — 원문마다 한 세트를 PRINT_ORDER 차례로. 초안은 DRAFT 물자국으로 조판, 얼린 · 발행 판은 보관본 —
    보관본이 없으면(얼림 API 전에 얼린 판) 물자국 없이 조판만 하고 저장하지 않는다. 이름의 문서 번호 · Rev.는 첫 세트 머리."""
    revision = await documents.load_revision(session, revision_id)
    sources = await _load_print_sources(session, revision_id)
    if not sources:
        raise_rule(404, "source_not_found")  # 판은 늘 원문을 하나 이상 갖고 만들어진다 — 빈 PDF 대신 원문이 없다고
    langs = [source.lang for source in sources]
    is_draft = revision.state == "draft"
    if not is_draft:
        stored = await load_stored_pdf(session, revision_id=revision_id)
        if stored is not None:
            meta = await asyncio.to_thread(_read_front_matter, sources[0].source)  # 이름에 쓸 첫 세트 머리만 — 보관본을 줄 때 모든 언어를 해석하지 않게
            return RenderedPdf(stored, build_pdf_filename(meta, langs, False), draft=False)
    rules = await load_rules(session, revision.rule_set_id)
    trees = await asyncio.to_thread(_build_trees, [(source.lang, source.source) for source in sources], rules.numbering_steps)  # 긴 원문의 해석이 다른 요청을 막지 않게
    data = await typeset_revision(session, revision, trees, draft=is_draft)
    return RenderedPdf(data, build_pdf_filename(trees[langs[0]]["meta"], langs, is_draft), draft=is_draft)


async def typeset_revision(session: AsyncSession, revision: Revision, trees: Mapping[str, DocTree], *, draft: bool) -> bytes:
    """판의 세트들(언어 → 나무)을 그 문서 종류의 인쇄 꼴로 한 파일에 — 세트는 PRINT_ORDER 차례, 그림은 세트들이 쓰는 것을 모두 읽고,
    세마포어 안에서 스레드로 조판한다. 얼림도 이 길로 한 번 뽑는다(두 언어면 두 세트)."""
    document = await documents.load_document(session, revision.document_id)
    if not has_print_form(document.kind):
        raise_rule(422, "pdf_failed", reason="no_print_form", kind=document.kind)
    ordered = [trees[lang] for lang in _sort_print_langs(trees)]
    async with typst_slots:
        files, widths = await _load_files(session, trees, document_id=document.id)  # 자리를 얻은 뒤에 — 줄 선 요청마다 그림을 한 벌씩 쥐지 않게
        try:
            return await asyncio.to_thread(build_pdf, ordered, kind=document.kind, draft=draft, files=files, widths=widths)
        except TypstFailed as exc:
            failure = exc
    logger.warning("pdf build failed", extra={"revision_id": revision.id, "error": failure.reason})
    if failure.is_too_heavy:
        raise_rule(422, "pdf_failed", reason="too_heavy")
    if failure.reason == TIMEOUT:
        raise_rule(422, "pdf_failed", reason="timeout")
    raise_rule(422, "pdf_failed")


async def store_revision_pdf(session: AsyncSession, *, revision_id: int, data: bytes, actor: str) -> None:
    """얼린 판의 보관본을 둔다 — 판마다 하나(있으면 바꾼다). commit은 부르는 쪽이 한다 — 얼림과 한 트랜잭션."""
    row = await _find_stored_pdf(session, revision_id)
    digest = hashlib.sha256(data).hexdigest()
    if row is None:
        session.add(RevisionPdf(revision_id=revision_id, data=data, sha256=digest, created_by=actor, created_at=now()))
    else:
        row.data, row.sha256, row.created_by, row.created_at = data, digest, actor, now()
    await session.flush()


async def delete_stored_pdfs(session: AsyncSession, *, revision_id: int) -> str | None:
    """얼림을 풀 때 보관본을 지우고 지운 것의 sha256을 돌려준다(사건에 남긴다 — D8), 보관본이 없었으면 None. commit은 부르는 쪽이 한다."""
    digest = (await session.execute(select(RevisionPdf.sha256).where(RevisionPdf.revision_id == revision_id))).scalar_one_or_none()
    await session.execute(delete(RevisionPdf).where(RevisionPdf.revision_id == revision_id))
    return digest


async def load_stored_pdf(session: AsyncSession, *, revision_id: int) -> bytes | None:
    row = await _find_stored_pdf(session, revision_id)
    return None if row is None else row.data


def build_pdf_filename(meta: Mapping[str, str], langs: Sequence[str], draft: bool) -> str:
    """예: SOP-QA-001_Rev4_en-ko.pdf(두 언어 — 세트 차례), 한 언어는 SOP-QA-001_Rev4_ko.pdf, 초안은 …_DRAFT.pdf.
    meta는 첫 세트의 머리 — 문서 번호가 없으면 "document", Rev.가 없으면 그 조각을 뺀다."""
    doc_no = _clean_filename_part(meta.get("doc_no", "")) or "document"
    rev = _clean_filename_part(meta.get("rev", ""))
    parts = [doc_no, *([f"Rev{rev}"] if rev else []), "-".join(langs), *(["DRAFT"] if draft else [])]
    return "_".join(parts) + ".pdf"


def _clean_filename_part(value: str) -> str:
    return _FILENAME_UNSAFE_RE.sub("_", value.strip())[:FILENAME_PART_MAX]


def _sort_print_langs(langs: Iterable[str]) -> list[str]:
    """세트 차례 — PRINT_ORDER. 모르는 언어는 조용히 빼지 않고 ValueError(문서 언어는 DB가 en · ko로 좁힌다)."""
    return sorted(langs, key=PRINT_ORDER.index)


def _build_trees(sources: Sequence[tuple[str, str]], steps: StepNumbers) -> dict[str, DocTree]:
    return {lang: build_doc_tree(parse_document(text), steps=steps) for lang, text in sources}


def _read_front_matter(source: str) -> Mapping[str, str]:
    return parse_document(source).front_matter


async def _load_print_sources(session: AsyncSession, revision_id: int) -> list[RevisionSource]:
    query = select(RevisionSource).where(RevisionSource.revision_id == revision_id)
    by_lang = {source.lang: source for source in (await session.execute(query)).scalars()}
    return [by_lang[lang] for lang in _sort_print_langs(by_lang)]


async def _find_stored_pdf(session: AsyncSession, revision_id: int) -> RevisionPdf | None:
    return (await session.execute(select(RevisionPdf).where(RevisionPdf.revision_id == revision_id))).scalar_one_or_none()


async def _load_files(
    session: AsyncSession, trees: Mapping[str, DocTree], *, document_id: int
) -> tuple[dict[str, tuple[str, bytes]], dict[str, float]]:
    """세트들이 쓰는 그림 모두와 폭을 아는 그림의 폭(Word에서 온 것, D61) — 한 세트에만 있는 그림도(D28). 사전에 있는 아이콘(합쳐진 키는 끝 아이콘 그림,
    언어마다 그 언어의 사전에서 아는 키만)과 이 문서에 올린 그림, 같은 키 · id는 세트끼리 한 파일을 나눈다. 없는 것은 인쇄 꼴이 [키] 글로 찍는다."""
    icon_keys: set[str] = set()
    asset_ids: set[str] = set()
    for lang, tree in trees.items():
        keys, ids = find_media(tree)
        if keys:
            icon_keys |= keys & (await load_icon_views(session, lang)).keys()
        asset_ids |= ids
    files: dict[str, tuple[str, bytes]] = {}
    widths: dict[str, float] = {}
    for key in sorted(icon_keys):
        media_type, data = await read_icon_image(session, key)
        files[f"icon:{key}"] = (FILE_EXTENSIONS[media_type], data)
    if asset_ids:
        for asset_id in sorted(asset_ids & await load_asset_ids(session, document_id)):
            asset = await read_asset(session, asset_id)
            files[f"asset:{asset_id}"] = (FILE_EXTENSIONS[asset.media_type], asset.data)
            if asset.width_mm is not None:
                widths[f"asset:{asset_id}"] = asset.width_mm
    return files, widths


def find_media(tree: DocTree) -> tuple[set[str], set[str]]:
    """나무 전체에서 아이콘 키와 그림 id — 표 칸 · 목록 · 상자 안까지."""
    icon_keys: set[str] = set()
    asset_ids: set[str] = set()
    stack: list[Any] = [tree["blocks"]]
    while stack:
        item = stack.pop()
        if isinstance(item, list):
            stack.extend(item)
        elif isinstance(item, dict):
            if item.get("t") == "icon":
                icon_keys.add(item["key"])
            elif item.get("t") in ("img", "figure") and item.get("asset") is not None:
                asset_ids.add(item["asset"])
            stack.extend(value for value in item.values() if isinstance(value, list | dict))
    return icon_keys, asset_ids
