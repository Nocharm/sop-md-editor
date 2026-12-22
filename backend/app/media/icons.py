"""아이콘 사전 서비스 — 올리기(provisional) · official로 올리기 · 합치기 · 방언이 읽는 IconView."""

import hashlib
import re

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.clock import now
from app.dialect import ICON_KEY_PATTERN
from app.dialect.types import IconView
from app.errors import raise_rule
from app.media.images import ICON_TYPES, MAX_ICON_BYTES, ensure_printable_image, sniff_image
from app.media.models import Icon


async def load_icon(session: AsyncSession, key: str) -> Icon:
    icon = await session.get(Icon, key)
    if icon is None:
        raise_rule(404, "icon_not_found")
    return icon


async def list_icons(session: AsyncSession) -> list[Icon]:
    return list((await session.execute(select(Icon).order_by(Icon.key))).scalars())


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
    icon = Icon(
        key=key, name_ko=name_ko, name_en=name_en, media_type=media_type, image=data,
        sha256=hashlib.sha256(data).hexdigest(), status="provisional", created_by=actor,
    )  # fmt: skip
    session.add(icon)
    try:
        await session.commit()
    except IntegrityError:  # 같은 키를 동시에 올린 쪽
        await session.rollback()
        raise_rule(409, "icon_exists")
    return icon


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
