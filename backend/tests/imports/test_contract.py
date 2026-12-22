"""들여오기 API 계약 대조 — docs/architecture/word-import-api.md의 꼴 · 값 목록 · 길 · 거절 코드가 앱과 같은지. 화면(W6 · W7)은 이 문서만 보고 만든다."""

import re
from pathlib import Path
from typing import get_args

import pytest
from fastapi.routing import APIRoute
from pydantic import BaseModel

from app.documents.models import Lang
from app.documents.schemas import RevisionImportOut
from app.imports import schemas
from app.imports.access import ImportAction
from app.imports.compose import IconAction
from app.main import app
from app.word.languages import LAYOUTS
from tests.test_invariants import iter_code_uses

CONTRACT = (Path(__file__).resolve().parents[3] / "docs" / "architecture" / "word-import-api.md").read_text(encoding="utf-8")
SHAPES: dict[str, type[BaseModel]] = {
    "HeadValue": schemas.HeadValueOut,
    "ReportItem": schemas.ReportItemOut,
    "UnknownIcon": schemas.UnknownIconOut,
    "ImportImage": schemas.ImportImageOut,
    "SameFile": schemas.SameFileOut,
    "ImportView": schemas.ImportOut,
    "RevisionImport": RevisionImportOut,
}
LATER = {  # 뒤 스텝이 만드는 길 — 만들면 여기서 뺀다(W7 보기용 사본, W8 확정 · 다시 들여오기)
    ("GET", "/api/imports/{id}/view"), ("GET", "/api/imports/{id}/marks"), ("POST", "/api/imports/{id}/confirm"),
    ("POST", "/api/revisions/{id}/reimport"), ("POST", "/api/imports/{id}/apply"),
}  # fmt: skip
LATER_CODES = {"import_not_allowed_now", "import_not_confirmed"}  # 앞의 것은 거절, 뒤의 것은 얼림 검사(W8)


def read_shapes() -> dict[str, set[str]]:
    """interface마다 칸 이름 — 주석과 칸 안에 바로 적은 꼴은 뗀다."""
    code = re.sub(r"//[^\n]*", "", "\n".join(re.findall(r"```ts\n(.*?)```", CONTRACT, re.S)))
    bodies = re.findall(r"interface (\w+) \{(.*?)\n\}", code, re.S)
    return {name: set(re.findall(r"^\s*(\w+)\??:", re.sub(r"\{[^{}]*\}", "", body), re.M)) for name, body in bodies}


def read_values(name: str) -> set[str]:
    found = re.search(rf"type {name} =([^;]+);", CONTRACT)
    assert found is not None, name
    return set(re.findall(r'"(\w+)"', found[1]))


@pytest.mark.parametrize("name", SHAPES)
def test_answers_have_the_fields_of_the_contract(name: str) -> None:
    assert set(SHAPES[name].model_fields) == read_shapes()[name]


def test_value_lists_are_those_of_the_contract() -> None:
    assert set(get_args(schemas.ImportLayout)) == set(LAYOUTS) == read_values("ImportLayout")
    assert set(get_args(schemas.ImportState)) == read_values("ImportState")
    assert set(get_args(schemas.HeadName)) == read_values("HeadName")
    assert set(get_args(Lang)) == read_values("DocLang")
    assert set(re.findall(r'\{ action: "(\w+)"', CONTRACT)) == set(get_args(IconAction))
    listed = re.search(r"actions: \(([^)]*)\)\[\]", CONTRACT)
    assert listed is not None and set(re.findall(r'"(\w+)"', listed[1])) == set(get_args(ImportAction))


def test_every_route_of_the_contract_is_served_or_waits_for_a_later_step() -> None:
    listed = {
        (method, re.sub(r"\?.*", "", path)) for method, path in re.findall(r"^\| `(GET|POST|PUT|DELETE) ([^`]+)`", CONTRACT, re.M)
    }
    served = {
        (method, re.sub(r"\{import_id\}|\{revision_id\}", "{id}", route.path))
        for route in app.routes
        if isinstance(route, APIRoute) and (route.path.startswith("/api/imports") or route.path.endswith("/reimport"))
        for method in route.methods
    }

    assert served | LATER == listed and not served & LATER


def test_refusal_codes_are_those_of_the_contract() -> None:
    """앱이 내는 import_* 코드가 모두 문서에 있고, 문서의 코드는 앱이 내거나 뒤 스텝의 것이다."""
    raised = {use.code for use in iter_code_uses() if use.code is not None and use.code.startswith("import_")}
    listed = set(re.findall(r"`(import_[a-z_]+)[ `]", CONTRACT))

    assert raised | LATER_CODES == listed
