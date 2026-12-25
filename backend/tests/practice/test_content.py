"""연습 글 — 장면마다 할 일이 진짜 검사에 그대로 잡히고, 그 밖의 오류는 하나도 없는지. 회사의 기본 SOP 규칙으로 본다."""

import json

import pytest

from app.checks.collect import collect_checks
from app.dialect import apply_edits
from app.pairs.check import PairSide, build_pair_side
from app.practice.content import DRAFT_BLOCKS, build_texts
from app.templates.rules import parse_rules
from app.templates.service import DEFAULTS_DIR

RULES = parse_rules(json.loads((DEFAULTS_DIR / "sop.json").read_text(encoding="utf-8"))["rules"])


def read_issues(sides: dict[str, PairSide], lang: str) -> list[tuple[str, str | None]]:
    other = "en" if lang == "ko" else "ko"
    side = sides[lang]
    issues = collect_checks(side.parsed, side.tree, lang=lang, kind="SOP", rules=RULES, icons={}, asset_ids=frozenset(), partner=sides[other])
    return [(issue.code, issue.block_id) for issue in issues]


def build_sides(texts: dict[str, str]) -> dict[str, PairSide]:
    return {lang: build_pair_side(lang, text, steps=RULES.numbering_steps) for lang, text in texts.items()}


@pytest.mark.parametrize(("lang", "other"), [("ko", "en"), ("en", "ko")])
def test_the_author_text_has_one_thing_to_do_for_each_scene_and_nothing_else(lang: str, other: str) -> None:
    sides = build_sides(build_texts("author", lang))
    assert read_issues(sides, lang) == [("pair_numbers", "b-scp2"), ("typed_numbers", "b-out1")]
    assert read_issues(sides, other) == [("pair_numbers", "b-scp2"), *[("ai_draft", block_id) for block_id in DRAFT_BLOCKS]]
    guided = [line for line, text in zip(sides[lang].parsed.lines, sides[lang].parsed.lines[2:], strict=False) if line.startswith("# ") and text.startswith("# ")]
    assert len(guided) == 1  # 안내 글이 보이는 빈 장 하나


@pytest.mark.parametrize("lang", ["ko", "en"])
def test_the_reviewer_text_has_nothing_to_fix(lang: str) -> None:
    texts = build_texts("reviewer", lang)
    sides = build_sides(texts)
    assert read_issues(sides, "ko") == read_issues(sides, "en") == []
    assert all(any(block.kind == "flowchart" for block in side.blocks.values()) for side in sides.values())


def test_the_typed_number_goes_away_with_its_fix() -> None:
    sides = build_sides(build_texts("author", "ko"))
    side = sides["ko"]
    issues = collect_checks(side.parsed, side.tree, lang="ko", kind="SOP", rules=RULES, icons={}, asset_ids=frozenset())
    [typed] = [issue for issue in issues if issue.code == "typed_numbers"]
    assert "## 기준을 벗어난 저울 {#b-out1}" in apply_edits(side.parsed.source, list(typed.fix))
