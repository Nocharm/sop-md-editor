"""검토 API 계약 대조 — docs/architecture/review-api.md의 꼴(칸 이름 · 값 목록) · 길 · 거절 코드가 앱과 같은지. 화면은 이 문서만 보고 만든다."""

import re
from pathlib import Path
from typing import Any, get_args

import pytest
from fastapi.routing import APIRoute
from pydantic import BaseModel

from app.documents.schemas import ActiveRoundOut, RevisionReviewOut, TextEditOut
from app.main import app
from app.review import access, anchors, models, schemas
from tests.test_invariants import iter_code_uses

CONTRACT = (Path(__file__).resolve().parents[3] / "docs" / "architecture" / "review-api.md").read_text(encoding="utf-8")
SHAPES: dict[str, type[BaseModel]] = {
    "ReviewPerson": schemas.PersonOut,
    "ReviewerView": schemas.ReviewerOut,
    "RoundView": schemas.RoundOut,
    "ReviewOverview": schemas.OverviewOut,
    "RevisionReviewSummary": RevisionReviewOut,
    "RevisionReviewSummary.round": ActiveRoundOut,
    "ThreadAnchor": schemas.ThreadAnchorOut,
    "ThreadMessage": schemas.MessageOut,
    "ThreadOrigin": schemas.ThreadOriginOut,
    "ThreadView": schemas.ThreadOut,
    "ThreadsView": schemas.ThreadsOut,
    "AppliedView": schemas.AppliedOut,
    "AppliedView.edits": TextEditOut,
    "AssignedView": schemas.AssignedOut,
    "AssignedView.document": schemas.DocumentRefOut,
    "AssignedView.round": schemas.AssignedRoundOut,
}
VALUES: dict[str, Any] = {
    "RoundState": models.RoundState,
    "RoundAction": access.RoundAction,
    "ReviewAction": access.ReviewAction,
    "ThreadKind": models.ThreadKind,
    "ThreadState": models.ThreadState,
    "ThreadAction": access.ThreadAction,
}
INLINE_VALUES: dict[str, Any] = {  # 꼴 안에 바로 적은 값 목록 — "이름.칸"
    "RoundView.closed_reason": models.RoundCloseReason,
    "ThreadAnchor.state": anchors.AnchorState,
    "ThreadAnchor.reason": anchors.StaleReason,
    "ThreadMessage.actions": access.MessageAction,
    "ThreadView.apply_blocked": anchors.ApplyFailure,
}


def _read_code() -> str:
    """```ts 토막의 글 — 주석을 뗀다."""
    blocks = re.findall(r"```ts\n(.*?)```", CONTRACT, re.S)
    return re.sub(r"//[^\n]*", "", "\n".join(blocks))


def read_shapes() -> dict[str, set[str]]:
    """interface마다 칸 이름 — 칸 안에 적은 꼴은 "이름.칸"으로."""
    shapes: dict[str, set[str]] = {}
    for name, body in re.findall(r"interface (\w+) \{(.*?)\n\}", _read_code(), re.S):
        for field, inner in re.findall(r"(\w+)\??: \{([^{}]*)\}", body):
            shapes[f"{name}.{field}"] = set(re.findall(r"(\w+)\??:", inner))
        shapes[name] = set(re.findall(r"(\w+)\??:", re.sub(r"\{[^{}]*\}", "", body)))
    return shapes


def read_values() -> dict[str, set[str]]:
    code = _read_code()
    values = {name: set(re.findall(r'"(\w+)"', listed)) for name, listed in re.findall(r"type (\w+) = ([^;]+);", code)}
    for name, body in re.findall(r"interface (\w+) \{(.*?)\n\}", code, re.S):
        values |= {f"{name}.{field}": set(re.findall(r'"(\w+)"', listed)) for field, listed in re.findall(r"(\w+)\??: ([^;{]+);", body)}
    return values


def read_routes() -> set[tuple[str, str]]:
    """길 표의 (방법, 길) — 질의 글은 떼고 경로의 id 이름은 모두 {id}로."""
    return {(method, re.sub(r"\?.*", "", path)) for method, path in re.findall(r"^\| `(GET|POST|PATCH|DELETE) ([^`]+)`", CONTRACT, re.M)}


@pytest.mark.parametrize("name", SHAPES)
def test_responses_have_the_fields_of_the_contract(name: str) -> None:
    assert set(SHAPES[name].model_fields) == read_shapes()[name]


@pytest.mark.parametrize("name", [*VALUES, *INLINE_VALUES])
def test_value_lists_are_those_of_the_contract(name: str) -> None:
    assert set(get_args({**VALUES, **INLINE_VALUES}[name])) == read_values()[name]


def test_every_route_of_the_contract_exists_and_no_other() -> None:
    served = {
        (method, re.sub(r"\{\w+\}", "{id}", route.path))
        for route in app.routes
        if isinstance(route, APIRoute) and "/review" in route.path
        for method in route.methods
    }

    assert served == {route for route in read_routes() if "/review" in route[1]}


def test_refusal_codes_are_those_of_the_contract() -> None:
    """문서에 적은 review_* 코드와 앱이 내는 코드가 같다 — 하나라도 빠지면 화면이 그 까닭을 모른다."""
    raised = {use.code for use in iter_code_uses() if use.code is not None and use.code.startswith("review_")}

    assert raised == set(re.findall(r"`(review_\w+)", CONTRACT)) - {"review_url"}
