"""Glyph coverage tests — the coverage table matches the fonts, and the check flags only what no font prints."""

import json
from pathlib import Path

from fontTools.ttLib import TTFont

from app.checks.collect import collect_checks
from app.dialect import build_doc_tree, parse_document
from app.pdf import FONT_DIR, PDF_DIR
from app.pdf.glyphs import check_glyphs, load_font_coverage
from app.templates.rules import parse_rules
from scripts.build_font_coverage import compute_font_coverage
from tests.pdf import tree_of

RULES = parse_rules({
    "kind": "SOP",
    "front_matter": {"required": [], "severity": "block"},
    "sections": {"severity": "block", "items": []},
    "numbering": {"severity": "warn"},
})


def test_font_coverage_file_matches_fonts() -> None:
    assert compute_font_coverage(FONT_DIR) == json.loads((PDF_DIR / "font_coverage.json").read_text(encoding="utf-8"))


def _cmap_codes(path: Path) -> set[int]:
    with TTFont(path, lazy=True) as font:
        return {code for code, glyph in font.getBestCmap().items() if glyph != ".notdef"}


def test_font_coverage_never_drops_a_font_file() -> None:
    # 글꼴 파일 하나라도(.ttf든 .otf든) 표 밖 글자가 있으면 덮음 검사가 찍히는 글자를 막는다 — 표를 다시 뽑는다
    coverage = load_font_coverage()
    fonts = sorted(FONT_DIR.glob("*.[ot]tf"))

    assert {path.suffix for path in fonts} == {".ttf", ".otf"}
    for path in fonts:
        assert _cmap_codes(path) <= coverage, path.name


def test_body_font_is_pretendard_first() -> None:
    # 미리보기와 같은 본문 글꼴(설계 개편 V8) — Nanum · Noto는 Pretendard에 없는 글자를 위해 뒤에 남긴다
    for name in ("sop.typ", "wi.typ"):
        assert '("Pretendard", "NanumGothic", "Noto Sans KR")' in (PDF_DIR / "styles" / name).read_text(encoding="utf-8"), name


def test_font_coverage_ranges_are_sorted_and_apart() -> None:
    ranges = compute_font_coverage(FONT_DIR)

    assert all(start <= end for start, end in ranges)
    assert all(left[1] + 1 < right[0] for left, right in zip(ranges, ranges[1:], strict=False))  # 맞붙은 구간은 하나로


def test_font_coverage_covers_korean_and_gmp_symbols() -> None:
    coverage = load_font_coverage()

    assert all(ord(c) in coverage for c in "가힣ㄱAz09℃±㎖㎎μ①é≒—·→≤≥°")
    assert ord("𝄞") not in coverage


def test_glyph_check_flags_uncovered() -> None:
    assert [(i.code, i.line, dict(i.args)) for i in check_glyphs(tree_of("음표 𝄞\n"))] == [
        ("glyph_missing", 0, {"char": "𝄞", "code": "U+1D11E"})
    ]
    assert check_glyphs(tree_of("25℃ 10㎖ 5㎎ μ ① é ≒\n")) == []


def test_glyph_check_reports_each_char_once_at_its_first_line() -> None:
    src = "첫 줄\n\n𝄞 와 𝄞\n\n| a |\n|---|\n| 𝄢 𝄞 |\n\n::: note\n𝄪\n:::\n"

    issues = check_glyphs(tree_of(src))

    assert [(i.args["char"], i.line, i.severity) for i in issues] == [("𝄞", 2, "block"), ("𝄢", 6, "block"), ("𝄪", 9, "block")]


def test_glyph_check_reads_front_matter_and_code() -> None:
    src = '---\ntitle: "𝄞 제목"\n---\n\n```text\n𝄢\n```\n'

    issues = check_glyphs(tree_of(src))

    assert [(i.args["char"], i.line) for i in issues] == [("𝄞", 0), ("𝄢", 4)]


def test_glyph_check_skips_spaces_controls_and_selectors() -> None:
    # 탭 · 세로 탭 · 쪽 넘김(Typst가 빈칸 · 줄바꿈으로 찍는다), 구분 글자 Zs · Zl, 서식 글자 Cf, 이체 선택자
    invisible = "".join(chr(code) for code in (0x09, 0x0B, 0x0C, 0xA0, 0x2028, 0x3000, 0x200B, 0x200D, 0xFEFF, 0xFE0F))

    controls = check_glyphs(tree_of(f"가{chr(0x01)}나{chr(0x1F)}다\n"))

    assert check_glyphs(tree_of(f"가{invisible}나\n")) == []
    # 그 밖의 제어 글자(Cc)는 Typst가 빈 네모로 찍는다(2026-12-21 측정) — 덮지 못한 글자와 같은 이슈
    assert [(i.code, i.severity, i.line, dict(i.args)) for i in controls] == [
        ("glyph_missing", "block", 0, {"char": chr(0x01), "code": "U+0001"}),
        ("glyph_missing", "block", 0, {"char": chr(0x1F), "code": "U+001F"}),
    ]


def test_collect_checks_includes_glyphs() -> None:
    parsed = parse_document("# 개요\n\n음표 𝄞\n")

    issues = collect_checks(parsed, build_doc_tree(parsed), lang="ko", kind="SOP", rules=RULES, icons={}, asset_ids=set())

    assert ("glyph_missing", "block", 2) in [(i.code, i.severity, i.line) for i in issues]
