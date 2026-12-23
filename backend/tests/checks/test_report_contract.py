"""점검 보고서 · 한 문단 보기 계약 대조 — docs/architecture/report-api.md와 화면이 쓰는 타입(frontend/src/lib/api-report.ts)의 꼴 · 길 · 값 목록이 앱과 같은지. 화면은 이것만 보고 만든다."""

import re
from pathlib import Path
from typing import get_args

import pytest
from fastapi.routing import APIRoute
from pydantic import BaseModel

from app.ai.replies import PieceProblem
from app.ai.segments import SegmentKind
from app.checks import report_schemas
from app.main import app
from app.pairs.facts import FactKind
from app.pairs.schemas import PairDetailOut, PairFactOut, PairPieceOut, PiecesIn, PlaceOut
from tests.test_invariants import MESSAGE_TABLES, read_messages

ROOT = Path(__file__).resolve().parents[3]
CONTRACT = (ROOT / "docs" / "architecture" / "report-api.md").read_text(encoding="utf-8")
SCREEN = (ROOT / "frontend" / "src" / "lib" / "api-report.ts").read_text(encoding="utf-8")
SHAPES: dict[str, type[BaseModel]] = {
    "RevisionReport": report_schemas.RevisionReportOut,
    "RevisionReport.counts": report_schemas.ReportCountsOut,
    "RevisionReport.pairs": report_schemas.ReportPairsOut,
    "ReportChapter": report_schemas.ReportChapterOut,
    "ReportGroup": report_schemas.ReportGroupOut,
    "ReportItem": report_schemas.ReportItemOut,
    "ReportItem.place": PlaceOut,
    "ReportItem.suspect": report_schemas.ReportSuspectOut,
    "ReportText": report_schemas.ReportTextOut,
    "PairDetail": PairDetailOut,
    "PairPiece": PairPieceOut,
    "PairFact": PairFactOut,
    "PiecesInput": PiecesIn,
}


def read_shapes(code: str) -> dict[str, set[str]]:
    """interface마다 칸 이름 — 칸 안에 적은 꼴은 "이름.칸"으로."""
    shapes: dict[str, set[str]] = {}
    for name, body in re.findall(r"interface (\w+) \{(.*?)\n\}", re.sub(r"//[^\n]*", "", code), re.S):
        for field, inner in re.findall(r"(\w+)\??: \{([^{}]*)\}", body):
            shapes[f"{name}.{field}"] = set(re.findall(r"(\w+)\??:", inner))
        shapes[name] = set(re.findall(r"(\w+)\??:", re.sub(r"\{[^{}]*\}", "", body)))
    return shapes


def test_the_contract_and_the_types_of_the_screen_have_the_fields_of_the_answers() -> None:
    written = "\n".join(re.findall(r"```ts\n(.*?)```", CONTRACT, re.S))

    assert read_shapes(written) == read_shapes(SCREEN) == {name: set(shape.model_fields) for name, shape in SHAPES.items()}


def test_every_route_and_reason_of_the_contract_is_one_of_the_app() -> None:
    listed = {(method, re.sub(r"\{\w+\}", "{id}", path)) for method, path in re.findall(r"^\| `(GET|PUT|POST) ([^`]+)`", CONTRACT, re.M)}
    served = {(method, re.sub(r"\{\w+\}", "{id}", route.path)) for route in app.routes if isinstance(route, APIRoute) for method in route.methods}
    table = CONTRACT.split("## 조각을 쓰지 않는 까닭")[1]

    assert len(listed) == 3 and listed <= served
    assert set(re.findall(r"^\| `(\w+)` \|", table, re.M)) == set(get_args(PieceProblem))


def test_the_value_lists_are_those_of_the_app() -> None:
    [kinds] = re.findall(r"type SegmentKind = ([^;]+);", SCREEN)
    [facts] = re.findall(r'  kind: ("number"[^;]+);', SCREEN)

    assert set(re.findall(r'"(\w+)"', kinds)) == set(get_args(SegmentKind)) and set(re.findall(r'"(\w+)"', facts)) == set(get_args(FactKind))


@pytest.mark.parametrize("lang", MESSAGE_TABLES)
def test_every_reason_a_text_is_refused_for_has_a_message(lang: str) -> None:
    assert {f"rule.piece_text_invalid.{reason}" for reason in get_args(PieceProblem)} <= set(read_messages(MESSAGE_TABLES[lang]))


def test_the_screen_calls_routes_that_are_served() -> None:
    called = {(method or "GET", re.sub(r"\$\{\w+\}", "{id}", path)) for path, method in re.findall(r'apiFetch<\w+>\(`([^`]+)`(?:, \{ method: "(\w+)")?', SCREEN)}
    served = {(method, re.sub(r"\{\w+\}", "{id}", route.path)) for route in app.routes if isinstance(route, APIRoute) for method in route.methods}

    assert called and called <= served


@pytest.mark.parametrize("name", ["RevisionReport", "ReportItem"])
def test_the_shapes_are_read_from_the_file(name: str) -> None:
    assert len(read_shapes(SCREEN)[name]) > 5  # 읽는 식이 깨져 빈 것끼리 견주지 않게
