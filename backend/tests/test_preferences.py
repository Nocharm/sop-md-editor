"""사람마다의 설정(설계 §15 S30) — 고르지 않은 사람은 기본값, 보낸 칸만 바뀜, 모르는 칸 · 값은 거절, 없앤 값은 기본값으로, 함께 바꿔도 서로 덮지 않음. 계약(docs/architecture/me-api.md)과 화면의 값 목록도 대조한다."""

import asyncio
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any, get_args

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import delete

from app.db import SessionLocal
from app.models import UserPreference
from app.preferences import Accent, Preferences, TextSize, TutorialPlace, update_preferences
from app.routers.me import MeOut
from app.settings import settings
from tests.documents import as_user, run_async

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = (ROOT / "docs" / "architecture" / "me-api.md").read_text(encoding="utf-8")
DEFAULTS = {
    "lang": None, "accent": "indigo", "text_size": "normal", "has_line_numbers": True, "is_cursor_followed": True,
    "new_doc_kind": None, "new_doc_lang": None, "new_doc_dept": None, "is_comment_mail_on": True, "is_due_mail_on": True,
    "is_tutorial_card_on": True, "tutorial": None,
}  # fmt: skip
PLACE = {"role": "author", "lang": "ko", "document_id": 3, "revision_id": 5, "scene": 4, "is_paused": False}


@pytest.fixture(autouse=True)
def clean_rows(client: TestClient) -> Iterator[None]:
    async def clear() -> None:
        async with SessionLocal() as session:
            await session.execute(delete(UserPreference))
            await session.commit()

    run_async(client, clear)
    yield
    run_async(client, clear)


def patch(client: TestClient, login_id: str = "qa.member", **changes: Any) -> dict[str, Any]:
    response = client.patch("/api/me/preferences", headers=as_user(login_id), json=changes)
    assert response.status_code == 200, response.text
    return response.json()


def read(client: TestClient, login_id: str = "qa.member") -> dict[str, Any]:
    return client.get("/api/me", headers=as_user(login_id)).json()["preferences"]


def store(client: TestClient, login_id: str, chosen: dict[str, Any]) -> None:
    async def work() -> None:
        async with SessionLocal() as session:
            session.add(UserPreference(login_id=login_id, chosen=chosen))
            await session.commit()

    run_async(client, work)


def test_someone_who_never_chose_has_the_defaults_and_no_row(client: TestClient) -> None:
    me = client.get("/api/me", headers=as_user("qa.member")).json()

    assert me["preferences"] == DEFAULTS
    assert (me["department"], me["korean_dept"]) == ("QA Team 1", "품질보증1팀")
    assert patch(client) == DEFAULTS  # 바꿀 것이 없는 요청

    async def count() -> object:
        async with SessionLocal() as session:
            return await session.get(UserPreference, "qa.member")

    assert run_async(client, count) is None


def test_a_change_touches_only_what_was_sent_and_only_that_person(client: TestClient) -> None:
    patch(client, lang="ko", accent="rose")

    answer = patch(client, text_size="large", new_doc_kind="WI", new_doc_dept="TEAM-QA1", is_due_mail_on=False)

    assert answer == {**DEFAULTS, "lang": "ko", "accent": "rose", "text_size": "large", "new_doc_kind": "WI", "new_doc_dept": "TEAM-QA1", "is_due_mail_on": False}
    assert read(client) == answer
    assert read(client, "qa.lead") == DEFAULTS
    assert patch(client, lang=None, new_doc_kind=None)["lang"] is None  # 고르지 않은 것으로


@pytest.mark.parametrize(
    "body",
    [
        {"theme": "dark"},
        {"mail_off": {}},  # 표의 안쪽 칸
        {"accent": "teal"},
        {"accent": None},
        {"text_size": "huge"},
        {"lang": "fr"},
        {"has_line_numbers": "yes"},
        {"is_due_mail_on": 0},
        {"new_doc_kind": ""},
        {"new_doc_dept": "X" * 101},
        {"new_doc_dept": "A\x00"},
        {"tutorial": {**PLACE, "scene": 0}},
        {"tutorial": {**PLACE, "role": "admin"}},
        {"tutorial": {**PLACE, "note": "x"}},
        {"tutorial": {"role": "author"}},
        ["accent"],
    ],
)
def test_an_unknown_field_or_a_wrong_value_is_refused(client: TestClient, body: Any) -> None:
    response = client.patch("/api/me/preferences", headers=as_user("qa.member"), json=body)

    assert response.status_code == 422, response.text
    assert read(client) == DEFAULTS


def test_the_place_in_the_tutorial_is_kept_whole_and_cleared(client: TestClient) -> None:
    assert patch(client, is_tutorial_card_on=False, tutorial=PLACE) == {**DEFAULTS, "is_tutorial_card_on": False, "tutorial": PLACE}
    assert patch(client, tutorial={**PLACE, "scene": 5})["tutorial"]["scene"] == 5
    assert patch(client, tutorial=None)["tutorial"] is None


def test_a_kind_or_a_department_that_does_not_exist_is_refused_and_nothing_is_kept(client: TestClient) -> None:
    for body, detail in (
        ({"accent": "green", "new_doc_kind": "NOPE"}, {"code": "kind_unknown", "kind": "NOPE"}),
        ({"accent": "green", "new_doc_dept": "NOPE"}, {"code": "unknown_department", "dept_code": "NOPE"}),
    ):
        response = client.patch("/api/me/preferences", headers=as_user("qa.member"), json=body)
        assert (response.status_code, response.json()["detail"]) == (422, detail)
    assert read(client) == DEFAULTS


def test_values_that_are_gone_since_read_as_the_default(client: TestClient) -> None:
    store(client, "qa.member", {"accent": "teal", "sidebar": "wide", "text_size": "large"})

    assert read(client) == {**DEFAULTS, "text_size": "large"}
    assert patch(client, lang="en") == {**DEFAULTS, "text_size": "large", "lang": "en"}


def test_two_changes_at_the_same_time_keep_both(client: TestClient) -> None:
    patch(client, new_doc_lang="en")  # 이미 있는 줄 — 읽고 나서 쓰면 서로를 덮는다

    async def change(login_id: str, **changes: Any) -> None:
        async with SessionLocal() as session:
            await update_preferences(session, login_id, changes)

    async def together() -> None:
        await asyncio.gather(change("qa.member", accent="slate"), change("qa.member", text_size="small"), change("qa.member", lang="ko"))

    run_async(client, together)

    assert read(client) == {**DEFAULTS, "accent": "slate", "text_size": "small", "lang": "ko", "new_doc_lang": "en"}


def test_it_takes_a_token_behind_keycloak(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "auth_mode", "keycloak")

    assert client.patch("/api/me/preferences", headers=as_user("qa.member"), json={"accent": "rose"}).status_code == 401


# ---- 계약


def read_contract() -> dict[str, dict[str, str]]:
    """interface마다 칸 이름 → 적힌 값."""
    code = re.sub(r"//[^\n]*", "", "\n".join(re.findall(r"```ts\n(.*?)```", CONTRACT, re.S)))
    return {name: dict(re.findall(r"(\w+): ([^;]+);", body)) for name, body in re.findall(r"interface (\w+) \{(.*?)\n\}", code, re.S)}


@pytest.mark.parametrize(("name", "shape"), [("Me", MeOut), ("Preferences", Preferences), ("TutorialPlace", TutorialPlace)])
def test_the_answers_have_the_fields_of_the_contract(name: str, shape: type[BaseModel]) -> None:
    assert set(read_contract()[name]) == set(shape.model_fields)


@pytest.mark.parametrize(("field", "values", "path", "name"), [("accent", Accent, "accent.ts", "ACCENT_IDS"), ("text_size", TextSize, "text-size.ts", "TEXT_SIZES")])
def test_the_value_lists_are_those_of_the_contract_and_of_the_screen(field: str, values: object, path: str, name: str) -> None:
    [listed] = re.findall(rf"export const {name} = \[([^\]]+)\]", (ROOT / "frontend" / "src" / "lib" / path).read_text(encoding="utf-8"))

    assert set(get_args(values)) == set(re.findall(r'"(\w+)"', read_contract()["Preferences"][field])) == set(re.findall(r'"(\w+)"', listed))
