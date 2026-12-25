"""사람마다의 설정(설계 §15 S30) — 어떤 칸이 있고, 고르지 않으면 무엇이고, 무엇이 맞는 값인지가 여기 한 곳이다. GET /api/me가 싣고 PATCH /api/me/preferences가 바꾼다(docs/architecture/me-api.md).

표에는 고른 칸만 JSON 하나로 남는다 — 켬 · 끔이 하나 늘어도 리비전이 없고, 고르지 않은 사람은 늘 지금의 기본값을 쓴다. 메일을 언제 껐다 켰는지도 곁에 남기되,
그것으로 보낼지 말지를 정하는 것은 app/review/mail_jobs.py다.
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession

from app import clock
from app.documents.models import Lang
from app.errors import raise_rule
from app.ids import MAX_ROW_ID
from app.models import Department, UserPreference
from app.practice.content import PracticeRole
from app.templates.service import get_active_rule_set
from app.text_input import StoredText

Accent = Literal["indigo", "green", "amber", "rose", "slate", "mono"]  # 화면의 견본 여섯 — frontend/src/lib/accent.ts와 같다(tests/test_preferences.py가 대조)
TextSize = Literal["small", "normal", "large"]
MailField = Literal["is_comment_mail_on", "is_due_mail_on"]
_MAIL_FIELDS: tuple[MailField, ...] = ("is_comment_mail_on", "is_due_mail_on")
_MAIL_OFF = "mail_off"  # chosen 안의 안쪽 칸 — {메일 칸: [끈 때, 켠 때]}, 아직 꺼져 있으면 켠 때가 null. API에는 내지 않는다

ShortText = Annotated[StoredText, Field(min_length=1, max_length=100)]


class TutorialPlace(BaseModel):
    """하던 튜토리얼 — 어느 연습의 몇째 장면인지와 그 연습 문서. 장면이 무엇인지는 화면(frontend/src/lib/tutorial-scenes.ts)만 안다."""

    model_config = ConfigDict(extra="forbid", strict=True)

    role: PracticeRole
    lang: Lang  # 주로 쓰는 언어
    document_id: Annotated[int, Field(ge=1, le=MAX_ROW_ID)]
    revision_id: Annotated[int, Field(ge=1, le=MAX_ROW_ID)]
    scene: Annotated[int, Field(ge=1, le=99)]
    is_paused: bool  # 그만두었다 — 연습 문서를 열어도 카드가 서지 않는다


class Preferences(BaseModel):
    """설정 모두 — 응답이면 고르지 않은 칸까지, 바꾸는 요청이면 보낸 칸만(model_fields_set) 뜻이 있다."""

    model_config = ConfigDict(extra="forbid", strict=True)  # 모르는 칸을 말없이 버리면 화면은 저장된 줄 안다

    lang: Lang | None = None  # 화면 언어 — None이면 아직 고르지 않았다(화면은 그 브라우저에 있던 것을 쓴다)
    accent: Accent = "indigo"
    text_size: TextSize = "normal"  # 쓰는 칸과 미리보기
    has_line_numbers: bool = True
    is_cursor_followed: bool = True  # 미리보기가 커서를 따라온다
    new_doc_kind: ShortText | None = None  # 새 문서를 만들 때 먼저 골라 둘 것 셋 — None이면 화면의 기본(SOP · 화면 언어 · 내 부서)
    new_doc_lang: Lang | None = None
    new_doc_dept: ShortText | None = None
    is_comment_mail_on: bool = True  # 의견과 답글을 모은 메일
    is_due_mail_on: bool = True  # 검토 기한 메일. 검토 요청 메일은 끌 수 없어 칸이 없다
    is_tutorial_card_on: bool = True  # 첫 화면의 튜토리얼 카드 — 한 번 시작하거나 닫으면 꺼진다(설계 §15 S36)
    tutorial: TutorialPlace | None = None  # 하던 튜토리얼 — 없거나 끝냈으면 None


@dataclass(frozen=True)
class MailSwitch:
    """메일 한 갈래를 켰는지와 마지막으로 꺼 둔 동안 — 끈 적이 없으면 두 때가 모두 None, 아직 꺼져 있으면 off_until만 None."""

    is_on: bool
    off_from: datetime | None
    off_until: datetime | None


async def load_preferences(session: AsyncSession, login_id: str) -> Preferences:
    row = await session.get(UserPreference, login_id)
    return _read_chosen(row.chosen if row is not None else {})


async def load_mail_switches(session: AsyncSession, field: MailField, login_ids: Collection[str]) -> dict[str, MailSwitch]:
    """사람마다 그 메일을 켰는지 — 설정을 바꾼 적이 없는 사람도 든다."""
    if not login_ids:
        return {}
    rows = await session.scalars(select(UserPreference).where(UserPreference.login_id.in_(login_ids)))
    chosen = {row.login_id: row.chosen for row in rows}
    return {login_id: _read_switch(chosen.get(login_id, {}), field) for login_id in login_ids}


async def update_preferences(session: AsyncSession, login_id: str, changes: Mapping[str, Any]) -> Preferences:
    """보낸 칸만 바꾸고 모두를 돌려준다. 없는 문서 종류 · 부서는 거절한다. commit까지 한다."""
    if not changes:
        return await load_preferences(session, login_id)
    await _check_new_document(session, kind=changes.get("new_doc_kind"), dept_code=changes.get("new_doc_dept"))
    row = await _lock_row(session, login_id)
    moment = clock.now()
    row.chosen = {**row.chosen, **changes, **_note_switches(row.chosen, changes, moment)}
    row.updated_at = moment
    await session.commit()
    return _read_chosen(row.chosen)


def _read_chosen(chosen: Mapping[str, Any]) -> Preferences:
    """남긴 것 → 설정. 그사이 없앤 칸이나 값은 기본값으로 읽는다 — 한 사람의 옛 값이 그 사람의 /api/me를 막지 않게."""
    known = {name: value for name, value in chosen.items() if name in Preferences.model_fields}
    try:
        return Preferences.model_validate(known)
    except ValidationError as exc:
        gone = {error["loc"][0] for error in exc.errors()}
        return Preferences.model_validate({name: value for name, value in known.items() if name not in gone})


def _read_switch(chosen: Mapping[str, Any], field: MailField) -> MailSwitch:
    off_from, off_until = (datetime.fromisoformat(at) if at else None for at in chosen.get(_MAIL_OFF, {}).get(field, (None, None)))
    return MailSwitch(is_on=getattr(_read_chosen(chosen), field), off_from=off_from, off_until=off_until)


def _note_switches(chosen: Mapping[str, Any], changes: Mapping[str, Any], moment: datetime) -> dict[str, Any]:
    """메일을 끄거나 켜면 그때를 갈래마다 마지막 한 번만 적는다 — 이미 그 상태면 적힌 때를 옮기지 않는다."""
    noted: dict[str, list[str | None]] = dict(chosen.get(_MAIL_OFF, {}))
    for field in _MAIL_FIELDS:
        was_on = _read_switch(chosen, field).is_on
        if field not in changes or changes[field] == was_on:
            continue
        noted[field] = [moment.isoformat(), None] if was_on else [noted.get(field, [None])[0], moment.isoformat()]
    return {_MAIL_OFF: noted} if noted else {}


async def _check_new_document(session: AsyncSession, *, kind: str | None, dept_code: str | None) -> None:
    if kind is not None and await get_active_rule_set(session, kind) is None:
        raise_rule(422, "kind_unknown", kind=kind)
    if dept_code is not None and await session.get(Department, dept_code) is None:
        raise_rule(422, "unknown_department", dept_code=dept_code)


async def _lock_row(session: AsyncSession, login_id: str) -> UserPreference:
    """그 사람의 줄을 잠가 읽는다, 없으면 만들어서 — 두 탭이 함께 바꿔도 서로의 칸을 덮지 않게. 넣기가 먼저인 것은 sqlite에 FOR UPDATE가 없어 쓰기로 시작해야 잠기기 때문이다."""
    insert = postgresql.insert if session.get_bind().dialect.name == "postgresql" else sqlite.insert
    await session.execute(insert(UserPreference).values(login_id=login_id, chosen={}, updated_at=clock.now()).on_conflict_do_nothing())
    return await session.get_one(UserPreference, login_id, with_for_update=True, populate_existing=True)
