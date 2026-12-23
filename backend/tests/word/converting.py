"""바꾸기 시험 도우미 — 표지를 차례로 뽑아 바꾸고, 원문을 되읽어 보이는 글 · 번호 차례 · 번역 짝을 꺼낸다."""

import itertools
import re
import unicodedata
from collections.abc import Iterator, Mapping, Sequence
from typing import Any
from unittest import mock

from app.dialect import build_doc_tree, check_dialect, parse_document
from app.dialect.positions import read_visible_text
from app.pairs import build_pair_side, check_pairs
from app.word import convert as convert_module
from app.word.convert import convert_word
from app.word.draft import ImportDraft
from app.word.markdown import Written
from tests.word import docx_factory as f
from tests.word.shapes import MEDIA, STYLES, lists, order_nums


def convert(data: bytes, **options: Any) -> ImportDraft:
    """표지가 b-0001부터 차례로 나오는 변환 — 같은 입력이면 같은 원문이다."""
    numbers = itertools.count(1)
    return convert_word(data, make_id=lambda: f"b-{next(numbers):04d}", **options)


def read_word_numbers(data: bytes, **options: Any) -> tuple[ImportDraft, dict[str, Mapping[str, str]]]:
    """convert와, 원문에 적지 않은 Word의 조항 번호(언어 → 표지 → "5.3.4") — 초안에는 앱이 센 번호와 다를 때의 보고만 남아, 번호를 맞게 읽었는지는 쓰는 자리에서 본다."""
    numbers: dict[str, Mapping[str, str]] = {}
    write_source = convert_module.write_source

    def write(meta: Any, items: Any, lang: str, **rest: Any) -> Written:
        written = write_source(meta, items, lang, **rest)
        numbers[lang] = written.numbers
        return written

    with mock.patch.object(convert_module, "write_source", write):
        return convert(data, **options), numbers


def convert_body(body: str, **options: Any) -> ImportDraft:
    """본문 XML만 주고 바꾼다 — 스타일 · 목록 · 그림은 꼴 일곱의 것."""
    names = ("file_name", "layout", "icons", "steps", "limits")
    picked = {name: options.pop(name) for name in names if name in options}
    return convert(f.build_docx(body, **{"styles": STYLES, "numbering": order_nums(lists()), "media": MEDIA, **options}), **picked)


def get_source(draft: ImportDraft, lang: str = "") -> str:
    """그 언어의 원문 — lang이 없으면 하나뿐인 원문이어야 한다."""
    [text] = [source.text for source in draft.sources if lang in ("", source.lang)]
    return text


def read_body(draft: ImportDraft, lang: str = "") -> str:
    """문서 머리를 뺀 원문 — 블록 표지는 떼고, 번호 없음 표시만 " {.no-number}"로 남긴다."""
    body = get_source(draft, lang).split("---\n", 2)[2]
    return re.sub(r"(?m)^ *\{#b-\w+\}\n| \{#b-\w+( \.no-number)?\}$", lambda found: " {.no-number}" if found[1] else "", body).strip("\n")


def read_pairs(draft: ImportDraft) -> list[tuple[str, str]]:
    """두 원문의 블록을 표지로 나란히 — (국문, 영문), 없는 쪽은 "". 제목은 앱이 센 번호까지. 표지는 convert가 b-0001부터 행 차례로 뽑은 것이라 표지 차례가 행 차례다."""
    ko, en = (_read_blocks(get_source(draft, lang)) for lang in ("ko", "en"))
    return [(ko.get(block_id, ""), en.get(block_id, "")) for block_id in sorted({**ko, **en})]


def _read_blocks(source: str) -> dict[str, str]:
    """표지 → 보이는 글(표는 빈 칸을 빼고 " | "로 잇는다)."""
    out: dict[str, str] = {}

    def walk(blocks: Sequence[dict[str, Any]]) -> None:
        for block in blocks:
            if block["t"] == "list":
                for item in block["items"]:
                    walk(item["blocks"])
            elif "blocks" in block:
                walk(block["blocks"])
            elif block["t"] == "table":
                texts = (read_visible_text({"t": "para", "c": cell["c"]}) for row in block["rows"] for cell in row["cells"])
                out[block["id"]] = " | ".join(filter(None, texts))
            else:
                out[block["id"]] = _read_numbered(block)

    walk(build_doc_tree(parse_document(source), steps="clause")["blocks"])
    return out


def iter_blocks(source: str) -> Iterator[tuple[str, str, list[str], str]]:
    """원문의 블록 — (표지, 종류, 보이는 글줄들, 그림 id)."""

    def walk(blocks: Sequence[dict[str, Any]]) -> Iterator[tuple[str, str, list[str], str]]:
        for block in blocks:
            if block["t"] == "list":
                for item in block["items"]:
                    yield from walk(item["blocks"])
            elif "blocks" in block:
                yield from walk(block["blocks"])
            elif block["t"] == "table":
                yield block["id"], "table", [read_visible_text({"t": "para", "c": found["c"]}) for line in block["rows"] for found in line["cells"]], ""
            else:
                yield block["id"], block["t"], read_visible_text(block).split("\n"), block.get("asset", "")

    yield from walk(build_doc_tree(parse_document(source), steps="clause")["blocks"])


def _read_numbered(block: dict[str, Any]) -> str:
    text = read_visible_text(block)
    return f"{block['number']} {text}" if "number" in block else text


def list_words(text: str) -> set[str]:
    """낱말들 — 옮기며 부호와 번호의 꼴이 바뀌므로("1." → "1") 글자와 수만 본다."""
    return {word for word in re.split(r"[\W_]+", unicodedata.normalize("NFKC", text)) if word}


def list_pair_issues(draft: ImportDraft) -> list[tuple[str, str]]:
    """앱의 짝 검사를 양쪽에서 — (코드, 무게)."""
    en, ko = (build_pair_side(lang, get_source(draft, lang), steps="clause") for lang in ("en", "ko"))
    return [(issue.code, issue.severity) for mine, other in ((en, ko), (ko, en)) for issue in check_pairs(mine, other)]


def list_codes(draft: ImportDraft) -> list[str]:
    return [item.code for item in draft.report]


def list_issues(draft: ImportDraft) -> list[tuple[str, str]]:
    return [(issue.code, issue.severity) for source in draft.sources for issue in check_dialect(parse_document(source.text))]


def list_shown(source: str) -> list[str]:
    """화면에 보이는 글 — 문단 · 제목(앱이 센 번호까지) · 캡션마다 하나, 표는 칸마다 하나."""
    return list(_iter_shown(build_doc_tree(parse_document(source), steps="clause")["blocks"]))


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
            yield _read_numbered(block)


def read_outline(source: str, numbers: Mapping[str, str]) -> list[str]:
    """제목 · 번호 목록 · 번호로 시작하는 문단의 차례 — 꼴은 number_cases.py 머리말. 제목의 번호는 원문에 없어 읽은 것(numbers, read_word_numbers)을 붙인다."""
    out: list[str] = []

    def walk(blocks: Sequence[dict[str, Any]], depth: int, marker: str) -> None:
        for index, block in enumerate(blocks):
            text = read_visible_text(block) if block["t"] in ("heading", "para") else ""
            if block["t"] == "list":
                for number, item in enumerate(block["items"]):
                    walk(item["blocks"], depth + 1, f"{block['start'] + number}. " if block["ordered"] else "")
            elif block["t"] == "heading":
                out.append(f"{numbers.get(block['id'], '#')} {text}")
            elif index == 0 and marker:
                out.append(f"{'  ' * depth}{marker}{text}")
            elif re.match(r"\d+\.\d", text):
                out.append(f"· {text}")

    walk(build_doc_tree(parse_document(source), steps="clause")["blocks"], 0, "")
    return out
