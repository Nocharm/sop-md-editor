"""바꾸기 시험 도우미 — 표지를 차례로 뽑아 바꾸고, 원문을 되읽어 보이는 글 · 번호 차례를 꺼낸다."""

import itertools
import re
from collections.abc import Iterator, Sequence
from typing import Any

from app.dialect import build_doc_tree, check_dialect, parse_document
from app.dialect.positions import read_visible_text
from app.word.convert import convert_word
from app.word.draft import ImportDraft
from tests.word import docx_factory as f
from tests.word.shapes import MEDIA, STYLES, lists, order_nums


def convert(data: bytes, **options: Any) -> ImportDraft:
    """표지가 b-0001부터 차례로 나오는 변환 — 같은 입력이면 같은 원문이다."""
    numbers = itertools.count(1)
    return convert_word(data, make_id=lambda: f"b-{next(numbers):04d}", **options)


def convert_body(body: str, **options: Any) -> ImportDraft:
    """본문 XML만 주고 바꾼다 — 스타일 · 목록 · 그림은 꼴 일곱의 것."""
    names = ("file_name", "lang", "icons", "limits")
    picked = {name: options.pop(name) for name in names if name in options}
    return convert(f.build_docx(body, **{"styles": STYLES, "numbering": order_nums(lists()), "media": MEDIA, **options}), **picked)


def read_body(draft: ImportDraft) -> str:
    """문서 머리를 뺀 원문 — 블록 표지는 뗀다."""
    body = draft.sources[0].text.split("---\n", 2)[2]
    return re.sub(r"(?m)^ *\{#b-\w+\}\n| \{#b-\w+\}$", "", body).strip("\n")


def list_codes(draft: ImportDraft) -> list[str]:
    return [item.code for item in draft.report]


def list_issues(draft: ImportDraft) -> list[tuple[str, str]]:
    return [(issue.code, issue.severity) for source in draft.sources for issue in check_dialect(parse_document(source.text))]


def list_shown(source: str) -> list[str]:
    """화면에 보이는 글 — 문단 · 제목 · 캡션마다 하나, 표는 칸마다 하나."""
    return list(_iter_shown(build_doc_tree(parse_document(source))["blocks"]))


def _iter_shown(blocks: Sequence[dict[str, Any]]) -> Iterator[str]:
    for block in blocks:
        if block["t"] == "table":
            yield from (read_visible_text({"t": "para", "c": cell["c"]}) for row in block["rows"] for cell in row["cells"])
        elif block["t"] == "list":
            for item in block["items"]:
                yield from _iter_shown(item["blocks"])
        elif "blocks" in block:
            yield from _iter_shown(block["blocks"])
        else:
            yield read_visible_text(block)


def read_outline(source: str) -> list[str]:
    """제목 · 번호 목록 · 번호로 시작하는 문단의 차례 — 꼴은 number_cases.py 머리말."""
    out: list[str] = []

    def walk(blocks: Sequence[dict[str, Any]], depth: int, marker: str) -> None:
        for index, block in enumerate(blocks):
            text = read_visible_text(block) if block["t"] in ("heading", "para") else ""
            if block["t"] == "list":
                for number, item in enumerate(block["items"]):
                    walk(item["blocks"], depth + 1, f"{block['start'] + number}. " if block["ordered"] else "")
            elif block["t"] == "heading":
                out.append(text if re.match(r"\d", text) else f"# {text}")
            elif index == 0 and marker:
                out.append(f"{'  ' * depth}{marker}{text}")
            elif re.match(r"\d+\.\d", text):
                out.append(f"· {text}")

    walk(build_doc_tree(parse_document(source))["blocks"], 0, "")
    return out
