"""EQUIS API 응답 꼴 — 계약은 docs/architecture/equis-api.md. 문서 API(app/documents/schemas.py)가 EquisInfoOut · EquisMatchOut을 싣는다."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel

from app.equis.models import LookupState


class EquisVersionOut(BaseModel):
    version: str
    status: str
    approved_on: date | None
    effective_on: date | None


class EquisNextOut(BaseModel):
    version: str
    status: str


class EquisRetiredOut(BaseModel):
    version: str
    status: str
    on: date | None


class EquisInfoOut(BaseModel):
    number: str  # 물은 번호 — 앞뒤 빈칸을 떼고 대문자로
    state: LookupState | Literal["pending"]  # pending = 아직 물은 적이 없다
    title: str = ""  # 모르면 title · department는 빈 글
    department: str = ""
    current: EquisVersionOut | None = None
    next: EquisNextOut | None = None
    retired: EquisRetiredOut | None = None  # 폐기 · 철회된 문서면
    url: str | None = None
    checked_at: datetime | None = None  # EQUIS가 마지막으로 답한 때 — unavailable이면 보이는 값이 그때의 것이다


class EquisLookupOut(EquisInfoOut):
    """사람이 번호로 물은 답 — 새 문서 화면이 처음 Rev.로 쓸 번호까지."""

    next_rev: str | None = None  # 현행 다음 개정의 번호 제안(documents.lifecycle.suggest_next_rev), EQUIS에 없는 번호면 "1.0" — 그 밖에 제안할 수 없으면 null


class EquisMatchOut(BaseModel):
    state: Literal["current", "in_progress"]
    version: str  # EQUIS가 적은 그대로 — Rev.와 글자가 다를 수 있다("5" ↔ "5.0")
    status: str
    approved_on: date | None
    effective_on: date | None


class EquisFailureOut(BaseModel):
    at: datetime
    reason: str


class EquisCountsOut(BaseModel):
    found: int
    not_found: int
    unavailable: int
    pending: int
    # found 가운데 — 현행이 있으면서 다음 버전이 올라가는 번호는 current와 in_progress 둘 다에 든다
    current: int
    in_progress: int
    retired: int


class EquisAdminOut(BaseModel):
    is_enabled: bool
    missing: list[str]  # 비어 있는 env 이름 — EQUIS_DOC_URL_BASE만 있으면 조회는 되고 링크만 없다
    problems: list[str]  # 채워졌지만 쓸 수 없는 설정의 짧은 코드(값은 없다)
    last_success_at: datetime | None
    last_failure: EquisFailureOut | None  # 가장 최근 결과가 실패일 때만
    counts: EquisCountsOut  # 문서들이 쓰는 번호를 상태마다 센 것


class EquisTestIn(BaseModel):
    number: str | None = None  # 비우면 번호가 있는 가장 새 문서의 것


class EquisTestOut(BaseModel):
    ok: bool  # 웹훅이 답했다 — 그 번호가 EQUIS에 없는 것도 답이다
    reason: str | None
    ms: int
    state: LookupState
