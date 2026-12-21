"""PDF 서비스 — 판 원문을 Typst로 조판(초안은 그때그때 DRAFT 물자국과 함께, 얼린 · 발행 판은 보관본)하고 보관본을 쓰고 읽는다."""

import asyncio
import hashlib
import logging
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import now
from app.dialect import DocTree, build_doc_tree, parse_document
from app.documents import service as documents
from app.documents.models import Lang, Revision
from app.errors import raise_rule
from app.media.assets import load_asset_ids, read_asset
from app.media.icons import load_icon_views, read_icon_image
from app.pdf.build import build_pdf, has_print_form
from app.pdf.models import RevisionPdf

logger = logging.getLogger(__name__)

PDF_MAX_CONCURRENCY = 2  # 동시 조판 수 — 단일 워커 CPU, 넘으면 차례를 기다린다. 늘리면 긴 문서 여럿이 다른 요청을 늦춘다
FILENAME_PART_MAX = 100  # 파일 이름 조각(문서 번호 · Rev.) 길이 — 머리 값은 길이 제한이 없다
FILE_EXTENSIONS = {"image/png": "png", "image/jpeg": "jpg", "image/svg+xml": "svg"}  # 그림 종류(sniff_image) → Typst가 읽는 확장자
_FILENAME_UNSAFE_RE = re.compile(r'[\\/:*?"<>|\s\x00-\x1f\x7f]')  # 경로 · Windows가 막는 글자 · 공백 · 제어 글자

_typesetting = asyncio.Semaphore(PDF_MAX_CONCURRENCY)


@dataclass(frozen=True)
class RenderedPdf:
    data: bytes
    filename: str
    draft: bool


async def render_revision_pdf(session: AsyncSession, *, revision_id: int, lang: Lang) -> RenderedPdf:
    """초안은 DRAFT 물자국으로 조판, 얼린 · 발행 판은 보관본 — 보관본이 없으면(얼림 API 전에 얼린 판) 물자국 없이 조판만 하고 저장하지 않는다."""
    revision = await documents.load_revision(session, revision_id)
    source = await documents.load_source(session, revision_id, lang)
    tree = await asyncio.to_thread(_build_tree, source.source)  # 긴 원문의 해석이 다른 요청을 막지 않게
    is_draft = revision.state == "draft"
    filename = build_pdf_filename(tree["meta"], lang, is_draft)
    if not is_draft:
        stored = await load_stored_pdf(session, revision_id=revision_id, lang=lang)
        if stored is not None:
            return RenderedPdf(stored, filename, draft=False)
    data = await typeset_revision(session, revision, tree, lang=lang, draft=is_draft)
    return RenderedPdf(data, filename, draft=is_draft)


async def typeset_revision(session: AsyncSession, revision: Revision, tree: DocTree, *, lang: Lang, draft: bool) -> bytes:
    """판의 나무를 그 문서 종류의 인쇄 꼴로 — 그림을 읽고, 세마포어 안에서 스레드로 조판한다. 얼림(T14)도 이 길로 뽑는다."""
    document = await documents.load_document(session, revision.document_id)
    if not has_print_form(document.kind):
        raise_rule(422, "pdf_failed", reason="no_print_form", kind=document.kind)
    files = await _load_files(session, tree, document_id=document.id, lang=lang)
    async with _typesetting:
        try:
            return await asyncio.to_thread(build_pdf, tree, kind=document.kind, draft=draft, files=files)
        except RuntimeError as exc:  # typst.TypstError도 RuntimeError
            error = type(exc).__name__
    # except 밖에서 거절 — Typst 메시지에는 원문 글이 실릴 수 있어 예외를 잇지도 남기지도 않고 클래스 이름만 로그에
    logger.warning("pdf build failed", extra={"revision_id": revision.id, "error": error})
    raise_rule(422, "pdf_failed")


async def store_revision_pdf(session: AsyncSession, *, revision_id: int, lang: Lang, data: bytes, actor: str) -> None:
    """얼린 판의 보관본을 둔다(있으면 바꾼다). commit은 부르는 쪽이 한다 — 얼림과 한 트랜잭션."""
    row = await _find_stored_pdf(session, revision_id, lang)
    digest = hashlib.sha256(data).hexdigest()
    if row is None:
        session.add(RevisionPdf(revision_id=revision_id, lang=lang, data=data, sha256=digest, created_by=actor, created_at=now()))
    else:
        row.data, row.sha256, row.created_by, row.created_at = data, digest, actor, now()
    await session.flush()


async def delete_stored_pdfs(session: AsyncSession, *, revision_id: int) -> dict[str, str]:
    """얼림을 풀 때 보관본을 지우고 지운 것의 sha256을 언어별로 돌려준다(사건에 남긴다 — D8). commit은 부르는 쪽이 한다."""
    query = select(RevisionPdf.lang, RevisionPdf.sha256).where(RevisionPdf.revision_id == revision_id).order_by(RevisionPdf.lang)
    digests = dict((await session.execute(query)).tuples().all())
    await session.execute(delete(RevisionPdf).where(RevisionPdf.revision_id == revision_id))
    return digests


async def load_stored_pdf(session: AsyncSession, *, revision_id: int, lang: Lang) -> bytes | None:
    row = await _find_stored_pdf(session, revision_id, lang)
    return None if row is None else row.data


def build_pdf_filename(meta: Mapping[str, str], lang: str, draft: bool) -> str:
    """예: SOP-QA-001_Rev4_ko.pdf, 초안은 …_ko_DRAFT.pdf. 문서 번호가 없으면 "document", Rev.가 없으면 그 조각을 뺀다."""
    doc_no = _clean_filename_part(meta.get("doc_no", "")) or "document"
    rev = _clean_filename_part(meta.get("rev", ""))
    parts = [doc_no, *([f"Rev{rev}"] if rev else []), lang, *(["DRAFT"] if draft else [])]
    return "_".join(parts) + ".pdf"


def _clean_filename_part(value: str) -> str:
    return _FILENAME_UNSAFE_RE.sub("_", value.strip())[:FILENAME_PART_MAX]


def _build_tree(source: str) -> DocTree:
    return build_doc_tree(parse_document(source))


async def _find_stored_pdf(session: AsyncSession, revision_id: int, lang: str) -> RevisionPdf | None:
    query = select(RevisionPdf).where(RevisionPdf.revision_id == revision_id, RevisionPdf.lang == lang)
    return (await session.execute(query)).scalar_one_or_none()


async def _load_files(session: AsyncSession, tree: DocTree, *, document_id: int, lang: str) -> dict[str, tuple[str, bytes]]:
    """나무가 쓰는 그림만 — 사전에 있는 아이콘(합쳐진 키는 끝 아이콘 그림)과 이 문서에 올린 그림. 없는 것은 인쇄 꼴이 [키] 글로 찍는다."""
    icon_keys, asset_ids = _find_media(tree)
    files: dict[str, tuple[str, bytes]] = {}
    if icon_keys:
        known = (await load_icon_views(session, lang)).keys()
        for key in sorted(icon_keys & known):
            media_type, data = await read_icon_image(session, key)
            files[f"icon:{key}"] = (FILE_EXTENSIONS[media_type], data)
    if asset_ids:
        for asset_id in sorted(asset_ids & await load_asset_ids(session, document_id)):
            asset = await read_asset(session, asset_id)
            files[f"asset:{asset_id}"] = (FILE_EXTENSIONS[asset.media_type], asset.data)
    return files


def _find_media(tree: DocTree) -> tuple[set[str], set[str]]:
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
