"""EQUIS 조회 API — 로그인한 누구나 문서 번호 하나를 지금 조회한다. 계약은 docs/architecture/equis-api.md."""

from fastapi import APIRouter, Depends, Query

from app.auth import get_current_user
from app.documents.lifecycle import suggest_next_rev
from app.equis.rules import read_number
from app.equis.schemas import EquisLookupOut
from app.equis.service import lookup_now
from app.equis.views import build_equis_info
from app.errors import raise_rule
from app.settings import settings

router = APIRouter(prefix="/api/equis", tags=["equis"])

FIRST_REV = "1.0"  # EQUIS에 없는 번호 — 처음 만드는 문서로 본다(설계 S21)


@router.get("/lookup", response_model=EquisLookupOut)
async def look_up_number(number: str = Query(), fresh: bool = Query(False), _: str = Depends(get_current_user)) -> EquisLookupOut | None:
    """10분 안의 결과가 있으면 그것, 없으면 웹훅에 묻고 답을 기다린다(최대 10초쯤). fresh=true면 늘 묻는다. EQUIS가 답하지 않는 것은 오류가 아니라 state unavailable이다."""
    if not settings.is_equis_configured():
        raise_rule(503, "equis_not_configured")
    wanted = read_number(number)
    if wanted is None:
        raise_rule(422, "equis_number_invalid")
    info = build_equis_info(wanted, {wanted: await lookup_now(wanted, fresh=fresh)})
    if info is None:
        return None
    if info.state == "not_found":
        next_rev = FIRST_REV
    else:
        next_rev = suggest_next_rev(info.current.version) if info.current is not None else ""
    return EquisLookupOut(**info.model_dump(), next_rev=next_rev or None)
