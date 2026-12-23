"""들여오기 API(5단계 W5 · W7 · W8) — 계약은 docs/architecture/word-import-api.md. 로그인한 누구나 들여오고(D65), 만들기 전에는 올린 사람만 본다.

올린 파일에서 나온 바이트를 내주는 길(그림 · 원래 Word · 출력물)은 문서 그림과 같은 머리(sandbox CSP · nosniff)를 달고, 브라우저가 그릴 수 있는 PNG · JPEG와 PDF 말고는 내려받기로만 준다 —
Word 속의 SVG · HTML이 이 앱의 주소에서 열리지 않게. 모든 응답은 브라우저가 담아 두지 않는다(대외비).
"""

from typing import Annotated
from urllib.parse import quote, unquote

from fastapi import APIRouter, Depends, File, Header, Request, Response, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.checks.router import PreviewOut
from app.db import get_session
from app.documents.models import Lang
from app.documents.router import load_revision_out
from app.documents.schemas import CreatedDocumentOut, PrintFileOut, RevisionOut
from app.ids import PathId
from app.imports import printout, reimport, service
from app.imports.original import make_original_view, read_marks
from app.imports.schemas import ApplyImportIn, ChangeLayoutIn, CreateFromImportIn, IconChoicesIn, ImportOut, OriginalMarksOut, SeenVersionsIn
from app.imports.summary import build_print_out
from app.imports.views import load_import_out, load_import_preview
from app.media.images import IMAGE_HEADERS, MAX_ASSET_BYTES

NO_STORE = {"Cache-Control": "no-store"}
DOWNLOAD_TYPE = "application/octet-stream"  # 브라우저가 풀이하지 않는 종류
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PDF_TYPE = "application/pdf"


def _forbid_storing(response: Response) -> None:
    response.headers.update(NO_STORE)


router = APIRouter(prefix="/api/imports", tags=["imports"], dependencies=[Depends(_forbid_storing)])


@router.post("", response_model=ImportOut, status_code=201)
async def create_import(
    file: Annotated[UploadFile, File()], actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> ImportOut:
    return await load_import_out(session, await service.read_upload(session, actor=actor, file=file))


@router.post("/for-revision/{revision_id}", response_model=ImportOut, status_code=201)
async def create_reimport(
    revision_id: PathId, file: Annotated[UploadFile, File()], actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> ImportOut:
    """그 판에 다시 들여올 읽기(D66) — 할 수 없는 때나 사람이면 파일을 읽기 전에 거절한다. 만들기 대신 apply로 그 판에 넣는다."""
    return await load_import_out(session, await reimport.read_reimport(session, revision_id=revision_id, actor=actor, file=file))


@router.get("/{import_id}", response_model=ImportOut)
async def get_import(import_id: PathId, login_id: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> ImportOut:
    return await load_import_out(session, await service.load_import(session, import_id, login_id))


@router.delete("/{import_id}", status_code=204)
async def delete_import(import_id: PathId, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> None:
    await service.delete_import(session, import_id=import_id, actor=actor)


@router.put("/{import_id}/layout", response_model=ImportOut)
async def change_layout(
    import_id: PathId, body: ChangeLayoutIn, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> ImportOut:
    return await load_import_out(session, await service.change_layout(session, import_id=import_id, actor=actor, layout=body.layout))


@router.get("/{import_id}/preview", response_model=PreviewOut)
async def get_preview(
    import_id: PathId, lang: Lang, login_id: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> PreviewOut:
    return await load_import_preview(session, await service.load_import(session, import_id, login_id), lang)


@router.put("/{import_id}/icons", response_model=ImportOut)
async def set_icon_choices(
    import_id: PathId, body: IconChoicesIn, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> ImportOut:
    choices = {sha256: choice.model_dump() for sha256, choice in body.choices.items()}
    return await load_import_out(session, await service.set_icon_choices(session, import_id=import_id, actor=actor, choices=choices))


@router.get("/{import_id}/images/{asset_id}")
async def get_image(import_id: PathId, asset_id: str, login_id: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> Response:
    media_type, data = await service.read_image(session, import_id=import_id, login_id=login_id, asset_id=asset_id)
    headers = {**IMAGE_HEADERS, **NO_STORE}
    if media_type is None:  # 아직 PNG로 바꾸지 않은 원래 바이트 — 화면은 fetch로 받아 바꾼다
        headers["Content-Disposition"] = "attachment"
    return Response(content=data, media_type=media_type or DOWNLOAD_TYPE, headers=headers)


@router.put("/{import_id}/images/{asset_id}", response_model=ImportOut)
async def put_image(
    import_id: PathId, asset_id: str, request: Request, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> ImportOut:
    data = await _read_body(request, MAX_ASSET_BYTES + 1)
    return await load_import_out(session, await service.put_image(session, import_id=import_id, actor=actor, asset_id=asset_id, data=data))


@router.delete("/{import_id}/images/{asset_id}", response_model=ImportOut)
async def give_up_image(
    import_id: PathId, asset_id: str, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> ImportOut:
    return await load_import_out(session, await service.give_up_image(session, import_id=import_id, actor=actor, asset_id=asset_id))


@router.post("/{import_id}/document", response_model=CreatedDocumentOut, status_code=201)
async def create_document(
    import_id: PathId, body: CreateFromImportIn, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> CreatedDocumentOut:
    document, revision = await service.create_document(
        session, import_id=import_id, actor=actor, kind=body.kind, dept_code=body.dept_code, created_lang=body.created_lang, layout=body.layout,
        head={lang: head.model_dump() for lang, head in body.head.items()},
    )  # fmt: skip
    return CreatedDocumentOut(document_id=document.id, revision_id=revision.id)


@router.post("/{import_id}/apply", response_model=CreatedDocumentOut)
async def apply_import(
    import_id: PathId, body: ApplyImportIn, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> CreatedDocumentOut:
    """다시 들여온 읽기를 그 판에 — 확정 전 초안이면 그 원문을 바꾸고(앞 글은 저장 기록 import), 발행된 마지막 판이면 새 판 초안을 열어 넣는다."""
    document_id, revision_id = await reimport.apply_import(
        session, import_id=import_id, actor=actor, versions=body.versions, layout=body.layout, seen_mode=body.mode, new_lang=body.new_lang
    )
    return CreatedDocumentOut(document_id=document_id, revision_id=revision_id)


@router.post("/{import_id}/confirm", response_model=RevisionOut)
async def confirm_import(
    import_id: PathId, body: SeenVersionsIn, actor: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> RevisionOut:
    """대조 끝(D66) — 그 판 원문의 작성자 중 하나나 관리자. 확정 전에는 얼릴 수 없다(import_not_confirmed)."""
    revision = await service.confirm_import(session, import_id=import_id, actor=actor, versions=body.versions)
    return await load_revision_out(session, revision, actor)


@router.get("/{import_id}/view")
async def get_original_view(
    import_id: PathId, plain: bool = False, login_id: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> Response:
    data = await make_original_view(session, import_id=import_id, login_id=login_id, is_plain=plain)
    return Response(content=data, media_type=DOCX_TYPE, headers={**IMAGE_HEADERS, **NO_STORE, "Content-Disposition": "attachment"})


@router.get("/{import_id}/marks", response_model=OriginalMarksOut)
async def get_original_marks(
    import_id: PathId, lang: Lang, login_id: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> OriginalMarksOut:
    return OriginalMarksOut(marks=await read_marks(session, import_id=import_id, login_id=login_id, lang=lang))


@router.get("/{import_id}/file")
async def get_file(import_id: PathId, login_id: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> Response:
    file_name, data = await service.read_file(session, import_id=import_id, login_id=login_id)
    disposition = f"attachment; filename*=UTF-8''{quote(file_name, safe='')}"
    return Response(content=data, media_type=DOCX_TYPE, headers={**IMAGE_HEADERS, **NO_STORE, "Content-Disposition": disposition})


@router.delete("/{import_id}/file", status_code=204)
async def delete_file(import_id: PathId, login_id: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> None:
    await service.delete_file(session, import_id=import_id, login_id=login_id)


@router.put("/{import_id}/print", response_model=PrintFileOut)
async def put_print(
    import_id: PathId, request: Request, x_file_name: Annotated[str, Header()] = "", login_id: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> PrintFileOut | None:
    """Word에서 저장한 PDF(S14) — 본문이 그 바이트다. 앞의 것은 갈음한다. 이름은 머리 X-File-Name(퍼센트 인코딩)으로 — 주소에 실으면 uvicorn · nginx의 접속 로그에 남는다."""
    data = await _read_body(request, printout.MAX_PRINT_BYTES + 1)
    return build_print_out(await printout.put_print(session, import_id=import_id, login_id=login_id, name=unquote(x_file_name), data=data))


@router.get("/{import_id}/print")
async def get_print(import_id: PathId, login_id: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> Response:
    name, data = await printout.read_print(session, import_id=import_id, login_id=login_id)
    disposition = f"inline; filename*=UTF-8''{quote(name, safe='')}"
    return Response(content=data, media_type=PDF_TYPE, headers={**IMAGE_HEADERS, **NO_STORE, "Content-Disposition": disposition})


@router.delete("/{import_id}/print", status_code=204)
async def delete_print(import_id: PathId, login_id: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> None:
    await printout.delete_print(session, import_id=import_id, login_id=login_id)


async def _read_body(request: Request, limit: int) -> bytes:
    """본문을 limit까지만 — 끝없이 보내는 요청이 메모리를 채우지 않게."""
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) >= limit:
            break
    return bytes(data[:limit])
