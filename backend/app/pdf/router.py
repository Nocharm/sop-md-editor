"""PDF API — 판 원문의 PDF 받기(읽을 수 있는 누구나 — D10). 초안은 DRAFT 물자국, 얼린 · 발행 판은 보관본."""

from urllib.parse import quote

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.documents.models import Lang
from app.ids import PathId
from app.pdf import service

router = APIRouter(prefix="/api", tags=["pdf"])


@router.get("/revisions/{revision_id}/pdf")
async def get_revision_pdf(
    revision_id: PathId, lang: Lang, _: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)
) -> Response:
    pdf = await service.render_revision_pdf(session, revision_id=revision_id, lang=lang)
    # filename*만 — 문서 번호에 한글이 올 수 있어 RFC 5987 UTF-8 꼴로 싣는다
    disposition = f"attachment; filename*=UTF-8''{quote(pdf.filename, safe='')}"
    return Response(content=pdf.data, media_type="application/pdf", headers={"Content-Disposition": disposition})
