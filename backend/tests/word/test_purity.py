"""app/word의 규칙을 소스로 막는다 — stdlib · 방언만 들이기 · XML 읽기는 parse_xml 하나 · zip 열기는 open_package 하나 · 피클 · 동적 import는 worker만 · 자료형은 frozen."""

import ast
import dataclasses
import pathlib
import sys

import pytest

from app.word import types

ROOT = pathlib.Path(__file__).resolve().parents[2] / "app" / "word"
# 방언 원문을 쓰고 되읽는 층(W2)과 도형 흐름도(W4 flow.py, app.dialect.flowchart)는 방언까지만 들인다 — 그것도 순수하다
ALLOWED_APP_PREFIXES = ("app.word", "app.dialect")
BANNED_MODULES = ("xml.dom", "xml.sax", "xml.etree.cElementTree", "lxml", "defusedxml", "xmlrpc", "marshal", "shelve")
# 이름을 바꿔 들이는 길(from … import parse as p, ZipFile as Z)까지 import 자리에서 막는다 — 호출 이름만 보면 별명에 속는다
WATCHED_MODULES = ("xml.etree.ElementTree", "xml.etree", "xml.parsers", "xml.parsers.expat", "zipfile")
PARSER_NAMES = {"fromstring", "XML", "XMLID", "iterparse", "XMLParser", "XMLPullParser", "parse", "parseString", "ParserCreate", "expat", "ZipFile", "ElementTree"}
TYPE_ONLY_NAMES = {"Element", "ParseError"}
# 표준 XML 파서 · zip · 피클 · 동적 import 호출 이름 — (파일, 함수)로만 허용
CALL_NAMES = {"fromstring", "XML", "XMLID", "iterparse", "XMLParser", "XMLPullParser", "parseString", "ParserCreate", "ZipFile", "__import__", "import_module", "eval", "exec"}
PARSER_MODULES = {"ET", "ElementTree", "etree", "minidom", "sax", "pulldom", "expat"}
ALLOWED_CALLS = {
    ("package.py", "parse_xml"): {"fromstring"},
    ("package.py", "_scan_xml"): {"ParserCreate"},
    ("package.py", "open_package"): {"ZipFile"},
    ("package.py", "write_package"): {"ZipFile"},  # 우리가 짠 보기용 사본을 묶는다 — 남의 zip을 여는 길이 아니다
    ("child.py", "_run"): {"import_module"},
}
ALLOWED_IMPORTS = {  # (파일, 모듈) — 동적 import는 자식이 부를 함수를 찾는 한 곳뿐이다. 피클은 어디서도 쓰지 않는다(경계는 JSON · 그림 덩이)
    ("child.py", "importlib"),
    ("worker.py", "app.child_process"),  # 부모 쪽 — 파이프를 기다리고 끝내는 법은 조판 자식과 나눠 쓴다(그 모듈도 표준 라이브러리만)
}
ONLY_IN_PACKAGE = ("xml.parsers", "xml.parsers.expat")


def find_violations(source: str, filename: str) -> list[str]:
    """소스 하나의 위반 — 표준 파서 · zip 호출이 허용된 함수 밖에 있거나, 막힌 모듈을 들이거나, stdlib 밖을 들인다."""
    found: list[str] = []
    tree = ast.parse(source)

    def check_import(node: ast.Import | ast.ImportFrom) -> None:
        modules = [alias.name for alias in node.names] if isinstance(node, ast.Import) else [node.module or ""]
        for name in modules:
            top = name.split(".")[0]
            if name.startswith(BANNED_MODULES) or top in ("lxml", "defusedxml"):
                found.append(f"{filename}: imports {name} — XML은 package.parse_xml 하나만 읽는다(DTD 거절 앞 훑기)")
            elif top in ("pickle", "importlib") and (filename, top) not in ALLOWED_IMPORTS:
                found.append(f"{filename}: imports {name} — 피클 · 동적 import는 worker.py의 허용 목록 풀기만")
            elif top not in sys.stdlib_module_names and not name.startswith(ALLOWED_APP_PREFIXES) and (filename, name) not in ALLOWED_IMPORTS:
                found.append(f"{filename}: imports {name} — app/word는 stdlib · app.word · app.dialect만 들인다")
            if filename != "package.py" and name in ONLY_IN_PACKAGE:
                found.append(f"{filename}: imports {name} — expat은 package.py의 훑기만")
        if isinstance(node, ast.ImportFrom) and (node.module or "") in WATCHED_MODULES and filename != "package.py":
            for alias in node.names:
                if alias.name in PARSER_NAMES or alias.name not in TYPE_ONLY_NAMES:
                    found.append(f"{filename}: from {node.module} import {alias.name} — 파서 · zip은 package.py 안에서만(타입은 Element · ParseError만)")

    def visit(node: ast.AST, function: str) -> None:
        for child in ast.iter_child_nodes(node):
            inner = child.name if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef) else function
            if isinstance(child, ast.Import | ast.ImportFrom):
                check_import(child)
            if isinstance(child, ast.Call):
                callee = child.func
                name = callee.attr if isinstance(callee, ast.Attribute) else callee.id if isinstance(callee, ast.Name) else ""
                owner = callee.value.id if isinstance(callee, ast.Attribute) and isinstance(callee.value, ast.Name) else ""
                is_banned = name in CALL_NAMES or (name == "parse" and owner in PARSER_MODULES)
                if is_banned and name not in ALLOWED_CALLS.get((filename, function), set()):
                    found.append(f"{filename}:{child.lineno} {name}() in {function or '<module>'} — XML은 package.parse_xml, zip은 package.open_package 안에서만")
            visit(child, inner)

    visit(tree, "")
    return found


def test_app_word_follows_its_source_rules() -> None:
    problems = [v for path in [*sorted(ROOT.glob("*.py")), ROOT.parent / "child_process.py"] for v in find_violations(path.read_text(encoding="utf-8"), path.name)]

    assert problems == []


@pytest.mark.parametrize(
    "bad",
    [
        "import xml.dom.minidom\n",
        "import requests\n",
        "from app.settings import settings\n",
        "from app.pdf.glyphs import load_font_coverage\n",
        "from xml.etree import ElementTree as ET\ndef read(x):\n    ET.fromstring(x)\n",
        "from xml.etree import ElementTree as ET\ndef read(x):\n    ET.parse(x)\n",
        "from xml.etree.ElementTree import parse\n",
        "from xml.etree.ElementTree import fromstring as T\n",
        "from xml.etree.ElementTree import XMLParser as P\n",
        "from xml.parsers import expat\n",
        "import xml.parsers.expat as e\n",
        "from zipfile import ZipFile as Z\n",
        "import zipfile as z\ndef read(x):\n    z.ZipFile(x)\n",
        "import pickle\n",
        "import importlib\n",
        "def read(x):\n    __import__('xml.dom.minidom')\n",
        "def read(x):\n    eval(x)\n",
    ],
)
def test_the_source_check_catches_each_kind_of_violation(bad: str) -> None:
    assert find_violations(bad, "reader.py") != []


def test_type_only_imports_and_the_allowed_places_pass() -> None:
    assert find_violations("from xml.etree.ElementTree import Element, ParseError\nimport zipfile\n", "numbering.py") == []
    assert find_violations("def parse_xml(c):\n    return fromstring(c)\n", "package.py") == []
    assert find_violations("import importlib\ndef _run(m):\n    importlib.import_module(m)\n", "child.py") == []
    assert find_violations("import pickle\n", "worker.py") != []  # 피클은 경계에서 없앴다(W1b) — 허용하는 파일이 없다
    assert find_violations("import importlib\n", "worker.py") != []
    assert len(find_violations("def other(c):\n    return fromstring(c)\n", "package.py")) == 1


def test_every_tree_type_is_a_frozen_dataclass() -> None:
    classes = [c for c in vars(types).values() if dataclasses.is_dataclass(c) and c.__module__ == types.__name__]

    assert len(classes) > 15
    assert [c.__name__ for c in classes if not c.__dataclass_params__.frozen] == []  # type: ignore[attr-defined]
