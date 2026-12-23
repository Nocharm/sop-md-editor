"""Worst-case time tests — long runs of spaces must not make the marker regexes quadratic (one paste could hold the single worker for seconds)."""

import time

import pytest

from app.dialect import ensure_block_ids, parse_document
from app.pairs.units import read_unit_values

FRONT = '---\ndoc_no: "SOP-QA-001"\ntitle: "x"\ntype: SOP\nlang: en\nrev: "1"\ndept: "QA"\n---\n\n'
GAP = " " * 60_000
MAX_SECONDS = 1.0  # 고치기 전에는 4만 자에 6.6초 — 느린 CI에서도 넉넉한 상한


@pytest.mark.parametrize(
    "body",
    [f"a{GAP}b {{#b-p001}}\n", f"a{GAP}{{#b-p001}}\n", f"# 1 a{GAP}b ## {{#b-h001}}\n", f"a {{#b-p001}}{GAP}b{GAP}c {{#b-p002}}\n"],
    ids=["gap-in-text", "gap-before-marker", "heading", "stray"],
)
def test_long_space_runs_parse_in_linear_time(body: str) -> None:
    started = time.perf_counter()
    parsed = parse_document(FRONT + body)
    ensure_block_ids(parsed)

    assert time.perf_counter() - started < MAX_SECONDS
    assert parsed.blocks and parsed.blocks[0].id is not None


@pytest.mark.parametrize(
    "body",
    [
        f"a{GAP}b {{#b-p001 .ai-draft}}\n",
        f"a{GAP}{{#b-p001 .ai-draft}}\n",
        f"# 1 a{GAP}b ## {{#b-h001 .ai-draft}}\n",
        f"a {{#b-p001 .ai-draft}}{GAP}b{GAP}c {{#b-p002 .ai-draft}}\n",
        f"{{#b-t001 .ai-draft}}{GAP}\n| a |\n|---|\n",
        "a " + "{#b-p001 .ai-draft} " * 5_000 + "\n",
        f"# 1 a{GAP}b ## {{#b-h001 .no-number .ai-draft}}\n",
        "# a " + "{#b-p001 .ai-draft .no-number} " * 5_000 + "\n",
    ],
    ids=["gap-in-text", "gap-before-marker", "heading", "stray", "line-marker-trailing-gap", "many-marks", "two-classes", "many-marks-with-two-classes"],
)
def test_long_space_runs_around_a_draft_marker_parse_in_linear_time(body: str) -> None:
    started = time.perf_counter()
    parsed = parse_document(FRONT + body)
    ensure_block_ids(parsed)

    assert time.perf_counter() - started < MAX_SECONDS
    assert any(block.is_draft for block in parsed.blocks)


@pytest.mark.parametrize(
    "body",
    [
        f"a {{#b-p001{GAP}.ai-draft}}\n", f"a {{#b-p001 {GAP}.ai-draft}}\n", f"a {{#b-p001 .ai-draft{GAP}}}\n", f"a {{#b-p001 .ai-draft}}{GAP}x\n",
        "# a {#b-p001" + " .no-number .ai-draft" * 5_000 + "}\n",
    ],
    ids=["gap-inside-id", "gap-before-class", "gap-after-class", "text-after", "many-classes"],
)
def test_long_space_runs_inside_a_draft_marker_that_does_not_match_parse_in_linear_time(body: str) -> None:
    started = time.perf_counter()
    ensure_block_ids(parse_document(FRONT + body))

    assert time.perf_counter() - started < MAX_SECONDS


def test_long_space_run_between_two_numbers_reads_units_in_linear_time() -> None:
    started = time.perf_counter()

    assert read_unit_values(f"5{GAP}10 mL") == [("5", None), ("10", "mL")]
    assert time.perf_counter() - started < MAX_SECONDS
