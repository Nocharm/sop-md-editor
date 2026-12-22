"""문서 그림 서비스 — 그 문서 draft 판 원문의 작성자만 올린다(판정은 documents.service.can_write_source 한 곳). Word 들여오기는 문서를 만들며 add_asset으로 함께 넣는다."""

import hashlib
import secrets
import string

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.documents.models import Revision, RevisionSource
from app.documents.service import can_write_source, load_document
from app.errors import raise_rule
from app.media.images import ASSET_TYPES, MAX_ASSET_BYTES, ensure_printable_image, sniff_image
from app.media.models import Asset
from app.text_input import has_unstorable_char

_ID_ALPHABET = string.ascii_lowercase + string.digits  # 방언의 asset:a-[a-z0-9]{8}과 같은 글자
FILENAME_MAX = 255  # assets.filename 칸 길이 — 넘으면 Postgres가 거절한다
DEFAULT_FILENAME = "image"
_ID_TRIES = 5  # 36^8 가운데 겹칠 일은 사실상 없다 — 겹치면 새로 뽑는 횟수


def generate_asset_id() -> str:
    return "a-" + "".join(secrets.choice(_ID_ALPHABET) for _ in range(8))


def clean_filename(filename: str, default: str = DEFAULT_FILENAME) -> str:
    """저장할 파일 이름 — 경로를 떼고, NUL 같은 못 담는 글자가 있거나 비면 기본 이름, 칸 길이로 자른다."""
    name = filename.replace("\\", "/").rsplit("/", 1)[-1]
    if not name or has_unstorable_char(name):
        return default
    return name[:FILENAME_MAX]


async def _is_draft_author(session: AsyncSession, document_id: int, login_id: str) -> bool:
    query = (
        select(Revision, RevisionSource)
        .join(RevisionSource, RevisionSource.revision_id == Revision.id)
        .where(Revision.document_id == document_id, Revision.state == "draft")
    )
    return any(can_write_source(revision, source, login_id) for revision, source in (await session.execute(query)).all())


async def create_asset(session: AsyncSession, *, actor: str, document_id: int, filename: str, data: bytes) -> Asset:
    await load_document(session, document_id)
    if not await _is_draft_author(session, document_id, actor):
        raise_rule(403, "not_author")
    if len(data) > MAX_ASSET_BYTES:
        raise_rule(413, "file_too_large", max_bytes=MAX_ASSET_BYTES)
    media_type = sniff_image(data)
    if media_type not in ASSET_TYPES:
        raise_rule(422, "image_invalid")
    await ensure_printable_image(media_type, data)
    asset = add_asset(
        session, asset_id=await draw_asset_id(session), actor=actor, document_id=document_id, filename=filename, media_type=media_type, data=data
    )
    await session.commit()
    return asset


async def draw_asset_id(session: AsyncSession) -> str:
    """아직 쓰지 않은 자산 id 하나."""
    asset_id = generate_asset_id()
    for _ in range(_ID_TRIES):
        if await session.get(Asset, asset_id) is None:
            break
        asset_id = generate_asset_id()
    return asset_id


def add_asset(
    session: AsyncSession, *, asset_id: str, actor: str, document_id: int, filename: str, media_type: str, data: bytes, width_mm: float | None = None
) -> Asset:
    """검사를 마친 그림을 문서에 넣는다 — 권한 · 그림 검사 · commit은 부르는 쪽(올리기는 create_asset, 들여오기는 문서와 한 트랜잭션)."""
    asset = Asset(
        id=asset_id, document_id=document_id, filename=clean_filename(filename), media_type=media_type, data=data,
        sha256=hashlib.sha256(data).hexdigest(), size=len(data), width_mm=width_mm, created_by=actor,
    )  # fmt: skip
    session.add(asset)
    return asset


async def load_asset_ids(session: AsyncSession, document_id: int) -> set[str]:
    return set((await session.execute(select(Asset.id).where(Asset.document_id == document_id))).scalars())


async def read_asset(session: AsyncSession, asset_id: str) -> Asset:
    asset = await session.get(Asset, asset_id)
    if asset is None:
        raise_rule(404, "asset_not_found")
    return asset
