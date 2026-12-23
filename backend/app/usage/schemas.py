"""사용량 대시보드의 응답 꼴 — 계약 docs/architecture/usage-api.md."""

from datetime import date, datetime

from pydantic import BaseModel

from app.documents.schemas import DocumentRefOut, PersonOut


class TileOut(BaseModel):
    count: int
    before: int | None  # 바로 앞의 같은 길이 — 기록이 거기까지 닿지 않으면 null(0으로 견주면 모두 늘어난 것으로 보인다)
    series: list[int]  # 추세선의 점, 오래된 것부터 — 점마다 그날까지 series_days일의 수, 점 사이는 series_step일


class TilesOut(BaseModel):
    people: TileOut  # 앱을 쓴 사람
    documents: TileOut  # 새 문서
    confirmed: TileOut  # 확정한 개정
    pdfs: TileOut  # PDF를 받은 것


class DayOut(BaseModel):
    day: date
    people: int


class FeatureUseOut(BaseModel):
    key: str  # features.SHOWN_FEATURES
    uses: int
    people: int


class DepartmentUseOut(BaseModel):
    dept_code: str | None  # null — 직원 표에 없거나 부서가 없는 사람
    name: str  # 부서 표에서 사라진 코드면 두 이름 모두 빈 글
    name_ko: str
    people: int


class PersonUseOut(BaseModel):
    person: PersonOut
    last_at: datetime
    documents: int  # 글을 저장한 문서의 수
    writes: int
    comments: int
    activity: list[int]  # 최근 14일(기간과 상관없이), 오래된 날부터 — 0(없음) ~ 3(많음)


class StuckDocumentOut(BaseModel):
    document: DocumentRefOut
    revision_id: int
    touched_at: datetime
    days: int  # 마지막으로 손댄 뒤 지난 날


class StuckOut(BaseModel):
    count: int  # 멈춘 문서 모두
    documents: list[StuckDocumentOut]  # 오래된 것부터 열까지


class UsageOut(BaseModel):
    days: int
    dept_code: str | None  # 거른 부서 — 부른 그대로
    start: date
    end: date  # 오늘(KST)
    since: date | None  # 처음 센 날(거르기와 상관없이) — null이면 아직 센 것이 없다
    series_days: int
    series_step: int
    tiles: TilesOut
    daily: list[DayOut]
    features: list[FeatureUseOut]
    departments: list[DepartmentUseOut]
    persons: list[PersonUseOut]
    stuck: StuckOut
