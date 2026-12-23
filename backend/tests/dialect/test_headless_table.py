"""Headless table tests (D57) — a table whose header row is all empty is read and drawn without a head, and the empty row stays in the source."""

from typing import Any

from fastapi.testclient import TestClient

from app.dialect import build_doc_tree, parse_document, render_html
from app.dialect.positions import read_visible_text, trace_block
from app.dialect.tables import is_headless
from tests.checks import post_json
from tests.pairs import check_bodies

HEADLESS = "|     |     |\n| --- | --- |\n| 온도 | 25 |\n| 시간 | 30 |\n"
BODY_MERGE = "|     |     |     |\n| --- | --- | --- |\n| 구분 | 값 || \n| ^^ | 가 | 나 |\n| ^^ | x | y |\n"


def read_table(source: str) -> dict[str, Any]:
    return build_doc_tree(parse_document(source), steps="clause")["blocks"][0]


def test_an_empty_header_row_is_left_out_of_the_tree_and_the_preview() -> None:
    table = read_table(HEADLESS)

    assert table["header_rows"] == 0 and [row["line"] for row in table["rows"]] == [2, 3]
    html = render_html(build_doc_tree(parse_document(HEADLESS), steps="clause"), icons={})
    assert "<thead>" not in html and "<th" not in html and html.count("<tr ") == 2 and "<tbody>" in html


def test_a_table_with_a_head_or_only_a_head_keeps_it() -> None:
    headed = render_html(build_doc_tree(parse_document("| 가 | 나 |\n|---|---|\n| 1 | 2 |\n"), steps="clause"), icons={})
    only_head = read_table("|   |   |\n|---|---|\n")  # 몸이 없으면 머리 줄이 표의 전부다
    half_empty = read_table("| 가 |   |\n|---|---|\n| 1 | 2 |\n")

    assert "<thead>" in headed and "<th>" in headed
    assert only_head["header_rows"] == 1 and len(only_head["rows"]) == 1
    assert half_empty["header_rows"] == 1 and len(half_empty["rows"]) == 2
    assert not is_headless(parse_document("|   |\n|---|\n").tokens[0].meta["grid"])


def test_merges_that_start_at_the_first_body_row_hold() -> None:
    parsed = parse_document(BODY_MERGE)
    table = build_doc_tree(parsed, steps="clause")["blocks"][0]

    assert parsed.issues == () and table["header_rows"] == 0
    assert [[(cell["cs"], cell["rs"]) for cell in row["cells"]] for row in table["rows"]] == [[(1, 3), (2, 1)], [(1, 1), (1, 1)], [(1, 1), (1, 1)]]
    html = render_html(build_doc_tree(parsed, steps="clause"), icons={})
    assert 'rowspan="3"' in html and 'colspan="2"' in html and "<thead>" not in html


def test_a_merge_up_into_the_empty_head_is_still_refused() -> None:
    parsed = parse_document("|   |   |\n|---|---|\n| ^^ | a |\n| b | c |\n")

    assert [issue.code for issue in parsed.issues] == ["table_merge_no_above"]


def test_the_grid_dialog_keeps_the_empty_header_row_in_the_source(client: TestClient) -> None:
    parsed = post_json(client, "/api/dialect/tables/parse", {"markdown": BODY_MERGE}).json()

    assert parsed["grid"]["header_rows"] == 1 and all(cell["text"] == "" for cell in parsed["grid"]["rows"][0])
    written = post_json(client, "/api/dialect/tables/format", {"grids": [parsed["grid"]]}).json()["markdown"][0]
    assert read_table(written)["header_rows"] == 0 and read_table(written) == read_table(BODY_MERGE)
    assert post_json(client, "/api/dialect/tables/parse", {"markdown": written}).json()["grid"] == parsed["grid"]
    assert written.splitlines()[0].strip("| ") == ""  # 빈 머리 줄이 원문에 남는다


def test_the_block_text_has_no_row_for_the_empty_head() -> None:
    source = "{#b-t001}\n" + BODY_MERGE
    parsed = parse_document(source)
    node = build_doc_tree(parsed, steps="clause")["blocks"][0]

    traced = trace_block(parsed, next(i for i, t in enumerate(parsed.tokens) if t.type == "table_open"))

    assert traced is not None
    assert "".join(text.lead + "".join(span.text for span in text.spans) for text in traced) == read_visible_text(node)
    assert read_visible_text(node) == "구분\t값\n가\t나\nx\ty"


def test_the_pair_check_reads_the_table_size_and_merges_without_the_empty_head() -> None:
    same = "{#b-t001}\n" + HEADLESS
    other = "{#b-t001}\n|   |   |\n|---|---|\n| Temp | 25 |\n| Time | 30 |\n"
    headed = "{#b-t001}\n| a | b |\n|---|---|\n| Temp | 25 |\n| Time | 30 |\n"
    merged = "{#b-t001}\n|   |   |\n|---|---|\n| Temp | 25 |\n| ^^ | 30 |\n"

    assert [code for code, _, _ in check_bodies(same, other)] == []
    assert check_bodies(same, headed) == [("pair_table_size", "block", {"mine": "2×2 (0)", "other": "3×2 (1)"})]
    assert [code for code, _, _ in check_bodies(same, merged)] == ["pair_table_merge"]
