"""검토 API 계약 대조 — docs/architecture/review-api.md의 꼴(칸 이름 · 값 목록)이 응답 모델과 같은지. 화면은 이 문서만 보고 만든다."""

import re
from pathlib import Path
from typing import Any, get_args

import pytest
from pydantic import BaseModel

from app.documents.schemas import ActiveRoundOut, RevisionReviewOut
from app.review import access, models, schemas

CONTRACT = (Path(__file__).resolve().parents[3] / "docs" / "architecture" / "review-api.md").read_text(encoding="utf-8")
SHAPES: dict[str, type[BaseModel]] = {
    "ReviewPerson": schemas.PersonOut,
    "ReviewerView": schemas.ReviewerOut,
    "RoundView": schemas.RoundOut,
    "ReviewOverview": schemas.OverviewOut,
    "RevisionReviewSummary": RevisionReviewOut,
    "RevisionReviewSummary.round": ActiveRoundOut,
    "AssignedView": schemas.AssignedOut,
    "AssignedView.document": schemas.DocumentRefOut,
    "AssignedView.round": schemas.AssignedRoundOut,
}
VALUES: dict[str, Any] = {
    "RoundState": models.RoundState,
    "RoundAction": access.RoundAction,
    "ReviewAction": access.ReviewAction,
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
    return {name: set(re.findall(r'"(\w+)"', values)) for name, values in re.findall(r"type (\w+) = ([^;]+);", _read_code())}


@pytest.mark.parametrize("name", SHAPES)
def test_responses_have_the_fields_of_the_contract(name: str) -> None:
    assert set(SHAPES[name].model_fields) == read_shapes()[name]


@pytest.mark.parametrize("name", VALUES)
def test_value_lists_are_those_of_the_contract(name: str) -> None:
    assert set(get_args(VALUES[name])) == read_values()[name]
