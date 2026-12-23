"""Preview and table grid API tests — nothing is saved, every position is UTF-16."""

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.checks import post_json, post_preview
from tests.documents import DocIds, apply_utf16_edits, as_user, post_doc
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

    response = post_preview(client, ids, "# 목적 {#b-aaaa}\n\n본문 <b>x</b> {#b-bbbb}\n")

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


NUMBERED = """앞 문단 {#b-p000}

# 절차 {#b-h001}

## 세척 {#b-h002}

표 1. 조건 {#b-p001}

{#b-t001}
| 온도 | 시간 |
|---|---|
| 60 ℃ | 30분 |

1. 밸브를 연다. {#b-p002}

   ::: why
   압력을 낮춘다. {#b-p003}
   :::

   1. 천천히 연다. {#b-p004}
2. ![밸브](asset:a-abcd1234) {#b-g001}

{#b-t002}
| 가 | 나 |
|---|---|
| 1 | 2 |

![배치도](asset:a-abcd1234) {#b-g002}

{#b-f001}
```mermaid
flowchart TD
    n1["시작"]
    n2["끝"]
    n1 --> n2
```

표지 없는 새 제목
---
"""


def test_the_preview_says_every_number_and_every_place_a_link_can_point_to(client: TestClient) -> None:
    ids = new_revision(client)

    body = post_preview(client, ids, NUMBERED).json()

    assert body["numbers"] == [
        {"line": 2, "label": "1", "depth": 1, "kind": "heading"},
        {"line": 4, "label": "1.1", "depth": 2, "kind": "heading"},
        {"line": 13, "label": "1.1.1", "depth": 3, "kind": "step"},
        {"line": 19, "label": "1.1.1.1", "depth": 4, "kind": "step"},
        {"line": 20, "label": "1.1.2", "depth": 3, "kind": "step"},
        {"line": 37, "label": "1.2", "depth": 2, "kind": "heading"},
    ]
    assert body["targets"] == [
        {"id": "b-h001", "kind": "heading", "label": "1", "text": "절차", "line": 2},
        {"id": "b-h002", "kind": "heading", "label": "1.1", "text": "세척", "line": 4},
        {"id": "b-t001", "kind": "table", "label": "", "text": "표 1. 조건", "line": 9},
        {"id": "b-p002", "kind": "step", "label": "1.1.1", "text": "밸브를 연다.", "line": 13},
        {"id": "b-p004", "kind": "step", "label": "1.1.1.1", "text": "천천히 연다.", "line": 19},
        {"id": "b-g001", "kind": "step", "label": "1.1.2", "text": "밸브", "line": 20},
        {"id": "b-t002", "kind": "table", "label": "", "text": "가 · 나", "line": 23},
        {"id": "b-g002", "kind": "figure", "label": "", "text": "배치도", "line": 27},
        {"id": "b-f001", "kind": "flowchart", "label": "", "text": "시작 · 끝", "line": 30},
    ]


def test_the_preview_says_the_widths_of_every_table_at_its_delimiter_row(client: TestClient) -> None:
    ids = new_revision(client)
    many = "|" + " 가 |" * 17 + "\n|" + "---|" * 17 + "\n"
    source = (
        "# 기준\n\n| 항목 | 기준 | 기록 |\n| ---- | --------- | ------- |\n| 전도도 | 1.3 | FRM |\n\n1. 단계\n\n   {#b-t001}\n   | 구분 | 적용 범위 | 구역 | 제품 |\n   |---|---|---|---|\n"
        "   | 내용 | 합성 조제 탱크 | USP2 | 공통 |\n\n> | 가 | 나 |\n> |---|---|\n\n" + many
    )  # fmt: skip

    body = post_preview(client, ids, source).json()

    assert body["tables"] == [
        {"line": 3, "shares": [20, 45, 35], "is_auto": False, "min_share": 6},
        {"line": 10, "shares": [19, 43, 19, 19], "is_auto": True, "min_share": 6},
        {"line": 14, "shares": [50, 50], "is_auto": True, "min_share": 6},
        {"line": 17, "shares": [6] * 15 + [5] * 2, "is_auto": True, "min_share": None},  # too many columns to drag
    ]
    assert [line for line, text in enumerate(source.split("\n")) if "--|" in text or "-- |" in text] == [table["line"] for table in body["tables"]]
    assert body["html"].count("<colgroup>") == 4 and '<col style="width:45%">' in body["html"]


def test_a_heading_without_a_number_can_be_pointed_to_by_its_name(client: TestClient) -> None:
    ids = new_revision(client)

    body = post_preview(client, ids, "# 작업 지시 {#b-h001 .no-number}\n\n1. 읽는다. {#b-p001}\n\n# 준비 {#b-h002}\n\n1. 켠다. {#b-p002}\n").json()

    assert [(number["line"], number["label"]) for number in body["numbers"]] == [(4, "1"), (6, "1.1")]
    assert [(target["id"], target["kind"], target["label"], target["text"]) for target in body["targets"]] == [
        ("b-h001", "heading", "", "작업 지시"), ("b-h002", "heading", "1", "준비"), ("b-p002", "step", "1.1", "켠다."),
    ]  # fmt: skip


def test_the_text_of_a_target_is_one_short_line(client: TestClient) -> None:
    ids = new_revision(client)

    [target] = post_preview(client, ids, f"1. {'가나 ' * 60}\n   둘째 줄 {{#b-p001}}\n").json()["targets"]

    assert len(target["text"]) == 80 and target["text"].endswith("…") and "\n" not in target["text"]


def test_the_rules_of_the_revision_say_how_steps_are_numbered(client: TestClient, sysadmin: None) -> None:
    ids = new_revision(client)
    rules = client.get("/api/templates/SOP", headers=as_user("qa.member")).json()
    plain = {**rules["rules"], "numbering": {"severity": "warn", "steps": "plain"}}
    created = client.post("/api/admin/templates/SOP/versions", headers=as_user("dev.admin"), json={"rules": plain, "skeleton": rules["skeleton"]})
    later = new_revision(client)

    old, new = (post_preview(client, revision, "# 절차\n\n1. 켠다. {#b-p001}\n").json() for revision in (ids, later))
    client.post("/api/admin/templates/SOP/versions", headers=as_user("dev.admin"), json={"rules": rules["rules"], "skeleton": rules["skeleton"]})

    assert created.status_code == 201, created.text
    assert [number["label"] for number in old["numbers"]] == ["1", "1.1"] and ">1.1</span>" in old["html"]  # the revision keeps the rules it was opened with
    assert [number["label"] for number in new["numbers"]] == ["1"] and "<ol data-depth" in new["html"] and new["targets"] == []  # a plain 1 is not a clause a link can name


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


def test_the_grid_window_keeps_the_widths_of_a_table(client: TestClient) -> None:
    typed = parse_table(client, "| 항목 | 기준 |\n| ---- | ----------------: |\n| 가 | 나 |\n").json()["grid"]
    fitted = parse_table(client, MERGED_TABLE).json()["grid"]

    [markdown] = format_tables(client, [{**typed, "rows": [*typed["rows"], [{"text": "다"}, {"text": "라"}]]}]).json()["markdown"]

    assert (typed["weights"], fitted["weights"]) == ([3, 12], None)  # the shortest dashes of the same widths, 20 and 80 %
    assert parse_table(client, markdown).json()["grid"]["weights"] == [3, 12] and markdown.split("\n")[1] == "| ---  | ------------: |"
    assert format_tables(client, [{**typed, "weights": None}]).json()["markdown"][0].split("\n")[1] == "| ---  | ---: |"
    assert format_tables(client, [{**typed, "weights": [3, 3]}]).json()["markdown"][0].split("\n")[1] == "| ---  | ---: |"  # three and three is how a table says nothing
    for wrong in ([4, 16, 5], [4], []):  # another number of columns than the table has
        assert format_tables(client, [{**typed, "weights": wrong}]).json()["detail"]["code"] == "grid_invalid"
    assert format_tables(client, [{**typed, "weights": [0, 5]}]).status_code == format_tables(client, [{**typed, "weights": [1, 101]}]).status_code == 422


def write_delimiter(client: TestClient, line: str, shares: list[int] | None) -> Any:  # noqa: ANN401
    return post_json(client, "/api/dialect/tables/delimiter", {"line": line, "shares": shares})


def test_a_dragged_border_rewrites_the_one_line(client: TestClient) -> None:
    written = write_delimiter(client, "> | :--- | --- | ---: |", [20, 45, 35])
    fitted = write_delimiter(client, written.json()["line"], None)

    assert (written.status_code, written.json()) == (200, {"line": "> | :---- | --------- | -------: |"})
    assert fitted.json() == {"line": "> | :---  | ---       | ---:     |"}  # the cells keep the room they had, so the column lines stay straight


def test_a_line_that_is_no_delimiter_row_of_that_many_columns_is_refused(client: TestClient) -> None:
    refused = [write_delimiter(client, line, shares) for line, shares in [("| 가 | 나 |", [50, 50]), ("| --- | --- |", [100]), ("| --- | --- |\n| 가 | 나 |", None), ("---", None)]]

    assert [(answer.status_code, answer.json()["detail"]["code"]) for answer in refused] == [(422, "not_a_table")] * 4
    for shares in ([0, 100], [-5, 105], [50] * 101, "50"):
        assert write_delimiter(client, "| --- | --- |", shares).status_code == 422
    assert post_json(client, "/api/dialect/tables/delimiter", {"line": "| --- |"}).status_code == 422  # forgetting the widths is not asking for automatic ones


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


def test_a_long_run_of_dashes_over_many_rows_does_not_blow_the_table_up(client: TestClient) -> None:
    source = "| 가 | 나 |\n|" + "-" * 90_000 + "|---|\n" + "| 1 | 2 |\n" * 900

    grid = parse_table(client, source).json()["grid"]
    [markdown] = format_tables(client, [grid]).json()["markdown"]

    assert len(source) > 99_000 and len(markdown) < 13_000 and max(map(len, markdown.split("\n"))) < 60


def test_a_table_the_padding_would_carry_over_the_limit_is_refused_before_it_is_written(client: TestClient) -> None:
    """Every row is padded to the longest cell — one long cell over many rows is a few hundred times the text that was sent."""
    row = [{"text": "x"}, {"text": "y"}]
    grid = {"aligns": ["", ""], "rows": [[{"text": "가" * 50_000}, {"text": "y"}], *[row] * 999]}

    refused = format_tables(client, [grid])

    assert (refused.status_code, refused.json()["detail"]["code"]) == (422, "grid_invalid") and "over the source limit" in refused.json()["detail"]["reason"]
    assert format_tables(client, [{**grid, "rows": grid["rows"][:4]}]).status_code == 200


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
