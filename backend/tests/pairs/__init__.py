"""Pair judgement test helpers — two-language sources with hand-written block markers."""

from typing import Any

from app.dialect import Issue
from app.pairs import PairSide, build_pair_side, check_pairs

# 두 언어 머리 — doc_no · type · rev는 같고 title · dept는 언어마다 다르다(D24 pair_front_matter가 보지 않는 칸)
FRONT_EN = '---\ndoc_no: "SOP-QA-001"\ntitle: "Weighing"\ntype: SOP\nlang: en\nrev: "4"\ndept: "QA"\n---\n\n'
FRONT_KO = '---\ndoc_no: "SOP-QA-001"\ntitle: "원료 칭량"\ntype: SOP\nlang: ko\nrev: "4"\ndept: "품질보증"\n---\n\n'
FRONTS = {"en": FRONT_EN, "ko": FRONT_KO}


def make_side(lang: str, body: str) -> PairSide:
    """그 언어 머리 + 표지를 직접 적은 블록 글."""
    return build_pair_side(lang, FRONTS[lang] + body, steps="clause")


def list_found(issues: list[Issue]) -> list[tuple[str, str, dict[str, Any]]]:
    return [(issue.code, issue.severity, dict(issue.args)) for issue in issues]


def check_bodies(ko_body: str, en_body: str) -> list[tuple[str, str, dict[str, Any]]]:
    """한국어 쪽(mine)에서 본 짝 검사 — 코드 · 무게 · 값."""
    return list_found(check_pairs(make_side("ko", ko_body), make_side("en", en_body)))
