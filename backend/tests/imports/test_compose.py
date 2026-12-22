"""고름 얹기의 차례 — 보고는 꼭 볼 것 먼저 · 문서 차례, 두 원문의 블록은 한 차례로 합쳐진다."""

from app.imports.compose import rank_blocks, sort_report


def make_line(code: str, block_id: str, level: str = "must") -> dict[str, object]:
    return {"code": code, "level": level, "lang": "ko" if block_id else "", "block_id": block_id, "text": "", "count": 1}


def test_the_report_follows_the_document_across_both_languages() -> None:
    """한쪽 원문에만 있는 블록도 제 자리에 — 영문은 1 · 2 · 4, 국문은 1 · 3 · 4. AI 초안 표시가 든 표지도 표지다."""
    en = "가 {#b-0001}\n\n나 {#b-0002}\n\n라 {#b-0004 .ai-draft}\n"
    ko = "가 {#b-0001}\n\n다 {#b-0003}\n\n라 {#b-0004}\n"
    lines = [
        make_line("toc_dropped", "", "note"), make_line("text_lost", ""), make_line("image_unusable", "b-0004"), make_line("pair_check", "b-0003"),
        make_line("letter_list_plain", "b-0001", "note"), make_line("value_not_clause", "b-0001"), make_line("layout_guessed", ""),
    ]  # fmt: skip

    ordered = [(line["code"], line["block_id"]) for line in sort_report(lines, rank_blocks([en, ko]))]

    assert ordered == [
        ("layout_guessed", ""), ("value_not_clause", "b-0001"), ("pair_check", "b-0003"), ("image_unusable", "b-0004"), ("text_lost", ""),
        ("letter_list_plain", "b-0001"), ("toc_dropped", ""),
    ]  # fmt: skip
