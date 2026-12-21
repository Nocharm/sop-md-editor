"""Preview, renumber and table grid API tests — nothing is saved, every position is UTF-16."""

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.checks import post_json, post_preview
from tests.documents import SRC, DocIds, apply_utf16_edits, as_user, post_doc
from tests.media import post_icon
from tests.synthetic import build_long_source

MERGED_TABLE = "| 구분 | 값 || 비고 |\n|:---|---|---|---:|\n| a | x || c |\n| ^^ | y | z | d |\n"


def new_revision(client: TestClient) -> DocIds:
    return post_doc(client, "qa.member")


def parse_table(client: TestClient, markdown: str) -> Any:  # noqa: ANN401
    return post_json(client, "/api/dialect/tables/parse", {"markdown": markdown})


def format_tables(client: TestClient, grids: list[dict[str, Any]]) -> Any:  # noqa: ANN401
    return post_json(client, "/api/dialect/tables/format", {"grids": grids})


def test_preview_api(client: TestClient) -> None:
    ids = new_revision(client)

    response = post_preview(client, ids, "# 1 목적 {#b-aaaa}\n\n본문 <b>x</b> {#b-bbbb}\n")

    assert response.status_code == 200, response.text
    body = response.json()
    assert 'data-block-id="b-aaaa"' in body["html"] and 'data-block-id="b-bbbb"' in body["html"]
    assert [(b["id"], b["kind"], b["line_start"], b["line_end"]) for b in body["blocks"]] == [
        ("b-aaaa", "heading", 0, 1),
        ("b-bbbb", "paragraph", 2, 3),
    ]
    codes = {check["code"] for check in body["checks"]}
    assert {"section_missing", "raw_html"} <= codes
    missing = next(check for check in body["checks"] if check["code"] == "section_missing")
    assert (missing["severity"], missing["line"], missing["fix"]) == ("block", 0, [])
    assert set(missing) == {"code", "severity", "line", "args", "block_id", "fix"}


def test_preview_does_not_save(client: TestClient) -> None:
    ids = new_revision(client)
    before = client.get(f"/api/revisions/{ids.revision_id}/sources/ko", headers=as_user("qa.member")).json()

    post_preview(client, ids, "# 바뀐 글 {#b-zzzz}\n")

    after = client.get(f"/api/revisions/{ids.revision_id}/sources/ko", headers=as_user("qa.member")).json()
    assert (after["source"], after["version"]) == (before["source"], before["version"])


def test_preview_reads_the_icon_dictionary_and_gives_utf16_fixes(client: TestClient, sysadmin: None) -> None:
    ids = new_revision(client)
    assert post_icon(client, "pv-old").status_code == 201
    assert post_icon(client, "pv-new").status_code == 201
    assert client.post("/api/admin/icons/pv-new/promote", headers=as_user("dev.admin")).status_code == 200
    assert client.post("/api/admin/icons/pv-old/merge", headers=as_user("dev.admin"), json={"into": "pv-new"}).status_code == 200
    source = "😀 :icon[pv-old] :icon[pv-old]\n"

    response = post_preview(client, ids, source)

    merged = next(check for check in response.json()["checks"] if check["code"] == "icon_merged")
    assert merged["args"] == {"key": "pv-old", "into": "pv-new"}
    assert apply_utf16_edits(source, merged["fix"]) == "😀 :icon[pv-new] :icon[pv-new]\n"


def test_preview_unknown_revision_and_bad_input(client: TestClient) -> None:
    ids = new_revision(client)

    missing = client.post("/api/revisions/999999/preview", headers=as_user("qa.member"), json={"lang": "ko", "source": "x"})
    bad_lang = client.post(f"/api/revisions/{ids.revision_id}/preview", headers=as_user("qa.member"), json={"lang": "fr", "source": "x"})
    nul = post_preview(client, ids, "a\x00b")

    assert (missing.status_code, missing.json()["detail"]["code"]) == (404, "revision_not_found")
    assert bad_lang.status_code == 422 and nul.status_code == 422


def test_preview_rejects_oversize(client: TestClient) -> None:
    ids = new_revision(client)

    assert post_preview(client, ids, "가" * 500_001).status_code == 422
    assert post_preview(client, ids, "가" * 500_000).status_code == 200


@pytest.mark.slow
def test_preview_long_document_fast(client: TestClient) -> None:
    ids = new_revision(client)
    source = build_long_source(200_000)
    started = time.perf_counter()

    response = post_preview(client, ids, source)

    assert response.status_code == 200 and time.perf_counter() - started < 2.0
    assert len(response.json()["blocks"]) > 100


def test_renumber_api_utf16(client: TestClient) -> None:
    ids = new_revision(client)
    source = "😀 앞 문단\n\n# 3 목적\n\n## 3.5 범위\n"

    response = post_json(client, f"/api/revisions/{ids.revision_id}/renumber", {"lang": "ko", "source": source})

    assert response.status_code == 200, response.text
    edits = response.json()["edits"]
    assert edits and all(set(edit) == {"start", "end", "text"} for edit in edits)
    assert edits[0]["start"] == len("😀 앞 문단\n\n# ".encode("utf-16-le")) // 2  # 이모지는 UTF-16으로 둘
    assert apply_utf16_edits(source, edits) == "😀 앞 문단\n\n# 1 목적\n\n## 1.1 범위\n"


def test_renumber_api_nothing_to_do(client: TestClient) -> None:
    ids = new_revision(client)

    response = post_json(client, f"/api/revisions/{ids.revision_id}/renumber", {"lang": "ko", "source": SRC})

    assert (response.status_code, response.json()) == (200, {"edits": []})


def test_tables_api_round_trip(client: TestClient) -> None:
    parsed = parse_table(client, "{#b-tab1}\n" + MERGED_TABLE)

    assert parsed.status_code == 200, parsed.text
    grid = parsed.json()["grid"]
    assert parsed.json()["issues"] == []
    assert grid["aligns"] == ["left", "", "", "right"] and grid["header_rows"] == 1
    assert grid["rows"][0][1] == {"text": "값", "colspan": 2, "rowspan": 1, "covered": False}
    formatted = format_tables(client, [grid])
    assert formatted.status_code == 200, formatted.text
    [markdown] = formatted.json()["markdown"]

    assert parse_table(client, markdown).json()["grid"] == grid


def test_tables_parse_reports_merge_issues_and_rejects_non_tables(client: TestClient) -> None:
    broken = parse_table(client, "| a | b |\n|---|---|\n| ^^ | x |\n")
    text = parse_table(client, "그냥 문단\n")
    two = parse_table(client, MERGED_TABLE + "\n문단도 있다\n")
    big = parse_table(client, "가" * 100_001)

    assert [issue["code"] for issue in broken.json()["issues"]] == ["table_merge_no_above"]
    assert (text.status_code, text.json()["detail"]["code"]) == (422, "not_a_table")
    assert (two.status_code, two.json()["detail"]["code"]) == (422, "not_a_table")
    assert big.status_code == 422


def test_tables_cells_keep_pipes_and_line_breaks(client: TestClient) -> None:
    grid = parse_table(client, "| a |\n|---|\n| x \\| y<br>z |\n").json()["grid"]

    assert grid["rows"][1][0]["text"] == "x | y\nz"
    [markdown] = format_tables(client, [grid]).json()["markdown"]
    assert "x \\| y<br>z" in markdown


def test_tables_format_strips_cell_text_so_it_reads_back_the_same(client: TestClient) -> None:
    grid = {"aligns": ["", "left"], "header_rows": 1, "rows": [
        [{"text": "  머리  "}, {"text": "\n둘째\n"}], [{"text": " 값 "}, {"text": ""}]]}

    [markdown] = format_tables(client, [grid]).json()["markdown"]

    read = parse_table(client, markdown).json()["grid"]
    assert [[cell["text"] for cell in row] for row in read["rows"]] == [["머리", "둘째"], ["값", ""]]


def test_tables_format_rejects_invalid_grid(client: TestClient) -> None:
    uneven = {"aligns": ["", ""], "rows": [[{"text": "a"}, {"text": "b"}], [{"text": "c"}]]}
    merge_text = {"aligns": [""], "rows": [[{"text": "h"}], [{"text": " ^^ "}]]}

    for grid in (uneven, merge_text):
        response = format_tables(client, [grid])
        assert (response.status_code, response.json()["detail"]["code"]) == (422, "grid_invalid")
    assert "row 1 has 1 cells" in format_tables(client, [uneven]).json()["detail"]["reason"]


def test_tables_format_limits(client: TestClient) -> None:
    one = {"aligns": [""], "rows": [[{"text": "h"}], [{"text": "v"}]]}

    assert format_tables(client, [one] * 50).status_code == 200
    assert format_tables(client, [one] * 51).status_code == 422
    assert format_tables(client, []).json() == {"markdown": []}


@pytest.mark.parametrize(
    "markdown",
    [
        "> | a |\n> |---|\n> | b |\n",
        "- | a |\n  |---|\n  | b |\n",
        "---\ntitle: x\n---\n| a |\n|---|\n| b |\n",
        "  | a |\n  |---|\n  | b |\n",
        "::: note\n| a |\n|---|\n| b |\n:::\n",
    ],
)
def test_tables_parse_only_takes_a_top_level_table(client: TestClient, markdown: str) -> None:
    response = parse_table(client, markdown)

    assert (response.status_code, response.json()["detail"]["code"]) == (422, "not_a_table")


def test_tables_parse_takes_a_marked_table(client: TestClient) -> None:
    assert parse_table(client, "{#b-tab1}\n| a |\n|---|\n| b |\n").status_code == 200


def test_tables_format_bounds_the_size(client: TestClient) -> None:
    cell = {"text": "x"}
    too_many_rows = {"aligns": [""], "rows": [[cell]] * 1_001}
    too_many_columns = {"aligns": [""] * 101, "rows": [[cell] * 101, [cell] * 101]}
    ok = {"aligns": [""], "rows": [[cell]] * 1_000}
    big_cell = {"aligns": [""], "rows": [[{"text": "가" * 100_000}], [cell]]}

    assert format_tables(client, [too_many_rows]).status_code == 422
    assert format_tables(client, [too_many_columns]).status_code == 422
    assert format_tables(client, [ok]).status_code == 200
    spread = format_tables(client, [big_cell] * 6)  # 600,000 chars in all — over MAX_SOURCE_CHARS
    assert (spread.status_code, spread.json()["detail"]["code"]) == (422, "grid_invalid")
