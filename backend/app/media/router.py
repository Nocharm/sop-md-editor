"""그림 API — 아이콘 사전(읽기 · 올리기는 로그인한 누구나, 올리기 · 합치기는 관리자)과 문서 그림."""

from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.directory import load_person_names
from app.ids import PathId
from app.media import assets, icons
from app.media.images import IMAGE_HEADERS, MAX_ASSET_BYTES, MAX_ICON_BYTES
from app.media.models import Icon
from app.sysadmin import require_sysadmin
from app.text_input import StoredText

router = APIRouter(prefix="/api", tags=["media"])

NameForm = Annotated[StoredText, Form(min_length=1, max_length=200)]


class IconOut(BaseModel):
    key: str
    name_ko: str
    name_en: str
    status: str
    merged_into: str | None
    created_by: str
    created_by_name: str  # 직원 표에 없으면 빈 글


class MergeIconIn(BaseModel):
    into: StoredText


class AssetOut(BaseModel):
    id: str
    media_type: str
    filename: str
    size: int


async def _load_icon_outs(session: AsyncSession, found: Sequence[Icon]) -> list[IconOut]:
    names = await load_person_names(session, (icon.created_by for icon in found))
    return [
        IconOut(
            key=icon.key, name_ko=icon.name_ko, name_en=icon.name_en, status=icon.status, merged_into=icon.merged_into,
            created_by=icon.created_by, created_by_name=names.get(icon.created_by, ""),
        )
        for icon in found
    ]  # fmt: skip


async def _load_icon_out(session: AsyncSession, icon: Icon) -> IconOut:
    return (await _load_icon_outs(session, [icon]))[0]


def _build_image_response(media_type: str, data: bytes) -> Response:
    return Response(content=data, media_type=media_type, headers=IMAGE_HEADERS)


@router.get("/icons", response_model=list[IconOut])
async def get_icons(_: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> list[IconOut]:
    return await _load_icon_outs(session, await icons.list_icons(session))


@router.post("/icons", response_model=IconOut, status_code=201)
async def create_icon(
    key: Annotated[StoredText, Form(max_length=100)],
    name_ko: NameForm,
    name_en: NameForm,
    file: Annotated[UploadFile, File()],
    actor: str = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> IconOut:
    data = await file.read(MAX_ICON_BYTES + 1)  # 한도 + 1바이트만 읽어 큰 파일이 메모리를 채우지 않게
    icon = await icons.register_icon(session, actor=actor, key=key, name_ko=name_ko, name_en=name_en, data=data)
    return await _load_icon_out(session, icon)


@router.get("/icons/{key}/image")
async def get_icon_image(key: str, _: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> Response:
    media_type, data = await icons.read_icon_image(session, key)
    return _build_image_response(media_type, data)


@router.get("/admin/icons/uses", response_model=dict[str, int])
async def get_icon_uses(_: str = Depends(require_sysadmin), session: AsyncSession = Depends(get_session)) -> dict[str, int]:
    """아이콘 열쇠 → 그것을 쓰는 문서 수. 쓰는 문서가 없는 열쇠는 들지 않는다. 원문을 모두 훑으니 목록과 따로 읽는다."""
    return await icons.count_icon_documents(session)


@router.post("/admin/icons/{key}/promote", response_model=IconOut)
async def promote_icon(key: str, admin: str = Depends(require_sysadmin), session: AsyncSession = Depends(get_session)) -> IconOut:
    return await _load_icon_out(session, await icons.promote_icon(session, actor=admin, key=key))


@router.post("/admin/icons/{key}/merge", response_model=IconOut)
async def merge_icon(
    key: str, body: MergeIconIn, admin: str = Depends(require_sysadmin), session: AsyncSession = Depends(get_session)
) -> IconOut:
    return await _load_icon_out(session, await icons.merge_icon(session, actor=admin, key=key, into=body.into))


@router.post("/documents/{document_id}/assets", response_model=AssetOut, status_code=201)
async def create_asset(
    document_id: PathId,
    file: Annotated[UploadFile, File()],
    actor: str = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> AssetOut:
    data = await file.read(MAX_ASSET_BYTES + 1)
    asset = await assets.create_asset(session, actor=actor, document_id=document_id, filename=file.filename or "", data=data)
    return AssetOut(id=asset.id, media_type=asset.media_type, filename=asset.filename, size=asset.size)


@router.get("/assets/{asset_id}")
async def get_asset(asset_id: str, _: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> Response:
    asset = await assets.read_asset(session, asset_id)
    return _build_image_response(asset.media_type, asset.data)
