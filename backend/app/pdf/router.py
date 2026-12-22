"""PDF API — 판의 PDF 한 파일 받기(읽을 수 있는 누구나 — D10). 두 언어면 영어 세트 → 한국어 세트(D28), 초안은 DRAFT 물자국, 얼린 · 발행 판은 보관본."""

from urllib.parse import quote

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import get_current_user
from app.db import get_session
from app.ids import PathId
from app.pdf import service

router = APIRouter(prefix="/api", tags=["pdf"])


@router.get("/revisions/{revision_id}/pdf")
async def get_revision_pdf(revision_id: PathId, _: str = Depends(get_current_user), session: AsyncSession = Depends(get_session)) -> Response:
    # 언어를 고르던 ?lang=은 없다 — 남은 질의는 FastAPI가 무시하고 판의 PDF 한 파일을 준다
    pdf = await service.render_revision_pdf(session, revision_id=revision_id)
    # filename*만 — 문서 번호에 한글이 올 수 있어 RFC 5987 UTF-8 꼴로 싣는다
    disposition = f"attachment; filename*=UTF-8''{quote(pdf.filename, safe='')}"
    return Response(content=pdf.data, media_type="application/pdf", headers={"Content-Disposition": disposition})
