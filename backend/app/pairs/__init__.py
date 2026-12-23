"""짝 판정 한 곳(D24) — 두 언어 원문을 블록 표지로 짝지어 규칙 검사 · 넣을 자리를 낸다. 순수 — stdlib와 방언 · 적힌 번호 떼기만.
DB · API 쪽(다른 언어 저장 글 읽기 · 짝 행 · 라우터)은 제 모듈에 두고 여기서 다시 내보내지 않는다."""

from app.pairs.check import (
    PAIRED_FRONT_MATTER,
    PRIMARY_LANG,
    MissingBlock,
    PairBlock,
    PairInsert,
    PairSide,
    build_missing_block,
    build_missing_insert,
    build_missing_inserts,
    build_pair_side,
    check_pairs,
    find_insert_spot,
    read_block_text,
)
from app.pairs.numbers import NUMBER_TOLERANCE, extract_numbers, find_unmatched_numbers

__all__ = [
    "NUMBER_TOLERANCE",
    "MissingBlock",
    "PAIRED_FRONT_MATTER",
    "PRIMARY_LANG",
    "PairBlock",
    "PairInsert",
    "PairSide",
    "build_missing_block",
    "build_missing_insert",
    "build_missing_inserts",
    "build_pair_side",
    "check_pairs",
    "extract_numbers",
    "find_insert_spot",
    "find_unmatched_numbers",
    "read_block_text",
]
