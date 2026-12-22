"""무작위 문서 — 섞인 꼴 · 표시 글자 · 병합에서도 글과 그림이 한 번씩 그대로 있고, 방언이 막지 않고, 다시 돌려도 같다."""

import re

import pytest

from app.dialect import build_doc_tree, parse_document
from app.dialect.positions import read_visible_text
from app.word.audit import count_shown_objects
from tests.word.converting import convert, list_codes, list_issues, list_shown
from tests.word.random_docs import build_random_doc

GROUPS, DOCS_PER_GROUP = 6, 50


def list_table_heads(source: str) -> str:
    """표 머리 행의 글 — 가로로 합친 머리 글은 여러 줄 머리를 접으며 열마다 되풀이된다."""
    out: list[str] = []

    def walk(blocks: list[dict]) -> None:  # type: ignore[type-arg]
        for block in blocks:
            if block["t"] == "table":
                out.extend(read_visible_text({"t": "para", "c": cell["c"]}) for cell in block["rows"][0]["cells"])
            walk(block.get("blocks", []))
            for item in block.get("items", []):
                walk(item["blocks"])

    walk(build_doc_tree(parse_document(source))["blocks"])
    return "\n".join(out)


def list_table_rows(source: str) -> list[list[str]]:
    """표마다의 줄 — 칸 글을 차례로."""
    out: list[list[str]] = []

    def walk(blocks: list[dict]) -> None:  # type: ignore[type-arg]
        for block in blocks:
            if block["t"] == "table":
                out.extend([read_visible_text({"t": "para", "c": cell["c"]}) for cell in line["cells"]] for line in block["rows"])
            walk(block.get("blocks", []))
            for item in block.get("items", []):
                walk(item["blocks"])

    walk(build_doc_tree(parse_document(source))["blocks"])
    return out


@pytest.mark.parametrize("group", range(GROUPS))
def test_every_text_is_there_exactly_once(group: int) -> None:
    for seed in range(group * DOCS_PER_GROUP, (group + 1) * DOCS_PER_GROUP):
        doc = build_random_doc(seed)

        draft = convert(doc.data)

        source = draft.sources[0].text
        shown, heads = "\n".join(list_shown(source)), list_table_heads(source)
        wrong = [token for token in doc.tokens if shown.count(token) != 1 and not 1 < shown.count(token) == heads.count(token)]
        assert wrong == [], seed
        assert list_issues(draft) == [], seed
        assert not {"text_lost", "image_lost"} & set(list_codes(draft)), seed
        assert sum(number for name, number in count_shown_objects(build_doc_tree(parse_document(source))).items() if name) == doc.objects, seed
        rows = "\n".join("\t".join(cells) for cells in list_table_rows(source))
        assert [line for line in doc.counted if not re.search(re.escape(line).replace(r"\#", r"\d+"), rows)] == [], seed
        assert convert(doc.data) == draft, seed
