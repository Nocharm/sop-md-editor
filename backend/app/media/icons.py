"""아이콘 사전 서비스 — 올리기(provisional) · official로 올리기 · 합치기 · 방언이 읽는 IconView · Word 속 그림 파일로 찾기(D62)."""

import asyncio
import hashlib
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from sqlalchemy import and_, func, select, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import now
from app.dialect import ICON_KEY_PATTERN
from app.dialect.inline_icons import ICON_RE
from app.dialect.types import IconView
from app.documents.models import Document, Revision, RevisionSource
from app.documents.practice import IS_REAL
from app.errors import raise_rule
from app.media.images import ICON_TYPES, MAX_ICON_BYTES, ensure_printable_image, sniff_image
from app.media.models import Icon, IconAlias

SCANNED_AT_ONCE = 20  # 한 번에 읽는 원문 — 늘리면 그만큼의 글이 한꺼번에 메모리에 선다


async def load_icon(session: AsyncSession, key: str) -> Icon:
    icon = await session.get(Icon, key)
    if icon is None:
        raise_rule(404, "icon_not_found")
    return icon


async def list_icons(session: AsyncSession) -> list[Icon]:
    return list((await session.execute(select(Icon).order_by(Icon.key))).scalars())


@dataclass(frozen=True)
class IconSample:
    key: str
    name_ko: str
    name_en: str
    status: str


async def list_icon_samples(session: AsyncSession, limit: int) -> list[IconSample]:
    """사전의 앞 몇 개, 정하기를 기다리는 임시 아이콘부터 — 그림 바이트 없이 읽는다. 합쳐진 것은 뺀다."""
    query = select(Icon.key, Icon.name_ko, Icon.name_en, Icon.status).where(Icon.status != "merged").order_by(Icon.status != "provisional", Icon.key).limit(limit)
    return [IconSample(*row) for row in (await session.execute(query)).tuples()]


async def count_icon_documents(session: AsyncSession) -> dict[str, int]:
    """아이콘 열쇠마다 그것을 쓰는 문서 수 — 문서마다 마지막 판의 원문(두 언어)을 읽는다. 합쳐진 옛 열쇠도 원문에 적힌 그대로 센다.

    원문은 크다 — 아이콘이 든 것만 조금씩 읽고, 훑는 것은 스레드에서."""
    latest = select(Revision.document_id, func.max(Revision.seq).label("seq")).group_by(Revision.document_id).subquery()
    query = (
        select(Revision.document_id, RevisionSource.source)
        .join(latest, and_(latest.c.document_id == Revision.document_id, latest.c.seq == Revision.seq))
        .join(RevisionSource, RevisionSource.revision_id == Revision.id)
        .join(Document, Document.id == Revision.document_id)
        .where(IS_REAL, RevisionSource.source.contains(":icon["))
    )
    users: dict[str, set[int]] = defaultdict(set)
    async for rows in (await session.stream(query)).partitions(SCANNED_AT_ONCE):
        for document_id, keys in await asyncio.to_thread(_find_icon_keys, [(row.document_id, row.source) for row in rows]):
            for key in keys:
                users[key].add(document_id)
    return {key: len(documents) for key, documents in users.items()}


def _find_icon_keys(sources: Iterable[tuple[int, str]]) -> list[tuple[int, set[str]]]:
    return [(document_id, set(ICON_RE.findall(source))) for document_id, source in sources]


async def register_icon(session: AsyncSession, *, actor: str, key: str, name_ko: str, name_en: str, data: bytes) -> Icon:
    if re.fullmatch(ICON_KEY_PATTERN, key) is None:
        raise_rule(422, "icon_key_invalid")
    if len(data) > MAX_ICON_BYTES:
        raise_rule(413, "file_too_large", max_bytes=MAX_ICON_BYTES)
    media_type = sniff_image(data)
    if media_type not in ICON_TYPES:
        raise_rule(422, "image_invalid")
    if await session.get(Icon, key) is not None:
        raise_rule(409, "icon_exists")
    await ensure_printable_image(media_type, data)  # 값싼 409 다음에 — Typst 자리를 쓰지 않게(같은 키 경합은 아래 IntegrityError가 받는다)
    icon = add_icon(session, actor=actor, key=key, name_ko=name_ko, name_en=name_en, media_type=media_type, data=data)
    try:
        await session.commit()
    except IntegrityError:  # 같은 키를 동시에 올린 쪽
        await session.rollback()
        raise_rule(409, "icon_exists")
    return icon


def add_icon(session: AsyncSession, *, actor: str, key: str, name_ko: str, name_en: str, media_type: str, data: bytes) -> Icon:
    """검사를 마친 그림을 임시 아이콘으로 — 키 · 그림 검사와 commit은 부르는 쪽."""
    icon = Icon(
        key=key, name_ko=name_ko, name_en=name_en, media_type=media_type, image=data,
        sha256=hashlib.sha256(data).hexdigest(), status="provisional", created_by=actor,
    )  # fmt: skip
    session.add(icon)
    return icon


@dataclass(frozen=True)
class IconFiles:
    """Word 속 그림 파일로 아이콘을 찾는 표."""

    keys: Mapping[str, str]  # 파일 sha256 → 사전 열쇠(끝 아이콘) — 사전의 그림과 바이트가 같아 묻지 않고 쓴다
    aliases: Mapping[str, str]  # 파일 sha256 → 사람이 전에 이은 열쇠 — 다른 그림이라 사람이 봐야 한다. 합쳐진 아이콘에 이은 것은 뺀다(이은 사람이 본 그림이 아니다)
    ends: Mapping[str, str]  # 사전 열쇠 → 끝 열쇠 — 합쳐진 것만 다르다


async def load_icon_files(session: AsyncSession) -> IconFiles:
    """그림 바이트 없이 읽는다. 같은 그림이 둘이면 official이 먼저다."""
    rows = (await session.execute(select(Icon.key, Icon.sha256, Icon.merged_into).order_by(Icon.status != "official", Icon.key))).tuples().all()
    ends = {key: merged_into or key for key, _, merged_into in rows}
    keys: dict[str, str] = {}
    for key, sha256, _ in rows:
        keys.setdefault(sha256, ends[key])
    links = (await session.execute(select(IconAlias.sha256, IconAlias.icon_key))).tuples()
    return IconFiles(keys, {sha256: key for sha256, key in links if ends.get(key) == key}, ends)


async def set_icon_alias(session: AsyncSession, *, actor: str, sha256: str, key: str) -> None:
    """이 파일을 이 아이콘에 잇는다 — 마지막에 고른 것이 앞의 것을 갈음한다(틀린 것이 영영 남지 않게). commit은 부르는 쪽."""
    insert = postgresql.insert if session.get_bind().dialect.name == "postgresql" else sqlite.insert
    link = {"icon_key": key, "linked_by": actor, "linked_at": now()}
    await session.execute(insert(IconAlias).values(sha256=sha256, **link).on_conflict_do_update(index_elements=["sha256"], set_=link))


async def promote_icon(session: AsyncSession, *, actor: str, key: str) -> Icon:
    icon = await load_icon(session, key)
    if icon.status != "provisional":
        raise_rule(409, "icon_not_provisional")
    icon.status = "official"
    icon.decided_by = actor
    icon.decided_at = now()
    await session.commit()
    return icon


async def merge_icon(session: AsyncSession, *, actor: str, key: str, into: str) -> Icon:
    if key == into:
        raise_rule(422, "icon_merge_self")
    icon = await load_icon(session, key)
    target = await load_icon(session, into)
    if target.status != "official":
        raise_rule(409, "icon_not_official")
    # key로 합쳐져 있던 별칭도 into로 — 사슬을 만들지 않아 끝을 찾는 데 한 걸음이면 된다
    await session.execute(update(Icon).where(Icon.merged_into == key).values(merged_into=into))
    icon.status = "merged"
    icon.merged_into = into
    icon.decided_by = actor
    icon.decided_at = now()
    await session.commit()
    return icon


async def load_icon_views(session: AsyncSession, lang: str) -> dict[str, IconView]:
    """방언 검사가 읽는 사전 — merged는 끝의 official로, 이름은 그 아이콘의 lang."""
    icons = {icon.key: icon for icon in await list_icons(session)}
    views: dict[str, IconView] = {}
    for key, icon in icons.items():
        end = icons.get(icon.merged_into or "", icon) if icon.status == "merged" else icon
        views[key] = IconView(key=key, resolved_key=end.key, status=icon.status, name=end.name_ko if lang == "ko" else end.name_en)  # type: ignore[arg-type]
    return views


async def read_icon_image(session: AsyncSession, key: str) -> tuple[str, bytes]:
    icon = await load_icon(session, key)
    if icon.status == "merged" and icon.merged_into is not None:
        icon = await load_icon(session, icon.merged_into)
    return icon.media_type, icon.image
