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


def test_long_space_run_between_two_numbers_reads_units_in_linear_time() -> None:
    started = time.perf_counter()

    assert read_unit_values(f"5{GAP}10 mL") == [("5", None), ("10", "mL")]
    assert time.perf_counter() - started < MAX_SECONDS
