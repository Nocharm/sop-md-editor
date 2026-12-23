"""무작위 문서 — 섞인 꼴 · 표시 글자 · 병합 · 두 열 표에서도 글과 그림이 한 번씩 그대로 있고, 방언이 막지 않고, 다시 돌려도 같다."""

import re

import pytest

from app.dialect import build_doc_tree, parse_document
from app.dialect.positions import read_visible_text
from app.word.audit import count_shown_objects, list_units
from app.word.draft import ImportDraft
from app.word.languages import LAYOUTS
from tests.word.converting import convert, list_codes, list_issues, list_shown
from tests.word.random_docs import RandomDoc, build_random_doc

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

    walk(build_doc_tree(parse_document(source), steps="clause")["blocks"])
    return "\n".join(out)


def find_wrong_tokens(doc: RandomDoc, draft: ImportDraft) -> list[str]:
    """한 번씩 있지 않은 글 — 두 언어로 갈렸으면 한 원문에만 있거나, 두 원문의 같은 블록(함께 쓰는 표 · 그림)에 있어야 한다. 어느 세트의 것인지 몰라 두 세트에 둔
    블록(pair.both_sets)의 글만 두 블록에 있다."""
    wrong: list[str] = []
    places: dict[str, set[str]] = {token: set() for token in doc.tokens}
    for source in draft.sources:
        shown, heads = "\n".join(list_shown(source.text)), list_table_heads(source.text)
        units = list_units(build_doc_tree(parse_document(source.text), steps="clause"), {})
        for token, blocks in places.items():
            count = shown.count(token)
            blocks.update(unit.block_id for unit in units if token in unit.text)
            if count > 1 and count != heads.count(token):
                wrong.append(token)
    twins = {tuple(sorted(blocks)) for blocks in places.values() if len(blocks) == 2}
    allowed = twins if len(twins) <= dict(draft.counts).get("pair.both_sets", 0) else set()
    return [*wrong, *(token for token, blocks in places.items() if len(blocks) != 1 and tuple(sorted(blocks)) not in allowed)]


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

    walk(build_doc_tree(parse_document(source), steps="clause")["blocks"])
    return out


@pytest.mark.parametrize("group", range(GROUPS))
def test_every_text_is_there_exactly_once(group: int) -> None:
    for seed in range(group * DOCS_PER_GROUP, (group + 1) * DOCS_PER_GROUP):
        doc = build_random_doc(seed)

        draft = convert(doc.data)

        assert find_wrong_tokens(doc, draft) == [], seed
        assert list_issues(draft) == [], seed
        assert not {"text_lost", "image_lost"} & set(list_codes(draft)), seed
        shown = sum(number for source in draft.sources for name, number in count_shown_objects(build_doc_tree(parse_document(source.text), steps="clause")).items() if name)
        assert shown == doc.objects if len(draft.sources) == 1 else shown >= doc.objects, seed  # 두 언어면 함께 쓰는 그림과 물려받은 아이콘이 한 번 더 있다
        rows = "\n".join("\t".join(cells) for source in draft.sources for cells in list_table_rows(source.text))
        assert [line for line in doc.counted if not re.search(re.escape(line).replace(r"\#", r"\d+"), rows)] == [], seed
        assert convert(doc.data) == draft, seed


@pytest.mark.parametrize("layout", LAYOUTS)
def test_no_layout_a_person_picks_can_lose_a_text(layout: str) -> None:
    """사람이 틀린 배치를 골라도 글은 어느 원문엔가 그대로 있다 — 짝이 어긋날 뿐이다."""
    for seed in range(40):
        doc = build_random_doc(seed)

        draft = convert(doc.data, layout=layout)

        assert (draft.layout, draft.layout_origin) == (layout, "pinned")
        assert find_wrong_tokens(doc, draft) == [], seed
        assert list_issues(draft) == [], seed
        assert not {"text_lost", "image_lost"} & set(list_codes(draft)), seed
