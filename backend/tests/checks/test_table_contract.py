"""표 API 계약 대조 — docs/architecture/table-api.md와 화면이 쓰는 타입(api-preview.ts · table-grid-model.ts)의 꼴 · 길이 앱과 같은지."""

import re
from pathlib import Path

from fastapi.routing import APIRoute
from pydantic import BaseModel

from app.checks.router import GridCellIn, GridCellOut, GridIn, GridOut, TableOut
from app.main import app
from tests.checks.test_report_contract import read_shapes

ROOT = Path(__file__).resolve().parents[3]
CONTRACT = (ROOT / "docs" / "architecture" / "table-api.md").read_text(encoding="utf-8")
SCREEN = "\n".join((ROOT / "frontend" / "src" / "lib" / name).read_text(encoding="utf-8") for name in ("api-preview.ts", "table-grid-model.ts"))
SHAPES: dict[str, type[BaseModel]] = {"TableWidths": TableOut, "TableGrid": GridOut, "GridCell": GridCellOut}


def test_the_contract_and_the_types_of_the_screen_have_the_fields_of_the_answers() -> None:
    written = "\n".join(re.findall(r"```ts\n(.*?)```", CONTRACT, re.S))
    fields = {name: set(shape.model_fields) for name, shape in SHAPES.items()}

    assert read_shapes(written) == fields and {name: shape for name, shape in read_shapes(SCREEN).items() if name in fields} == fields
    assert (set(GridIn.model_fields), set(GridCellIn.model_fields)) == (fields["TableGrid"], fields["GridCell"])  # what the window got is what it sends back


def test_every_route_of_the_contract_is_served_and_called_by_the_screen() -> None:
    listed = set(re.findall(r"^\| `POST ([^`]+)`", CONTRACT, re.M))
    served = {route.path for route in app.routes if isinstance(route, APIRoute) and "POST" in route.methods}

    assert len(listed) == 3 and listed <= served and listed == set(re.findall(r'"(/api/dialect/tables/\w+)"', SCREEN))
