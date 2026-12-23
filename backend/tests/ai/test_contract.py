"""AI API 계약 대조 — docs/architecture/ai-api.md의 꼴(칸 이름 · 값 목록) · 길 · 까닭 코드가 앱과 같은지. 화면은 이 문서만 보고 만든다."""

import re
from pathlib import Path
from typing import get_args

import pytest
from fastapi.routing import APIRoute
from pydantic import BaseModel

from app.ai import replies, schemas
from app.main import app
from app.pairs.schemas import PairRowOut, PairSideOut, PairSuspectOut
from tests.test_invariants import MESSAGE_TABLES, iter_code_uses, read_messages

ROOT = Path(__file__).resolve().parents[3]
CONTRACT = (ROOT / "docs" / "architecture" / "ai-api.md").read_text(encoding="utf-8")
SCREEN = (ROOT / "frontend" / "src" / "lib" / "api-ai.ts").read_text(encoding="utf-8")
SHAPES: dict[str, type[BaseModel]] = {
    "AiState": schemas.AiStateOut,
    "AiState.drafts": schemas.DraftStateOut,
    "AiCheckState": schemas.CheckStateOut,
    "AiRunResult": schemas.AiRunOut,
    "AiRunResult.failed": schemas.DraftFailureOut,
    "PairSuspect": PairSuspectOut,
    "ReportHelp": schemas.ReportHelpOut,
    "ReportHelp.summary": schemas.BothLangsOut,
    "ReportFix": schemas.ReportFixOut,
    "ReportFix.note": schemas.BothLangsOut,
    "ReportTerm": schemas.ReportTermOut,
    "ReportTerm.places": schemas.TermPlaceOut,
}


def read_code() -> str:
    """```ts 토막의 글 — 주석을 뗀다."""
    return re.sub(r"//[^\n]*", "", "\n".join(re.findall(r"```ts\n(.*?)```", CONTRACT, re.S)))


def read_shapes(code: str | None = None) -> dict[str, set[str]]:
    """interface마다 칸 이름 — 칸 안에 적은 꼴은 "이름.칸"으로. code가 없으면 계약의 것."""
    shapes: dict[str, set[str]] = {}
    for name, body in re.findall(r"interface (\w+) \{(.*?)\n\}", read_code() if code is None else code, re.S):
        for field, inner in re.findall(r"(\w+)\??: \{([^{}]*)\}", body):
            shapes[f"{name}.{field}"] = set(re.findall(r"(\w+)\??:", inner))
        shapes[name] = set(re.findall(r"(\w+)\??:", re.sub(r"\{[^{}]*\}", "", body)))
    return shapes


@pytest.mark.parametrize("name", SHAPES)
def test_responses_have_the_fields_of_the_contract(name: str) -> None:
    assert set(SHAPES[name].model_fields) == read_shapes()[name]


def test_the_types_of_the_screen_for_the_report_help_are_those_of_the_contract() -> None:
    screen = read_shapes(re.sub(r"//[^\n]*", "", SCREEN))
    names = [name for name in SHAPES if name.startswith("Report")]

    assert {name: screen[name] for name in names} == {name: read_shapes()[name] for name in names}


def test_the_pair_row_has_the_added_fields() -> None:
    assert read_shapes()["PairRowAi"] <= set(PairRowOut.model_fields)
    [added] = re.findall(r"^// 행의 en · ko\(PairCell\)에 더하는 칸: (.*)$", CONTRACT, re.M)
    assert set(re.findall(r"(\w+): (?:string|boolean)", added)) == set(PairSideOut.model_fields) - {"line", "html"}


def test_a_draft_is_confirmed_by_the_fields_of_the_contract_and_all_of_them() -> None:
    [written] = re.findall(r"blocks: \{([^{}]*)\}\[\]", CONTRACT)

    assert set(re.findall(r"\w+", written)) == {name for name, field in schemas.SettledBlockIn.model_fields.items() if field.is_required()} == set(schemas.SettledBlockIn.model_fields)


def test_the_reason_codes_are_those_of_the_contract_with_a_text_in_both_languages() -> None:
    [listed] = re.findall(r"type DraftFailure = ([^;]+);", read_code())
    table = CONTRACT.split("## 까닭 코드")[1]

    codes = set(get_args(replies.DraftFailure))
    assert codes == set(re.findall(r'"(\w+)"', listed)) == {code for line in re.findall(r"^\| (`[^|]+) \|", table, re.M) for code in re.findall(r"`(\w+)`", line)}
    for lang, name in MESSAGE_TABLES.items():
        assert {f"ai.reason.{code}" for code in codes} <= set(read_messages(name)), lang


def test_every_route_of_the_contract_exists_and_no_other() -> None:
    written = {(method, re.sub(r"\{\w+\}", "{id}", path)) for method, path in re.findall(r"^\| `(GET|POST|PATCH) ([^`]+)`", CONTRACT, re.M)}
    served = {
        (method, re.sub(r"\{\w+\}", "{id}", route.path))
        for route in app.routes
        if isinstance(route, APIRoute) and ("/api/ai/" in route.path or route.path.startswith("/api/admin/ai") or route.path.endswith("/drafts"))
        for method in route.methods
    }

    assert served == written


def test_refusals_of_the_ai_routes_are_written_in_the_contract() -> None:
    raised = {use.code for use in iter_code_uses() if use.code is not None and use.where.startswith("backend/app/ai/")}

    assert raised <= set(re.findall(r"`(\w+)", CONTRACT)) | set(re.findall(r"`(\w+) \{", CONTRACT))
