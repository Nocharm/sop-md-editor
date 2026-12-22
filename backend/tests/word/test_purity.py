"""app/word의 규칙을 소스로 막는다 — stdlib만 들이기 · XML 읽기는 parse_xml 하나 · zip 열기는 open_package 하나 · 자료형은 frozen."""

import ast
import dataclasses
import pathlib
import sys

from app.word import types

ROOT = pathlib.Path(__file__).resolve().parents[2] / "app" / "word"
# W2가 app.dialect · 흐름도 모듈을 쓰게 되면 여기에 더한다(그때까지는 stdlib와 자기 자신뿐)
ALLOWED_APP_PREFIXES = ("app.word",)
BANNED_MODULES = ("xml.dom", "xml.sax", "xml.etree.cElementTree", "lxml", "defusedxml", "xmlrpc")
# 표준 XML 파서를 부르는 이름 — (파일, 함수)로만 허용
PARSER_CALLS = {"fromstring", "XML", "XMLID", "iterparse", "XMLParser", "XMLPullParser", "parseString", "ParserCreate"}
PARSER_MODULES = {"ET", "ElementTree", "etree", "minidom", "sax", "pulldom", "expat"}
ALLOWED_CALLS = {
    ("package.py", "parse_xml"): {"fromstring"},
    ("package.py", "_scan_xml"): {"ParserCreate"},
    ("package.py", "open_package"): {"ZipFile"},
}
ZIP_CALLS = {"ZipFile"}


def find_violations(source: str, filename: str) -> list[str]:
    """소스 하나의 위반 — 표준 파서 · zip 호출이 허용된 함수 밖에 있거나, 막힌 모듈을 들이거나, stdlib 밖을 들인다."""
    found: list[str] = []
    tree = ast.parse(source)

    def visit(node: ast.AST, function: str) -> None:
        for child in ast.iter_child_nodes(node):
            inner = child.name if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef) else function
            if isinstance(child, ast.Import | ast.ImportFrom):
                for name in [a.name for a in child.names] if isinstance(child, ast.Import) else [child.module or ""]:
                    top = name.split(".")[0]
                    if name.startswith(BANNED_MODULES) or top in ("lxml", "defusedxml"):
                        found.append(f"{filename}: imports {name} — XML은 package.parse_xml 하나만 읽는다(DTD 거절 앞 훑기)")
                    elif top not in sys.stdlib_module_names and not name.startswith(ALLOWED_APP_PREFIXES):
                        found.append(f"{filename}: imports {name} — app/word는 stdlib와 app.word만 들인다")
            if isinstance(child, ast.Call):
                callee = child.func
                name = callee.attr if isinstance(callee, ast.Attribute) else callee.id if isinstance(callee, ast.Name) else ""
                owner = callee.value.id if isinstance(callee, ast.Attribute) and isinstance(callee.value, ast.Name) else ""
                is_parse = name in PARSER_CALLS or (name == "parse" and owner in PARSER_MODULES)
                if (is_parse or name in ZIP_CALLS) and name not in ALLOWED_CALLS.get((filename, function), set()):
                    found.append(f"{filename}:{child.lineno} {name}() in {function or '<module>'} — XML은 package.parse_xml, zip은 package.open_package 안에서만")
            visit(child, inner)

    visit(tree, "")
    return found


def test_app_word_follows_its_source_rules() -> None:
    problems = [v for path in sorted(ROOT.glob("*.py")) for v in find_violations(path.read_text(encoding="utf-8"), path.name)]

    assert problems == []


def test_the_source_check_catches_each_kind_of_violation() -> None:
    bad = (
        "import xml.dom.minidom\nimport requests\nfrom app.settings import settings\nfrom xml.etree import ElementTree as ET\n"
        "def read(x):\n    ET.fromstring(x)\n    ET.parse(x)\n    zipfile.ZipFile(x)\n"
    )

    messages = find_violations(bad, "reader.py")

    assert len(messages) == 6
    assert any("xml.dom.minidom" in m for m in messages) and any("requests" in m for m in messages) and any("app.settings" in m for m in messages)
    assert sum("read" in m and "()" in m for m in messages) == 3


def test_the_allowed_places_pass_and_other_functions_in_the_same_file_do_not() -> None:
    assert find_violations("def parse_xml(c):\n    return fromstring(c)\n", "package.py") == []
    assert len(find_violations("def other(c):\n    return fromstring(c)\n", "package.py")) == 1


def test_every_tree_type_is_a_frozen_dataclass() -> None:
    classes = [c for c in vars(types).values() if dataclasses.is_dataclass(c) and c.__module__ == types.__name__]

    assert len(classes) > 15
    assert [c.__name__ for c in classes if not c.__dataclass_params__.frozen] == []  # type: ignore[attr-defined]
