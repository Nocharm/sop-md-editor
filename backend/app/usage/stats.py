"""사용량 대시보드의 수 — usage_days와 문서 표를 기간과 부서로 걸러 센다. 앞 기간과 견줄 수 있는지, 활동이 몇 단계인지는 여기서 정하고 화면은 온 값을 그린다."""

from bisect import bisect_right
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from functools import partial
from typing import Any

from sqlalchemy import Select, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from app import clock
from app.clock import KST, as_kst
from app.directory import select_department_people
from app.documents.models import Document, Revision, RevisionSource, SourceSnapshot
from app.documents.practice import IS_REAL
from app.models import Department, Employee
from app.review.views import load_people
from app.usage.features import SHOWN_FEATURES, Feature
from app.usage.models import UsageDay
from app.usage.schemas import DayOut, DepartmentUseOut, FeatureUseOut, PersonUseOut, TileOut, TilesOut, UsageOut
from app.usage.stuck import find_stuck_documents

# 기간 → 추세선의 점 하나가 모으는 날 수와 점 사이의 날 수(점은 7 · 10 · 12개). 이레씩 모으면 어느 점에나 주말이 이틀씩 들어 톱니가 생기지 않는다 — 한 달은 이레 창을 사흘씩 옮긴다
SERIES = {7: (1, 1), 30: (7, 3), 90: (7, 7)}
ACTIVITY_DAYS = 14
ACTIVITY_STEPS = (1, 3, 8)  # 하루에 쓴 수가 이만큼부터 1 · 2 · 3단계 — 들여다봄 · 조금 씀 · 하루 내내 씀. 이어 쓴 것은 한 번이라 여덟이면 많다

PersonDays = Mapping[str, Mapping[date, int]]  # 로그인 id → 날 → 그날 쓴 수(기능을 가리지 않고)
People = Select[tuple[str]]  # 거를 사람들의 로그인 id
CountBetween = Callable[[date, date], int]  # 첫날과 끝날 사이(둘 다 넣어)의 수


@dataclass(frozen=True)
class Period:
    """오늘(KST)까지의 days일과, 견줄 바로 앞의 같은 길이."""

    days: int
    end: date

    @property
    def start(self) -> date:
        return self.end - timedelta(days=self.days - 1)

    @property
    def before_start(self) -> date:
        return self.start - timedelta(days=self.days)

    @property
    def before_end(self) -> date:
        return self.start - timedelta(days=1)


@dataclass(frozen=True)
class WeekUse:
    people: int
    change: int | None  # 앞 7일과의 차이 — 견줄 기록이 없으면 None
    daily: list[int]  # 최근 14일, 오래된 날부터


async def read_usage(session: AsyncSession, *, days: int, dept_code: str | None) -> UsageOut:
    """dept_code가 있으면 그 부서와 아래 부서 사람들이 한 것만 — 멈춘 문서는 한 사람이 없으니 문서의 부서로 거른다."""
    period = Period(days, clock.now().date())
    people = select_department_people(dept_code) if dept_code is not None else None
    since = await _read_since(session)
    person_days = await _load_person_days(session, period, people)
    series_days, series_step = SERIES[days]
    return UsageOut(
        days=days,
        dept_code=dept_code,
        start=period.start,
        end=period.end,
        since=since,
        series_days=series_days,
        series_step=series_step,
        tiles=await _build_tiles(session, period, people, person_days, since),
        daily=_list_daily(person_days, period.start, period.end),
        features=await _load_features(session, period, people),
        departments=await _load_departments(session, period, people),
        persons=await _load_persons(session, period, people, person_days),
        stuck=await find_stuck_documents(session, today=period.end, dept_code=dept_code),
    )


async def read_week(session: AsyncSession) -> WeekUse:
    """관리 첫 화면의 사용량 칸."""
    period = Period(7, clock.now().date())
    person_days = await _load_person_days(session, period, None)
    tile = _build_tile(partial(_count_people, person_days), period, await _read_since(session))
    return WeekUse(
        people=tile.count,
        change=None if tile.before is None else tile.count - tile.before,
        daily=[each.people for each in _list_daily(person_days, period.before_start, period.end)],
    )


def find_activity_step(uses: int) -> int:
    """하루에 쓴 수 → 0(없음) ~ 3(많음)."""
    return bisect_right(ACTIVITY_STEPS, uses)


# --- 읽기 ---


async def _read_since(session: AsyncSession) -> date | None:
    return await session.scalar(select(func.min(UsageDay.day)))


async def _load_person_days(session: AsyncSession, period: Period, people: People | None) -> PersonDays:
    """앞 기간까지 — 기간이 가장 짧아도(7일) 활동 14일을 덮는다."""
    query = select(UsageDay.login_id, UsageDay.day, func.sum(UsageDay.uses)).where(UsageDay.day >= period.before_start).group_by(UsageDay.login_id, UsageDay.day)
    found: dict[str, dict[date, int]] = defaultdict(dict)
    for login_id, day, uses in (await session.execute(_keep_people(query, UsageDay.login_id, people))).tuples():
        found[login_id][day] = uses
    return found


async def _load_pdf_days(session: AsyncSession, period: Period, people: People | None) -> Counter[date]:
    query = select(UsageDay.day, func.sum(UsageDay.uses)).where(UsageDay.feature == "pdf", UsageDay.day >= period.before_start).group_by(UsageDay.day)
    return Counter(dict((await session.execute(_keep_people(query, UsageDay.login_id, people))).tuples().all()))


async def _load_event_days(
    session: AsyncSession, at: InstrumentedAttribute[Any], by: InstrumentedAttribute[Any], period: Period, people: People | None
) -> Counter[date]:
    """문서 표에 남은 일(만든 때 · 확정한 때)을 KST 날마다 — 누가 했는지로 거르고 연습 문서는 뺀다."""
    query = select(at).where(IS_REAL, at >= _get_midnight(period.before_start))
    if at.class_ is Revision:
        query = query.join(Document, Document.id == Revision.document_id)
    return Counter(as_kst(moment).date() for moment in await session.scalars(_keep_people(query, by, people)))


async def _load_features(session: AsyncSession, period: Period, people: People | None) -> list[FeatureUseOut]:
    """많이 쓴 것부터 — 아무도 쓰지 않은 기능도 0으로 낸다(무엇을 안 쓰는지도 보려는 것이다)."""
    query = select(UsageDay.feature, func.sum(UsageDay.uses), func.count(UsageDay.login_id.distinct())).where(UsageDay.day >= period.start).group_by(UsageDay.feature)
    rows = (await session.execute(_keep_people(query, UsageDay.login_id, people))).tuples()
    found = {feature: FeatureUseOut(key=feature, uses=uses, people=count) for feature, uses, count in rows}
    outs = [found.get(key, FeatureUseOut(key=key, uses=0, people=0)) for key in SHOWN_FEATURES]
    return sorted(outs, key=lambda out: out.uses, reverse=True)


async def _load_departments(session: AsyncSession, period: Period, people: People | None) -> list[DepartmentUseOut]:
    query = (
        select(Employee.dept_code, func.coalesce(Department.name, ""), func.coalesce(Department.name_ko, ""), func.count(UsageDay.login_id.distinct()))
        .select_from(UsageDay)
        .outerjoin(Employee, Employee.login_id == UsageDay.login_id)
        .outerjoin(Department, Department.dept_code == Employee.dept_code)
        .where(UsageDay.day >= period.start)
        .group_by(Employee.dept_code, Department.name, Department.name_ko)
    )
    rows = (await session.execute(_keep_people(query, UsageDay.login_id, people))).tuples().all()
    outs = [DepartmentUseOut(dept_code=code, name=name, name_ko=name_ko, people=count) for code, name, name_ko, count in rows]
    return sorted(outs, key=lambda out: (-out.people, out.dept_code is None, out.dept_code or ""))


async def _load_persons(session: AsyncSession, period: Period, people: People | None, person_days: PersonDays) -> list[PersonUseOut]:
    """마지막에 쓴 사람부터."""
    last_at = func.max(UsageDay.last_at)
    query = (
        select(UsageDay.login_id, last_at, _sum_uses("write"), _sum_uses("comment"))
        .where(UsageDay.day >= period.start)
        .group_by(UsageDay.login_id)
        .order_by(last_at.desc(), UsageDay.login_id)
    )
    rows = (await session.execute(_keep_people(query, UsageDay.login_id, people))).tuples().all()
    names = await load_people(session, [login_id for login_id, *_ in rows])
    documents = await _count_written_documents(session, period)
    days = _list_days(period.end - timedelta(days=ACTIVITY_DAYS - 1), period.end)
    return [
        PersonUseOut(
            person=names[login_id],
            last_at=as_kst(at),
            documents=documents.get(login_id, 0),
            writes=writes,
            comments=comments,
            activity=[find_activity_step(person_days[login_id].get(day, 0)) for day in days],
        )
        for login_id, at, writes, comments in rows
    ]


async def _count_written_documents(session: AsyncSession, period: Period) -> dict[str, int]:
    """사람마다 글을 저장한 문서의 수 — 원문을 쓰는 길은 모두 그 사람의 autosave 기록을 남긴다(documents/service.py write_source). 만들기만 했거나 확정만 한 문서는 들지 않는다."""
    query = (
        select(SourceSnapshot.saved_by, func.count(Revision.document_id.distinct()))
        .join(RevisionSource, RevisionSource.id == SourceSnapshot.source_id)
        .join(Revision, Revision.id == RevisionSource.revision_id)
        .join(Document, Document.id == Revision.document_id)
        .where(IS_REAL, SourceSnapshot.reason == "autosave", SourceSnapshot.saved_at >= _get_midnight(period.start))
        .group_by(SourceSnapshot.saved_by)
    )
    return dict((await session.execute(query)).tuples().all())


def _sum_uses(feature: Feature) -> Any:
    return func.sum(case((UsageDay.feature == feature, UsageDay.uses), else_=0))


def _keep_people(query: Select[Any], login_id: InstrumentedAttribute[Any], people: People | None) -> Select[Any]:
    return query if people is None else query.where(login_id.in_(people))


def _get_midnight(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=KST)


# --- 세기 ---


async def _build_tiles(session: AsyncSession, period: Period, people: People | None, person_days: PersonDays, since: date | None) -> TilesOut:
    first_document = await session.scalar(select(func.min(Document.created_at)).where(IS_REAL))
    first_day = None if first_document is None else as_kst(first_document).date()  # 문서와 확정은 사용량을 세기 전부터 표에 남아 있다
    created = await _load_event_days(session, Document.created_at, Document.created_by, period, people)
    confirmed = await _load_event_days(session, Revision.frozen_at, Revision.frozen_by, period, people)
    pdfs = await _load_pdf_days(session, period, people)
    return TilesOut(
        people=_build_tile(partial(_count_people, person_days), period, since),
        documents=_build_tile(partial(_sum_days, created), period, first_day),
        confirmed=_build_tile(partial(_sum_days, confirmed), period, first_day),
        pdfs=_build_tile(partial(_sum_days, pdfs), period, since),
    )


def _build_tile(count_between: CountBetween, period: Period, recorded_from: date | None) -> TileOut:
    """앞 기간의 첫날부터 기록이 있어야 견준다 — 며칠만 센 앞 기간과 견주면 늘 늘어난 것으로 보인다."""
    has_before = recorded_from is not None and recorded_from <= period.before_start
    return TileOut(
        count=count_between(period.start, period.end),
        before=count_between(period.before_start, period.before_end) if has_before else None,
        series=[count_between(first, last) for first, last in _list_spans(period)],
    )


def _list_spans(period: Period) -> list[tuple[date, date]]:
    """추세선의 점마다의 첫날과 끝날 — 오늘부터 거꾸로 짚는다. 한 달의 첫 점은 기간 앞의 며칠까지 모은다(반쪽 창이면 낮게 그려져 오른 것처럼 읽힌다)."""
    length, step = SERIES[period.days]
    lasts = [period.end - timedelta(days=step * back) for back in reversed(range(period.days // step))]
    return [(last - timedelta(days=length - 1), last) for last in lasts]


def _count_people(person_days: PersonDays, first: date, last: date) -> int:
    return sum(any(first <= day <= last for day in days) for days in person_days.values())


def _sum_days(by_day: Counter[date], first: date, last: date) -> int:
    return sum(count for day, count in by_day.items() if first <= day <= last)


def _list_daily(person_days: PersonDays, first: date, last: date) -> list[DayOut]:
    """쓴 사람이 없는 날도 0으로."""
    counts = Counter(day for days in person_days.values() for day in days)
    return [DayOut(day=day, people=counts[day]) for day in _list_days(first, last)]


def _list_days(first: date, last: date) -> list[date]:
    return [first + timedelta(days=index) for index in range((last - first).days + 1)]
