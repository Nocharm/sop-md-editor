"""그림 API — 아이콘 사전(읽기 · 올리기는 로그인한 누구나, 올리기 · 합치기는 관리자)과 문서 그림."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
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


class MergeIconIn(BaseModel):
    into: StoredText


class AssetOut(BaseModel):
    id: str
    media_type: str
    filename: str
    size: int


def _build_icon_out(icon: Icon) -> IconOut:
    return IconOut(
        key=icon.key, name_ko=icon.name_ko, name_en=icon.name_en, status=icon.status, merged_into=icon.merged_into, created_by=icon.created_by
    )


def _build_image_response(media_type: str, data: bytes) -> Response:
    return Response(content=data, media_type=media_type, headers=IMAGE_HEADERS)


@router.get("/icons", response_model=list[IconOut])
async def get_icons(_: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> list[IconOut]:
    return [_build_icon_out(icon) for icon in await icons.list_icons(session)]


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
    return _build_icon_out(icon)


@router.get("/icons/{key}/image")
async def get_icon_image(key: str, _: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> Response:
    media_type, data = await icons.read_icon_image(session, key)
    return _build_image_response(media_type, data)


@router.post("/admin/icons/{key}/promote", response_model=IconOut)
async def promote_icon(key: str, admin: str = Depends(require_sysadmin), session: AsyncSession = Depends(get_session)) -> IconOut:
    return _build_icon_out(await icons.promote_icon(session, actor=admin, key=key))


@router.post("/admin/icons/{key}/merge", response_model=IconOut)
async def merge_icon(
    key: str, body: MergeIconIn, admin: str = Depends(require_sysadmin), session: AsyncSession = Depends(get_session)
) -> IconOut:
    return _build_icon_out(await icons.merge_icon(session, actor=admin, key=key, into=body.into))


@router.post("/documents/{document_id}/assets", response_model=AssetOut, status_code=201)
async def create_asset(
    document_id: int,
    file: Annotated[UploadFile, File()],
    actor: str = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> AssetOut:
    data = await file.read(MAX_ASSET_BYTES + 1)
    filename = (file.filename or "image").replace("\\", "/").rsplit("/", 1)[-1] or "image"
    asset = await assets.create_asset(session, actor=actor, document_id=document_id, filename=filename, data=data)
    return AssetOut(id=asset.id, media_type=asset.media_type, filename=asset.filename, size=asset.size)


@router.get("/assets/{asset_id}")
async def get_asset(asset_id: str, _: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> Response:
    asset = await assets.read_asset(session, asset_id)
    return _build_image_response(asset.media_type, asset.data)
