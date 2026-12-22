"""순수 검사 — app/dialect/flowchart/는 표준 라이브러리와 app.dialect.types · 이 폴더 밖을 들이지 않는다(DB · 네트워크 · 시각 없음)."""

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "app" / "dialect" / "flowchart"
ALLOWED_APP = ("app.dialect.types", "app.dialect.flowchart")


def collect_imports(path: Path) -> list[str]:
    names: list[str] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path.name}: use absolute imports (app.dialect.flowchart.<module>)"
            names.append(node.module or "")
    return names


def test_flowchart_package_is_pure() -> None:
    files = sorted(ROOT.rglob("*.py"))
    assert files, "no flowchart modules found"
    for path in files:
        for name in collect_imports(path):
            top = name.split(".")[0]
            if top == "app":
                assert name == "app.dialect.types" or name.startswith(ALLOWED_APP), f"{path.name} imports {name} — flowchart stays pure (stdlib · app.dialect.types only)"
            else:
                assert top in sys.stdlib_module_names, f"{path.name} imports {name} — flowchart stays pure (stdlib · app.dialect.types only)"


def test_no_log_or_clock_in_flowchart_package() -> None:
    for path in ROOT.rglob("*.py"):
        assert not {"logging", "datetime", "time"} & {name.split(".")[0] for name in collect_imports(path)}, f"{path.name}: pure modules neither log nor read the clock"
