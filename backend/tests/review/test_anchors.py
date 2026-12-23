"""Anchor tests — visible block text, finding a quote again after edits, putting suggestions into the source and taking them back."""

import ast
import pathlib
import random
import re
from html.parser import HTMLParser

import pytest

from app.dialect import TextEdit, apply_edits, build_doc_tree, positions, render_html, to_utf16_edits
from app.dialect.flowchart.mermaid import read_flowchart
from app.dialect.flowchart.types import Flowchart
from app.review import (
    Anchor,
    ReviewBlock,
    ReviewSource,
    SourceChange,
    apply_suggestion,
    build_anchor,
    build_review_source,
    build_suggestion_edits,
    can_revert,
    capture_selection,
    carry_anchor,
    find_anchor,
    resolve_anchor,
    revert_suggestion,
)
from tests.dialect.flowchart.test_official_grammar import read_officially
from tests.documents import apply_utf16_edits
from tests.review import pick
from tests.review.block_text_cases import REGENERATE, build_case, load_cases
from tests.synthetic import build_flowchart_source, build_long_source, build_random_source, mark_blocks

NEXT = "\n\n다음 문단은 그대로다. {#b-p002}\n\n{#b-t002}\n| 다음 표 | 값 |\n|---|---|\n| 그대로 | 1 |\n"  # 제안이 건드리면 안 되는 뒤 블록들


class ScreenReader(HTMLParser):
    """화면이 미리보기에서 블록 글을 모으는 규칙(docs/architecture/review-api.md)을 서버 함수와 따로 적은 것 — 둘이 같은 글을 내는지 본다."""

    SKIPPED = frozenset({"md-icon-missing", "md-missing", "md-raw"})
    VOID = frozenset({"br", "hr", "img", "col"})

    def __init__(self) -> None:
        super().__init__()
        self.blocks: list[tuple[str, str]] = []
        self.path: list[str] = []
        self.block_depth = self.skip_depth = 0  # 블록 요소 · 건너뛰는 요소가 열린 깊이(닫히면 0)
        self.row = self.cell = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "br":
            self.add("\n")
        if tag in self.VOID:
            return
        self.path.append(tag)
        if values.get("data-block-id"):
            self.blocks.append((str(values["data-block-id"]), ""))
            self.block_depth, self.row, self.cell = len(self.path), 0, 0
        elif values.get("class") in self.SKIPPED and not self.skip_depth:
            self.skip_depth = len(self.path)
        elif tag == "tr":
            self.add("\n" if self.row else "")
            self.row, self.cell = self.row + 1, 0
        elif tag in ("td", "th"):
            self.add("\t" if self.cell else "")
            self.cell += 1
        elif tag == "g":  # 흐름도의 상자 · 화살표 글 — 표의 줄처럼 사이에 줄바꿈
            self.add("\n" if self.row else "")
            self.row += 1

    def handle_endtag(self, tag: str) -> None:
        if len(self.path) == self.block_depth:
            self.block_depth = 0
        if len(self.path) == self.skip_depth:
            self.skip_depth = 0
        assert self.path.pop() == tag

    def handle_data(self, data: str) -> None:
        is_literal = "pre" in self.path
        text = data.lstrip("\n") if is_literal and self.blocks and not self.blocks[-1][1] else data
        self.add(text if is_literal or "svg" in self.path else text.replace("\n", " "))  # SVG 글의 줄바꿈은 <br>이다 — 줄 나누기는 줄바꿈을 넣지 않는다

    def add(self, text: str) -> None:
        if self.block_depth and not self.skip_depth:
            block_id, before = self.blocks[-1]
            self.blocks[-1] = (block_id, before + text)


def test_block_text_cases_match_the_code() -> None:
    cases = load_cases()

    for case in cases:
        assert build_case(case["name"], case["source"]) == case, f"{case['name']}: the preview HTML or the block text changed — {REGENERATE}"
    assert len({case["name"] for case in cases}) == len(cases)


def test_block_text_is_what_the_screen_collects_from_the_html() -> None:
    rng = random.Random(5)
    sources = [case["source"] for case in load_cases()] + [source for _ in range(200) if (source := build_random_source(rng)) is not None]
    sources += [build_flowchart_source(rng) for _ in range(100)]

    for source in sources:
        review, screen = build_review_source(source), ScreenReader()
        screen.feed(render_html(build_doc_tree(review.parsed, steps="clause"), icons={}))
        screen.close()
        for block_id, text in dict(reversed(screen.blocks)).items():  # 같은 표지가 둘이면 먼저 나온 것
            assert review.get_block(block_id).text == text, source


# ── 고른 글을 닻으로


def test_a_selection_becomes_the_anchor_the_server_would_build() -> None:
    text = "😀" * 20 + " 하루 3회 세척하고 주 3회 점검한다. 결과를 기록하고 서명한 뒤 보관한다. 끝"
    block = build_review_source(f"{text} {{#b-p001}}\n").get_block("b-p001")
    assert block is not None
    start = text.index("3회")
    sent = Anchor("b-p001", "3회", "😀" * 14 + " 하루 ", text[start + 2 : start + 34], start + 20)  # 화면이 UTF-16으로 센 문맥 32 · 처음 자리

    assert capture_selection(block, sent) == build_anchor(block, start, start + 2)
    assert capture_selection(block, Anchor("b-p001", "끝", text[-33:-1], "", len(text) - 1)) == build_anchor(block, len(text) - 1, len(text))
    assert capture_selection(block, Anchor("b-p001", "3회", "하루 ", " 세척", start)) is None  # 블록 가운데인데 문맥이 짧다 — 블록 처음 · 끝이 아니다


def test_a_selection_from_an_old_screen_is_found_or_refused() -> None:
    names = ("세척", "헹굼", "소독", "건조", "보관")
    rows = ["{#b-t001}", "| 단계 | 횟수 | 시간 |", "|---|---|---|", *(f"| {name} | 3회 | 30분 이상 둔다 |" for name in names)]
    shown = pick(build_review_source("\n".join(rows)), "3회", "b-t001", nth=3)
    sent = Anchor("b-t001", shown.quote, shown.prefix, shown.suffix, shown.start)

    def capture(changed: list[str]) -> Anchor | None:
        block = build_review_source("\n".join(changed)).get_block("b-t001")
        assert block is not None
        return capture_selection(block, sent)

    assert capture(rows) == shown
    moved = capture([*rows[:3], "| 준비 | 확인 | 5분 |", *rows[3:]])
    assert moved is not None and (moved.start, moved.prefix, moved.suffix) == (shown.start + len("준비\t확인\t5분\n"), shown.prefix, shown.suffix)
    edited = [*rows[:6], rows[6].replace("3회", "5회"), rows[7]]
    assert capture(edited) is None  # 검토자가 고른 칸을 작성자가 이미 고쳤다 — 다른 줄의 "3회"에 달지 않는다
    block = build_review_source("\n".join(edited)).get_block("b-t001")
    assert block is not None and find_anchor(block.text, sent) is None  # 쌍둥이를 세지 않은 닻이어도 — 앞 문맥이 통째로 맞는 그 칸이 따로 보인다


def test_a_comment_beside_a_control_character_finds_its_place() -> None:
    """Word의 숨은 하이픈처럼 제어 글자가 섞인 글 — 흐름도의 닻이 상자 id를 가르는 글자(U+001F)가 문단에 있어도 그저 글이다."""
    source = "정제수\x1f로 하루 3회 세척한다. {#b-p001}\n\n{#b-c001}\n```\nn1\x1f저울 영점\n```\n"

    for quote, block_id in (("3회", "b-p001"), ("영점", "b-c001")):
        review = build_review_source(source)
        anchor = pick(review, quote, block_id)
        assert "\x1f" in anchor.prefix
        assert resolve_anchor(review, anchor).state == "ok"
        assert resolve_anchor(build_review_source(source.replace("정제수", "맑은 정제수").replace("저울", "전자저울")), anchor).state == "ok"


# ── 다시 찾기


def test_an_anchor_knows_its_text_and_source_ranges() -> None:
    source = "1. 첫 단계 {#b-s001}\n2. **정제수**로 :icon[goggles] 3회 세척한다. {#b-p001}\n"
    review = build_review_source(source)

    resolved = resolve_anchor(review, pick(review, "정제수로  3회"))

    assert (resolved.state, resolved.reason, resolved.text_range) == ("ok", None, (0, 8))
    assert resolved.block is not None and (resolved.block.kind, resolved.block.line, resolved.block.text) == ("para", 1, "정제수로  3회 세척한다.")
    assert resolved.source_range is not None and source[slice(*resolved.source_range)] == "정제수**로 :icon[goggles] 3회"  # 사이의 표시까지 칠한다


def test_ranges_convert_to_browser_positions() -> None:
    source = "😀 앞 문단 {#b-p000}\n\n👩‍🔬 **칭량** 😀 확인 {#b-p001}\n"
    review = build_review_source(source)
    resolved = resolve_anchor(review, pick(review, "칭량 😀 확인"))
    assert resolved.block is not None and resolved.text_range is not None and resolved.source_range is not None

    def cut(text: str, start: int, end: int) -> str:
        return text.encode("utf-16-le")[start * 2 : end * 2].decode("utf-16-le")

    assert cut(resolved.block.text, *map(resolved.block.utf16.to_utf16, resolved.text_range)) == "칭량 😀 확인"
    assert cut(source, *map(review.utf16.to_utf16, resolved.source_range)) == "칭량** 😀 확인"


def test_whole_block_document_and_missing_block_anchors() -> None:
    review = build_review_source("**세척**한다. {#b-p001}\n\n![](asset:a-abcd1234) {#b-f001}\n")

    whole = resolve_anchor(review, Anchor("b-p001"))
    assert (whole.state, whole.text_range, whole.source_range) == ("ok", None, (2, 9))
    assert resolve_anchor(review, Anchor("b-f001")).source_range is None  # 글이 없는 그림
    assert resolve_anchor(review, Anchor()).state == "general"
    missing = resolve_anchor(review, Anchor("b-gone", "세척", "", "한다.", 0))
    assert (missing.state, missing.reason, missing.block) == ("stale", "block_missing", None)
    assert build_suggestion_edits(whole, "건조한다.") is None and apply_suggestion(review, Anchor("b-p001"), "건조한다.") == "markup"


def find_again(anchor: Anchor, source: str) -> str | None:
    """고친 원문에서 다시 찾은 글을 표시해 — 못 찾으면 까닭."""
    resolved = resolve_anchor(build_review_source(source), anchor)
    if resolved.block is None or resolved.text_range is None:
        return resolved.reason
    start, end = resolved.text_range
    return resolved.block.text[:start] + "[" + resolved.block.text[start:end] + "]" + resolved.block.text[end:]


def test_an_anchor_follows_its_block_and_its_neighbours() -> None:
    source = "칭량은 ±0.5% 이내로 하고 5분 동안 섞는다. {#b-p001}\n\n뒤 문단 {#b-p002}\n"
    anchor = pick(build_review_source(source), "5분")

    assert find_again(anchor, "뒤 문단 {#b-p002}\n\n> - " + source.split("\n")[0] + "\n") == "칭량은 ±0.5% 이내로 하고 [5분] 동안 섞는다."  # 블록을 옮기고 목록에 넣었다
    assert find_again(anchor, source.replace("±0.5%", "±0.3%")) == "칭량은 ±0.3% 이내로 하고 [5분] 동안 섞는다."  # 같은 문단의 다른 제안을 받았다
    assert find_again(anchor, source.replace("칭량은", "먼저 5분 예열한다. 칭량은")) == "먼저 5분 예열한다. 칭량은 ±0.5% 이내로 하고 [5분] 동안 섞는다."
    assert find_again(anchor, source.replace("5분", "10분")) == "text_changed"
    assert find_again(anchor, source.replace("b-p001", "b-new1")) == "block_missing"


def test_a_short_quote_needs_its_context() -> None:
    source = "하루 3회 세척하고 주 1회 점검한다. {#b-p001}\n"
    anchor = pick(build_review_source(source), "3회")
    assert anchor.twin_context == -1

    # 고른 "3회"를 "4회"로 고치고 다른 "3회"가 생겼다 — 문맥은 빈칸 하나씩만 맞는다
    assert find_again(anchor, source.replace("3회", "4회").replace("주 1회", "주 3회")) == "text_changed"
    # 고른 글 2자 + 맞은 문맥 10자 = 근거 12자(뒤 " 세척하고 주 1회"), 한 글자만 덜 맞아도 낡음
    assert find_again(anchor, "매일 [3회] 세척하고 주 1회 검사한다. {#b-p001}\n".replace("[", "").replace("]", "")) == "매일 [3회] 세척하고 주 1회 검사한다."
    assert find_again(anchor, "매일3회 세척하고 주 2회 점검한다. {#b-p001}\n") == "text_changed"


def test_a_lone_short_quote_needs_one_whole_side() -> None:
    """근거가 12자가 안 되는 짧은 항목 — 하나뿐인 글이고 한쪽이 블록 끝까지 그대로면 낱말 하나를 고쳤다고 의견을 잃지 않는다. 처음에는 두 쪽이 다 맞아야 했다:
    24자 아래 항목의 절반이 옆 낱말 하나에 낡았고, 잘못 붙는 것을 막는 데는 보탬이 없었다(똑같은 글이 더 있으면 어차피 이 규칙을 쓰지 않는다)."""
    source = "주 3회 {#b-p001}\n"
    anchor = pick(build_review_source(source), "3회")

    assert find_again(anchor, source) == "주 [3회]"
    assert find_again(anchor, "주 3회 이상 {#b-p001}\n") == "주 [3회] 이상"
    assert find_again(anchor, "매주 3회 {#b-p001}\n") == "매주 [3회]"
    assert find_again(anchor, "매주 3회 이상 {#b-p001}\n") == "text_changed"  # 두 쪽 다 바뀌었다
    assert find_again(anchor, "주 5회, 월 3회 {#b-p001}\n") == "월 [3회]".replace("월", "주 5회, 월")  # 고친 자리도 그 옆도 블록 끝이라 같은 곳으로 본다
    assert find_again(anchor, "주 3회, 월 3회 이상 {#b-p001}\n") == "text_changed"  # 이제 둘이다
    grown = pick(build_review_source("세척 5분 {#b-p001}\n"), "5분")
    assert find_again(grown, "세척 15분, 건조 5분 {#b-p001}\n") == "text_changed"  # 처음 것은 자라 다른 값이 됐고, 새로 생긴 것이 블록 끝에 있다


def test_repeated_text_goes_by_context_and_a_copy_makes_it_unclear() -> None:
    source = "정제수로 3회 세척하고 주사용수로 3회 헹군다. {#b-p001}\n"
    review = build_review_source(source)

    first, second = pick(review, "3회"), pick(review, "3회", nth=1)

    assert (first.twin_context, second.twin_context) == (4, 4)  # 앞 "수로 " · 뒤 " "까지는 다른 "3회"도 맞는다
    assert find_again(first, source) == "정제수로 [3회] 세척하고 주사용수로 3회 헹군다."
    assert find_again(second, source) == "정제수로 3회 세척하고 주사용수로 [3회] 헹군다."
    # 나중에 문장을 베껴 붙였다 — 어느 쪽이 처음 것인지 알 수 없다. 전에는 처음 자리에 가까운 쪽이라 했는데, 고친 칸을 베낀 표에서도 그 규칙이 똑같은 다른 글을
    # 골라 붙었다(애매하면 낡음)
    once = "정제수로 충분히 세척하고 건조한다."
    assert find_again(pick(build_review_source(f"{once} {{#b-p001}}\n"), "세척하고"), f"{once} {once} {{#b-p001}}\n") == "text_changed"
    # 두 문장으로 나눠 고쳐 썼다 — 둘 다 처음 문장과 똑같이 닮았다
    whole = pick(build_review_source("배관을 정제수로 충분히 세척하고 건조한 뒤 보관한다. {#b-p001}\n"), "세척하고")
    assert find_again(whole, "탱크는 정제수로 충분히 세척하고 말린다. 호스는 정제수로 충분히 세척하고 닦는다. {#b-p001}\n") == "text_changed"


@pytest.mark.parametrize(
    ("text", "quote", "grown"),
    [
        pytest.param("교반기를 5분 동안 돌린 뒤 시료를 채취한다.", "5분", "25분", id="a digit in front"),
        pytest.param("Rinse the tank 3 times with purified water.", "3", "30", id="a digit behind"),
        pytest.param("허용 오차는 0.5% 이내로 하고 벗어나면 다시 잰다.", "0.5%", "10.5%", id="a digit before a decimal"),
        pytest.param("보관 기간은 3년으로 하고 그 뒤 폐기한다.", "3년", "1.3년", id="a decimal point in front"),
        pytest.param("Weigh at least 2.5 kg of the raw material.", "2.5", "2.55", id="one more decimal"),
        pytest.param("Keep below 8 °C during storage and transport.", "8 °C", "-8 °C", id="a minus sign"),
        pytest.param("시료를 5 mL씩 두 번 취해 바로 분석한다.", "5", "2–5", id="a range"),
        pytest.param("SOP-QA-001 에 따라 세척하고 결과를 기록한다.", "SOP-QA-001", "SOP-QA-001-1", id="a longer document number"),
        pytest.param("원료는 승인된 업체에서만 받고 성적서를 확인한다.", "승인", "미승인", id="a Korean prefix"),
        pytest.param("Use only approved suppliers and keep their certificates.", "approved", "unapproved", id="an English prefix"),
        pytest.param("Record the weight of each vessel in the batch record.", "vessel", "vessels", id="an English ending"),
    ],
)
def test_text_that_grew_into_another_number_or_word_is_not_the_quote(text: str, quote: str, grown: str) -> None:
    """글자는 그대로 있어도 다른 값 · 다른 말이다 — 옛 제안을 받으면 "5분"에 단 "10분"이 "210분"이 된다. 받은 글이 자란 뒤의 받기 취소도 같다."""
    source = f"{text} {{#b-p001}}\n"
    now = build_review_source(source.replace(quote, grown, 1))
    anchor = pick(build_review_source(source), quote)

    assert find_again(anchor, now.parsed.source) == "text_changed"
    assert apply_suggestion(now, anchor, "바꾼 글") == "stale"
    change = accept(source.replace(quote, "처음 글", 1), "처음 글", quote)
    assert change.applied is not None and change.review.parsed.source == source
    assert not can_revert(now, change.applied) and revert_suggestion(now, change.applied) is None


def test_a_number_whose_unit_changed_is_not_the_quote() -> None:
    source = "교반기를 30분 동안 돌린 뒤 시료를 채취한다. {#b-p001}\n"
    assert find_again(pick(build_review_source(source), "30"), source.replace("30분", "30시간")) == "text_changed"


@pytest.mark.parametrize(
    ("text", "quote", "changed"),
    [
        pytest.param("정제수를 받아 탱크를 세척한다.", "정제수", "정제수로", id="another particle"),
        pytest.param("탱크를 세척한 뒤 건조한다.", "세척", "세척하고", id="another ending"),
        pytest.param("교반기를 5분 동안 돌린다.", "5분", "5분간", id="a suffix behind a unit"),
        pytest.param("온도(25 °C)를 확인한다.", "25 °C", "25 °C 이하", id="a word behind a space"),
    ],
)
def test_a_new_ending_does_not_make_it_another_word(text: str, quote: str, changed: str) -> None:
    now = f"{text.replace(quote, changed, 1)} {{#b-p001}}\n"
    assert str(find_again(pick(build_review_source(f"{text} {{#b-p001}}\n"), quote), now)).count(f"[{quote}]") == 1


ROWS = ("외관 | 이상 없음", "pH | 6.8 ~ 7.2", "수분 | 5.0% 이하")


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        pytest.param(("외관 | 이상 없음", "냄새 | 이상 없음", "pH | 6.8 ~ 7.2", "수분 | 5.0% 이하"), "외관", id="a row with the same value right below"),
        pytest.param(("냄새 | 이상 없음", "외관 | 이상 없음", "pH | 6.8 ~ 7.2", "수분 | 5.0% 이하"), "외관", id="and right above"),
        pytest.param(("pH | 6.8 ~ 7.2", "수분 | 5.0% 이하", "외관 | 이상 없음"), "외관", id="the row moved to the end"),
        pytest.param(("외관 | 무색 투명", "냄새 | 이상 없음", "pH | 6.8 ~ 7.2", "수분 | 5.0% 이하"), None, id="the cell was fixed and its row copied with the old value"),
        pytest.param(("외관 | 무색 투명", "pH | 6.8 ~ 7.2", "수분 | 이상 없음"), None, id="another cell took the old value"),
        pytest.param(("외관 | 무색 투명", "외관 | 이상 없음", "pH | 6.8 ~ 7.2", "수분 | 5.0% 이하"), None, id="a second row with the same name"),
    ],
)
def test_a_cell_comment_stays_with_its_row_or_goes_stale(rows: tuple[str, ...], expected: str | None) -> None:
    """표에서 가장 흔한 고침 — 줄을 베껴 더하고 칸을 고친다. 값이 같은 다른 줄에 붙으면 그 줄이 고쳐진다."""

    def build(lines: tuple[str, ...]) -> ReviewSource:
        return build_review_source("\n".join(["{#b-t001}", "| 항목 | 기준 |", "|---|---|", *(f"| {line} |" for line in lines)]) + "\n")

    anchor = pick(build(ROWS), "이상 없음", "b-t001")
    found = resolve_anchor(build(rows), anchor)

    assert found.block is not None
    assert (None if found.text_range is None else found.block.text[: found.text_range[0]].split("\n")[-1].strip()) == expected


def test_long_rows_are_told_apart_by_their_first_cell() -> None:
    """32자보다 긴 설명이 사이에 낀 줄 — 어느 줄인지는 줄 처음의 이름이 말해 주고, 똑같은 긴 줄은 이름만 고쳐도 가릴 수 없다."""
    long = "정제수로 안쪽 면을 위에서 아래로 충분히 헹군 뒤 물기를 닦고 뚜껑을 덮는다"

    def build(*names: str) -> str:
        return "\n".join(["{#b-t001}", "| 단계 | 방법 | 담당 |", "|---|---|---|", *(f"| {name} | {long} | 작업자 |" for name in names)]) + "\n"

    anchor = pick(build_review_source(build("탱크 세척", "교반기 세척")), "작업자", "b-t001")
    assert str(find_again(anchor, build("탱크 세척", "호스 세척", "교반기 세척"))).split("\n")[1] == f"탱크 세척\t{long}\t[작업자]"

    first = pick(build_review_source(build("세척", "세척", "보관")), "작업자", "b-t001")
    assert find_again(first, build("탱크 세척", "세척", "보관")) == "text_changed"


def test_a_sentence_comment_does_not_move_to_a_copied_sentence() -> None:
    first = "탱크를 정제수로 헹군 뒤 작업자가 서명한다."
    copied = "호스를 정제수로 헹군 뒤 작업자가 서명한다."
    anchor = pick(build_review_source(f"{first} 필터를 갈아 끼운다. {{#b-p001}}\n"), "작업자가")

    assert find_again(anchor, f"{first} {copied} 필터를 갈아 끼운다. {{#b-p001}}\n") == f"{first} {copied} 필터를 갈아 끼운다.".replace("작업자가", "[작업자가]", 1)
    fixed = first.replace("작업자가", "QA가")
    assert find_again(anchor, f"{fixed} {copied} 필터를 갈아 끼운다. {{#b-p001}}\n") == "text_changed"  # 고친 문장을 베껴 옛 글로 한 문장 더했다


def test_an_undo_does_not_touch_a_row_that_took_the_accepted_value() -> None:
    def build(*rows: str) -> str:
        return "\n".join(["{#b-t001}", "| 단계 | 횟수 | 담당 |", "|---|---|---|", *(f"| {row} |" for row in rows)]) + "\n"

    review = build_review_source(build("세척 | 3회 | 작업자", "헹굼 | 2회 | 작업자"))
    change = apply_suggestion(review, pick(review, "3회", "b-t001"), "5회")
    assert isinstance(change, SourceChange) and change.applied is not None

    later = build_review_source(build("세척 | 6회 | 작업자", "헹굼 | 5회 | 작업자"))  # 작성자가 받은 칸을 또 고치고 아래 칸에 같은 값을 적었다
    assert revert_suggestion(later, change.applied) is None
    added = build_review_source(build("세척 | 5회 | 작업자", "소독 | 5회 | 작업자", "헹굼 | 2회 | 작업자"))
    back = revert_suggestion(added, change.applied)
    assert back is not None and back.review.parsed.source == build("세척 | 3회 | 작업자", "소독 | 5회 | 작업자", "헹굼 | 2회 | 작업자")


def test_an_edited_twin_is_never_mistaken_for_the_original() -> None:
    sentence = "정제수로 3회 세척한 뒤 건조한다."
    source = f"{sentence} 기록한다. {sentence} {{#b-p001}}\n"
    anchor = pick(build_review_source(source), sentence)

    # 고른 문장이 12자보다 길어도, 만들 때 똑같은 문장이 또 있었으니 그것만으로는 근거가 아니다
    assert find_again(anchor, source.replace("3회", "5회", 1)) == "text_changed"
    assert find_again(anchor, source.replace("기록한다", "서명한다")) == f"[{sentence}] 서명한다. {sentence}"


def test_repeated_table_cells_stay_with_their_row() -> None:
    lines = ["{#b-t001}", "| 단계 | 횟수 | 시간 |", "|---|---|---|", *["| 세척 | 3회 | 30분 이상 |"] * 4]
    anchor = pick(build_review_source("\n".join(lines)), "3회", "b-t001", nth=1)

    def edit_row(number: int, old: str, new: str) -> str:
        return "\n".join(line.replace(old, new) if at == number else line for at, line in enumerate(lines))

    assert resolve_anchor(build_review_source("\n".join(lines)), anchor).text_range == (anchor.start, anchor.start + 2)
    assert find_again(anchor, edit_row(4, "3회", "4회")) == "text_changed"  # 그 줄의 칸을 고쳤다 — 똑같은 다른 줄로 옮겨 붙지 않는다
    assert str(find_again(anchor, edit_row(3, "30분", "20분"))).startswith("단계\t횟수\t시간\n세척\t3회\t20분 이상\n세척\t[3회]\t30분 이상\n")
    # 맨 아래 줄을 고쳤다 — 전에는 앞 문맥이 많이 맞는 둘째 줄로 보았는데, 뒤 문맥은 이제 첫 줄이 통째로 맞는다: 첫 줄이 처음 자리이고 둘째 줄이 나중에 베낀
    # 줄일 수도 있다(애매하면 낡음). 받기로 바뀐 것이면 carry_anchor가 자리를 안다
    assert find_again(anchor, edit_row(6, "3회", "5회")) == "text_changed"


def test_identical_rows_are_told_apart_only_while_nothing_moved() -> None:
    lines = ["{#b-t001}", "| 단계 | 횟수 |", "|---|---|", *["| 세척 | 3회 |"] * 12]
    anchor = pick(build_review_source("\n".join(lines)), "3회", "b-t001", nth=6)
    assert anchor.twin_context == len(anchor.prefix) + len(anchor.suffix)  # 이웃 줄은 문맥까지 똑같다

    def find_start(changed: list[str]) -> int | None:
        found = resolve_anchor(build_review_source("\n".join(changed)), anchor).text_range
        return found[0] if found else None

    assert find_start(lines) == anchor.start
    assert find_start([*lines[:3], "| 헹굼 | 5회 |", *lines[4:]]) == anchor.start  # 다른 줄을 같은 길이로 고쳤다
    assert find_start([*lines[:3], "| 세척 | 3회 |", *lines[3:]]) is None  # 줄이 끼어 어느 줄이었는지 알 수 없다


@pytest.mark.parametrize("seed", range(3))
def test_an_edited_quote_never_moves_to_another_place(seed: int) -> None:
    """같은 글이 흔한 표 · 문단에서 고른 글을 고친 뒤 — 다른 곳의 똑같은 글에 붙으면 안 된다."""
    rng = random.Random(seed)
    values = ["3회", "30분", "±0.5%", "정제수", "N/A", "작업자가 서명한다.", "정제수로 3회 세척한 뒤 건조한다."]
    rows = "".join("| " + " | ".join(rng.choice(values) for _ in range(4)) + " |\n" for _ in range(12))
    source = "{#b-t001}\n| 가 | 나 | 다 | 라 |\n|---|---|---|---|\n" + rows + "\n" + " ".join(rng.choice(values) for _ in range(12)) + " {#b-p001}\n"
    review = build_review_source(source)

    for block_id in ("b-t001", "b-p001"):
        block = review.get_block(block_id)
        assert block is not None
        for found in re.finditer(r"[^\t\n]+" if block_id == "b-t001" else r"\S+", block.text):
            anchor = build_anchor(block, *found.span())
            edited = apply_edits(source, [TextEdit(*block.find_edit_range(*found.span()), "바꾼 글")])
            assert find_again(anchor, edited) == "text_changed", (found, anchor)


# ── 제안 넣기

SUGGESTIONS = [
    pytest.param("칭량은 ±0.5% 이내로 한다. {#b-p001}", "±0.5%", "±0.3%", "칭량은 ±0.3% 이내로 한다. {#b-p001}", id="paragraph"),
    pytest.param("칭량은 **±0.5%** 이내로 한다. {#b-p001}", "±0.5%", "±0.3%", "칭량은 **±0.3%** 이내로 한다. {#b-p001}", id="inside bold"),
    pytest.param("**칭량**은 ±0.5% [기준](b)b로 :icon[x] 한다. {#b-p001}", "칭량은 ±0.5% 기준b로  한다.", "칭량은 ±0.3% 기준c로  정한다.", "**칭량**은 ±0.3% [기준](b)c로 :icon[x] 정한다. {#b-p001}", id="only the changed words of a sentence with markup"),
    pytest.param("**칭량**은 한다. {#b-p001}", "칭량은", "무게를", "markup", id="a change across the end of bold"),
    pytest.param("앞 :icon[x] 뒤 {#b-p001}", "앞  뒤", "앞뒤", "markup", id="a change across an icon"),
    pytest.param("**주의** 확인 {#b-p001}", "확인", "꼭 확인", "**주의** 꼭 확인 {#b-p001}", id="insert before the quote stays outside bold"),
    pytest.param("**주의** 확인 {#b-p001}", "주의", "주의사항", "**주의사항** 확인 {#b-p001}", id="insert at the end of bold"),
    pytest.param("**30분**에 확인 {#b-p001}", "30분", "30분(이내)", "**30분**(이내)에 확인 {#b-p001}", id="bold cannot end with the bracket so it goes outside"),
    pytest.param("3회**세척** 확인 {#b-p001}", "세척", "(꼭)세척", "3회(꼭)**세척** 확인 {#b-p001}", id="bold cannot start with the bracket so it goes outside"),
    pytest.param("**정제수**로 확인 {#b-p001}", "정제수로", "정제수 로", "**정제수** 로 확인 {#b-p001}", id="a space at the end of bold"),
    pytest.param("**기준(상한)** 은 (**±0.5%**) 이다. {#b-p001}", "기준(상한) 은", "기준(상한)은", "markup", id="bold that would pair with the next bold"),
    pytest.param("*A* 와 *B* 를 {#b-p001}", "A 와", "A와", "*A*와 *B* 를 {#b-p001}", id="italics that still close"),
    pytest.param("3 * 4 는 12다 {#b-p001}", "4", "4*", "3 * 4* 는 12다 {#b-p001}", id="a star with no partner"),
    pytest.param("<https://ex.com/1> 참고 {#b-p001}", "ex.com/1", "ex.com/2", "<https://ex.com/2> 참고 {#b-p001}", id="a bare address changes with its text"),
    pytest.param("<https://ex.com/1> 참고 {#b-p001}", "p", "", "markup", id="a bare address that would stop working"),
    pytest.param("[r] 참고 {#b-p001}\n\n[r]: https://ex.com/r\n\n[s]: https://ex.com/s", "r", "s", "markup", id="a label that points to another address"),
    pytest.param("[a](b)b {#b-p001}", "a", "가", "[가](b)b {#b-p001}", id="link label"),
    pytest.param("[a](b)b {#b-p001}", "ab", "ac", "[a](b)c {#b-p001}", id="text after a link"),
    pytest.param("1. **1** kg {#b-p001}", "1 kg", "2 kg", "1. **2** kg {#b-p001}", id="list item"),
    pytest.param("- 첫 줄\n  둘째 줄 {#b-p001}", "첫 줄 둘째 줄", "첫 줄, 셋째 줄", "- 첫 줄,\n  셋째 줄 {#b-p001}", id="two lines in a list item"),
    pytest.param("> 첫 줄\n> 둘째 줄 {#b-p001}", "줄 둘째", "줄둘째", "> 첫 줄둘째 줄 {#b-p001}", id="remove a line break in a quote"),
    pytest.param("1. 단계 {#b-s001}\n\n   ::: why\n   예열이 필요하다. {#b-p001}\n   :::", "예열이", "예열과 안정이", "1. 단계 {#b-s001}\n\n   ::: why\n   예열과 안정이 필요하다. {#b-p001}\n   :::", id="why box"),
    pytest.param("::: note\n참고 글 {#b-p001}\n:::", "글", "문서", "::: note\n참고 문서 {#b-p001}\n:::", id="note box"),
    pytest.param("## 원료 칭량 {#b-p001}", "원료 칭량", "원료 계량", "## 원료 계량 {#b-p001}", id="heading"),
    pytest.param("## 원료 칭량 {#b-p001} ##", "칭량", "계량", "## 원료 계량 {#b-p001} ##", id="heading with a closing sequence"),
    pytest.param("원료 칭량 {#b-p001}\n=====", "칭량", "계량", "원료 계량 {#b-p001}\n=====", id="setext heading"),
    pytest.param("![저울 사진](asset:a-abcd1234) {#b-p001}", "사진", "그림", "![저울 그림](asset:a-abcd1234) {#b-p001}", id="figure caption"),
    pytest.param("{#b-p001}\n```mermaid\nA --> B\n```", "B", "C", "{#b-p001}\n```mermaid\nA --> C\n```", id="fence"),
    pytest.param("{#b-p001}\n```mermaid\nA --> B\n```", "B", "C\nC --> D", "markup", id="a new line in a fence"),
    pytest.param("\\[별첨 1\\] 참조 A&amp;B {#b-p001}", "[별첨 1] 참조 A&B", "[별첨 2] 참조 A&B", "\\[별첨 2\\] 참조 A&amp;B {#b-p001}", id="between escapes"),
    pytest.param("\\[별첨 1\\] 참조 A&amp;B {#b-p001}", "참조 A&B", "참조 A와 B", "\\[별첨 1\\] 참조 A와 B {#b-p001}", id="an entity is replaced as a whole"),
    pytest.param("첫 줄 {#b-p001}", "줄", "줄\n둘째 줄", "markup", id="a new line in a paragraph"),
    pytest.param("첫 줄\n둘째 줄\n셋째 줄 {#b-p001}", "둘째 줄", "---", "첫 줄\n\\---\n셋째 줄 {#b-p001}", id="a dash line under a paragraph line"),
    pytest.param("- 첫 줄\n  둘째 줄 {#b-p001}", "둘째", "2. 두", "- 첫 줄\n  2. 두 줄 {#b-p001}", id="a number that cannot start a list inside a paragraph"),
    pytest.param("첫 줄  \n둘째 줄 {#b-p001}", "줄\n둘째", "줄둘째", "첫 줄둘째 줄 {#b-p001}", id="remove a hard break"),
    pytest.param("😀 확인 👩‍🔬 칭량 {#b-p001}", "확인 👩‍🔬 칭량", "점검 👩‍🔬 계량", "😀 점검 👩‍🔬 계량 {#b-p001}", id="emoji"),
]
TABLE = "{#b-p001}\n| 구분 || 비고 |\n|---|---|---|\n| **세척** | 정제수로<br>3회 | A \\| B |\n| ^^ | 건조 | 끝 |"
TABLE_SUGGESTIONS = [
    pytest.param("3회", "5회", "정제수로<br>5회", id="after a line break in a cell"),
    pytest.param("정제수로", "정제수로\n충분히", "정제수로<br>충분히<br>3회", id="a new line becomes br"),
    pytest.param("3회\tA | B\n건조", "5회\tA | C\n건조", "정제수로<br>5회 | A \\| C ", id="cells on both sides of a border"),
    pytest.param("건조", "건조 | 냉각", "| 건조 \\| 냉각 |", id="a pipe is escaped"),
    pytest.param("끝", "", "| 건조 |  |", id="an emptied cell keeps its place"),
    pytest.param("끝", "^^", "| 건조 | \\^\\^ |", id="merge marker as text"),
    pytest.param("3회\tA | B", "3회", "markup", id="a removed border"),
    pytest.param("세척\t정제수로", "세척정제수로", "markup", id="joined cells"),
]


@pytest.mark.parametrize(("source", "quote", "suggestion", "expected"), SUGGESTIONS)
def test_suggestions_change_only_the_changed_words(source: str, quote: str, suggestion: str, expected: str) -> None:
    check_suggestion(source, quote, suggestion, expected)


@pytest.mark.parametrize(("quote", "suggestion", "expected"), TABLE_SUGGESTIONS)
def test_suggestions_in_table_cells(quote: str, suggestion: str, expected: str) -> None:
    change = check_suggestion(TABLE, quote, suggestion, None if expected != "markup" else expected)
    if change is not None:
        assert expected in change.review.parsed.source


def check_suggestion(source: str, quote: str, suggestion: str, expected: str | None, *, nth: int = 0) -> SourceChange | None:
    """받으면 expected 원문이 되고(또는 못 넣는 까닭이고), 취소하면 처음 원문으로 돌아온다."""
    source = f"앞 문단 {{#b-p000}}\n\n{source}{NEXT}"
    review = build_review_source(source)
    anchor = pick(review, quote, nth=nth)
    block, resolved = review.get_block("b-p001"), resolve_anchor(review, anchor)
    change = apply_suggestion(review, anchor, suggestion)
    if isinstance(change, str):
        assert change == expected
        return None
    after = change.review.get_block("b-p001")
    assert block is not None and after is not None and change.applied is not None and resolved.text_range is not None
    assert expected is None or change.review.parsed.source == f"앞 문단 {{#b-p000}}\n\n{expected}{NEXT}"
    assert apply_edits(source, change.edits) == change.review.parsed.source
    assert after.text == block.text[: resolved.text_range[0]] + suggestion + block.text[resolved.text_range[1] :]
    assert build_suggestion_edits(resolved, suggestion) is not None
    utf16 = [{"start": edit.start, "end": edit.end, "text": edit.text} for edit in to_utf16_edits(source, change.edits)]
    assert apply_utf16_edits(source, utf16) == change.review.parsed.source  # API가 내는 고침도 같은 글을 만든다
    accepted = build_review_source(change.review.parsed.source)
    back = revert_suggestion(accepted, change.applied)
    assert can_revert(accepted, change.applied) and back is not None and back.review.parsed.source == source
    return change


@pytest.mark.parametrize(
    ("suggestion", "written"),
    [
        ("**굵게**", "\\*\\*굵게\\*\\*"),
        ("1. 항목", "1\\. 항목"),
        ("# 제목", "\\# 제목"),
        ("> 인용", "\\> 인용"),
        ("- 항목", "\\- 항목"),
        ("---", "---"),  # 표지가 같은 줄에 붙어 가로줄이 되지 않는다
        ("::: note", "\\::: note"),
        ("[x](y)", "\\[x\\](y)"),
        ("칭량. 1. 항목", "칭량. 1. 항목"),
        ("`코드`", "\\`코드\\`"),
        ("{#b-abcd}", "{\\#b-abcd}"),
        ("<b>굵게</b>", "\\<b>굵게\\</b>"),
        ("&amp;", "\\&amp;"),
        ("```", "\\`\\`\\`"),
        ("a\\*b", "a\\\\\\*b"),
        ("SOP_QA_001", "SOP_QA_001"),  # 마크다운으로 읽히지 않으면 그대로 넣는다
        ("50 % < 60 %", "50 % < 60 %"),
        (":icon[x]", None),  # 방언은 이스케이프한 아이콘도 아이콘으로 읽는다 — 글로 넣을 길이 없다
    ],
)
def test_markdown_in_a_suggestion_stays_text(suggestion: str, written: str | None) -> None:
    source = "앞 문단 {#b-p000}\n\n칭량한다. {#b-p001}" + NEXT
    review = build_review_source(source)

    change = apply_suggestion(review, pick(review, "칭량한다."), suggestion)

    if written is None:
        assert change == "markup"
        return
    assert isinstance(change, SourceChange)
    assert change.review.parsed.source == source.replace("칭량한다.", written)
    assert change.review.get_block("b-p001").text == suggestion
    for block_id in ("b-p000", "b-p002", "b-t002"):
        assert change.review.get_block(block_id).text == review.get_block(block_id).text


@pytest.mark.parametrize(
    ("source", "quote", "suggestion", "expected"),
    [
        pytest.param("가 한다. 나 한다. {#b-p001}", "나 한다.", "", "가 한다. {#b-p001}", id="last sentence"),
        pytest.param("가 한다. 나 한다. {#b-p001}", "가 한다.", "", "나 한다. {#b-p001}", id="first sentence"),
        pytest.param("매우 꼭 중요하다. {#b-p001}", "꼭", "", "매우 중요하다. {#b-p001}", id="a word between spaces"),
        pytest.param("가, 나, 다 {#b-p001}", "나, ", "", "가, 다 {#b-p001}", id="a word with its own space"),
        pytest.param("첫 줄\n둘째 줄 {#b-p001}", "둘째 줄", "", "첫 줄 {#b-p001}", id="last line"),
        pytest.param("첫 줄\n둘째 줄 {#b-p001}", "첫 줄", "", "둘째 줄 {#b-p001}", id="first line"),
        pytest.param("- 가 나\n  다 라 {#b-p001}", "나", "", "- 가\n  다 라 {#b-p001}", id="last word of a line"),
        pytest.param("- 가 나\n  다 라 {#b-p001}", "다", "", "- 가 나\n  라 {#b-p001}", id="first word of a line"),
        pytest.param("- 가 나\n  다 라 {#b-p001}", "나", "너 ", "- 가 너\n  다 라 {#b-p001}", id="a stray space at the end of a line"),
        pytest.param("가 :icon[x] 나 {#b-p001}", "나", "", "가 :icon[x] {#b-p001}", id="the space before an icon stays"),
        pytest.param("칭량한다. {#b-p001}", "칭량한다.", "계량한다. \n", "계량한다. {#b-p001}", id="stray spaces after the suggestion at the end of a block"),
        pytest.param("칭량한다. {#b-p001}", "칭량한다.", "", "markup", id="the whole paragraph"),
    ],
)
def test_spaces_at_the_edges_follow_the_text(source: str, quote: str, suggestion: str, expected: str) -> None:
    review = build_review_source(source + NEXT)

    change = apply_suggestion(review, pick(review, quote), suggestion)

    if isinstance(change, str):
        assert change == expected
        return
    assert change.review.parsed.source == expected + NEXT and change.applied is not None
    back = revert_suggestion(change.review, change.applied)
    assert back is not None and back.review.parsed.source == source + NEXT


@pytest.mark.parametrize(
    ("source", "quote", "suggestion", "expected"),
    [
        pytest.param(TABLE, "세척\t정제수로\n3회\tA | B", "건조 정제수로 5회 A | C", TABLE.replace("세척", "건조").replace("3회", "5회").replace("B |", "C |"), id="cells"),
        pytest.param(TABLE, "세척\t정제수로", "세척", "markup", id="a cell that went away"),
        pytest.param("첫 줄  \n둘째 줄 {#b-p001}", "첫 줄\n둘째 줄", "앞 줄 둘째 글", "앞 줄  \n둘째 글 {#b-p001}", id="hard break"),
        pytest.param("{#b-p001}\n```mermaid\nA --> B\n  B --> C\n```", "A --> B\n  B --> C", "A --> B   B --> D", "{#b-p001}\n```mermaid\nA --> B\n  B --> D\n```", id="fence lines"),
    ],
)
def test_a_one_line_suggestion_keeps_cell_borders_and_line_breaks(source: str, quote: str, suggestion: str, expected: str) -> None:
    review = build_review_source(source + NEXT)  # 화면의 제안 칸은 한 줄이라 고른 글의 칸 사이 · 줄바꿈이 빈칸이 되어 온다

    change = apply_suggestion(review, pick(review, quote), suggestion)

    assert (change if isinstance(change, str) else change.review.parsed.source) == (expected if expected == "markup" else expected + NEXT)


def test_a_suggestion_never_spreads_the_formatting_around_it() -> None:
    """넣은 별표가 멀리 있던 별표와 짝을 지으면 글은 맞아도 사이가 기울임이 된다 — 이스케이프해 넣는다."""
    source = "앞 문단 {#b-p000}\n\n가*나 다라 마 {#b-p001}\n"
    review = build_review_source(source)

    change = apply_suggestion(review, pick(review, "다라"), "다*라")

    assert isinstance(change, SourceChange) and change.review.parsed.source == source.replace("다라", "다\\*라")
    before, after = review.get_block("b-p001"), change.review.get_block("b-p001")
    assert before is not None and after is not None and set(before.marks) == set(after.marks) == {()}


def test_far_apart_changes_of_a_long_text_keep_the_bold_between_them() -> None:
    words = [f"낱말{number}" for number in range(400)]
    text = " ".join(words)
    source = text.replace("낱말200", "**낱말200**")
    review = build_review_source(f"{source} {{#b-p001}}\n")

    change = apply_suggestion(review, pick(review, text), text.replace("낱말3 ", "바꾼3 ").replace("낱말397", "바꾼397") + " " + "덧붙인 글 " * 500 + "끝")

    assert isinstance(change, SourceChange) and "**낱말200**" in change.review.parsed.source  # 낱말 수의 곱(56만)이 아니라 같은 낱말의 짝(4백)만 견준다


def test_a_stale_suggestion_is_not_applied() -> None:
    source = "하루 3회 세척하고 주 3회 점검한다. {#b-p001}\n"
    anchor = pick(build_review_source(source), "3회")

    assert apply_suggestion(build_review_source(source.replace("3회", "4회", 1)), anchor, "5회") == "stale"
    assert apply_suggestion(build_review_source(source.replace("b-p001", "b-new1")), anchor, "5회") == "stale"
    assert apply_suggestion(build_review_source(source), Anchor(), "5회") == "stale"


# ── 받기 취소


def accept(source: str, quote: str, suggestion: str) -> SourceChange:
    review = build_review_source(source)
    change = apply_suggestion(review, pick(review, quote), suggestion)
    assert isinstance(change, SourceChange) and change.applied is not None
    return change


def test_revert_waits_for_the_same_source() -> None:
    source = "정제수로 **3회** 세척하고 5분 동안 건조한다. {#b-p001}\n"
    change = accept(source, "3회 세척하고", "5회 세척하고")
    accepted = change.review.parsed.source
    applied = change.applied
    assert applied is not None and (applied.replaced, applied.source_before, applied.source_after) == ("3회 세척하고", "**3회** 세척하고", "**5회** 세척하고")

    def revert(text: str) -> str | None:
        review = build_review_source(text)
        back = revert_suggestion(review, applied)
        assert can_revert(review, applied) is (back is not None)
        return None if back is None else back.review.parsed.source

    assert revert(accepted) == source
    assert revert(accepted.replace("5분", "10분")) == source.replace("5분", "10분")  # 다른 곳을 고친 것은 그대로 둔다
    assert revert("새 문단 {#b-p009}\n\n- " + accepted) == "새 문단 {#b-p009}\n\n- " + source
    assert revert(accepted.replace("5회", "6회")) is None
    assert revert(accepted.replace("**5회**", "5회")) is None  # 글은 같아도 원문이 바뀌었다
    assert revert(accepted.replace("b-p001", "b-new1")) is None


@pytest.mark.parametrize("wrap", ["{}", "- 글 {{#b-p009}}\n\n  {}", "> {}"], ids=["alone", "list", "quote"])
def test_a_comment_on_a_table_outlives_new_widths(wrap: str) -> None:
    """구분 줄은 글이 아니다(S28) — 열 사이를 끌어도 의견은 제 글에 있고, 머리와 몸에 걸친 글을 받은 것도 취소할 수 있다. 취소는 글만 되돌리고 새 폭은 둔다."""
    lead = {"{}": "", "> {}": "> "}.get(wrap, "  ")
    source = wrap.format(f"\n{lead}".join(["{#b-p001}", "| 단계 | 횟수 |", "|---|---|", "| 세척 | 3회 |", "| 건조 | 3회 |"])) + "\n"
    typed = source.replace("|---|---|", "| :--------- | ---- |")
    anchor = pick(build_review_source(source), "3회", nth=1)

    found = resolve_anchor(build_review_source(typed), anchor)

    assert found.state == "ok" and found.text_range == resolve_anchor(build_review_source(source), anchor).text_range
    assert found.source_range is not None and typed[slice(*found.source_range)] == "3회" and typed[: found.source_range[0]].endswith("건조 | ")
    change = accept(source, "횟수\n세척\t3회", "횟수\n세척\t5회")
    assert change.applied is not None and "|---|---|" in change.applied.source_after
    dragged = build_review_source(change.review.parsed.source.replace("|---|---|", "| :--------- | ---- |"))
    back = revert_suggestion(dragged, change.applied)
    assert can_revert(dragged, change.applied) and back is not None and back.review.parsed.source == typed
    assert not can_revert(build_review_source(dragged.parsed.source.replace("세척", "헹굼")), change.applied)


def test_revert_of_a_deletion_needs_the_context_on_both_sides() -> None:
    source = "정제수로 충분히 세척하고 건조한다. {#b-p001}\n"
    change = accept(source, "충분히", "")
    accepted = change.review.parsed.source
    assert accepted == "정제수로 세척하고 건조한다. {#b-p001}\n" and change.applied is not None
    assert (change.applied.anchor.quote, change.applied.replaced) == ("", " 충분히")
    assert resolve_anchor(change.review, change.applied.anchor).state == "ok"

    back = revert_suggestion(build_review_source(accepted), change.applied)
    assert back is not None and back.review.parsed.source == source
    assert revert_suggestion(build_review_source(accepted.replace("건조", "보관")), change.applied) is None  # 32자 안의 문맥이 바뀌었다
    twice = "세척하고 정제수로 세척하고 정제수로 " * 4
    repeated = accept(f"첫 {twice}꼭 {twice}{{#b-p001}}\n", "꼭 ", "")
    assert repeated.applied is not None and revert_suggestion(repeated.review, repeated.applied) is not None  # 블록이 그대로면 처음 자리다
    longer = build_review_source(repeated.review.parsed.source.replace("첫", "첫째"))
    assert revert_suggestion(longer, repeated.applied) is None  # 앞뒤 문맥이 맞닿은 곳이 여럿이다


# ── 흐름도의 상자 · 화살표 글

FLOW = """{#b-p001}
```mermaid
flowchart TD
    %% grid n1:1,1 n2:2,1 n3:3,1 n4:4,1 n5:4,2
    %% 2026년 개정
    n1(["시작"])
    n2["온도 25℃ (±2℃)<br>확인"]
    n3{"기준에 적합한가?"}
    n4["확인"]
    n5["확인"]
    n1 --> n2
    n2 --> n3
    n3 -->|"예"| n4
    n3 -->|"아니오"| n5
```"""
HAND = """{#b-p001}
```mermaid
graph TB
    A[칭량 & 확인] --> B
    C["a<1 &deg; #8451;"] -- 바로 적은 글 --> D{판단}
    A & D -->|"나눠 쓴 글"| C
    D -->|이어서| E["`md`"]
```"""


@pytest.mark.parametrize(
    ("quote", "suggestion", "old", "new"),
    [
        pytest.param("시작", "준비", '(["시작"])', '(["준비"])', id="a whole box"),
        pytest.param("기준에 적합한가?", "모든 기준에 적합한가?", '{"기준에', '{"모든 기준에', id="only the added word"),
        pytest.param("25℃", "30℃", "25℃", "30℃", id="a word in a box"),
        pytest.param("예", "예 (재확인)", '|"예"|', '|"예 (재확인)"|', id="an arrow text, brackets are fine in quotes"),
        pytest.param("℃ (±2℃)\n확", "℃ (±3℃)\n재확", "(±2℃)<br>확인", "(±3℃)<br>재확인", id="across a line break"),
        pytest.param("시작", "시작\n준비", '"시작"', '"시작<br>준비"', id="a new line in a box"),
        pytest.param("시작", '"가" #3; <b> &lt; \\n A|B --> ; %%{', '"시작"', '"#quot;가#quot; #35;3; #lt;b> #amp;lt; #92;n A|B --> ; #37;%{"', id="signs Mermaid reads as something else"),
        pytest.param("시작", "`시작", '"시작"', '"#96;시작"', id="a backquote at the head"),
        pytest.param("시작", "시작 😀 👩‍🔬", '"시작"', '"시작 😀 👩‍🔬"', id="emoji"),
        pytest.param("기준에 적합한가?", "", '{"기준에 적합한가?"}', '{" "}', id="an emptied box keeps a space"),
        pytest.param("기준에 ", "", '"기준에 적합한가?"', '"적합한가?"', id="a deleted word"),
    ],
)
def test_a_flowchart_suggestion_changes_only_that_text(quote: str, suggestion: str, old: str, new: str) -> None:
    change = check_suggestion(FLOW, quote, suggestion, FLOW.replace(old, new, 1))
    assert change is not None and read_shape(change.review) == read_shape(build_review_source(FLOW))


def test_a_one_line_suggestion_keeps_the_line_break_of_a_box() -> None:
    review = build_review_source(FLOW)  # 상자를 누르면 줄바꿈까지 골라지는데 제안 칸은 한 줄이다

    change = apply_suggestion(review, pick(review, "온도 25℃ (±2℃)\n확인"), "온도 30℃ (±2℃) 확인")

    assert isinstance(change, SourceChange) and change.review.parsed.source == FLOW.replace("25℃", "30℃")


def read_chart(review: ReviewSource) -> Flowchart:
    """흐름도의 그래프 — 다 읽히는 것만. 쓰는 꼴(늘 따옴표)이면 Mermaid 공식 문법의 렉서로도 같은 상자 · 글 · 화살표로 읽힌다."""
    fence = next(token for token in review.parsed.tokens if token.type == "fence")
    chart, issues = read_flowchart(fence.content)
    assert chart is not None and issues == []
    _, boxes, arrows, _ = read_officially(fence.content)
    assert boxes == {box.id: (box.kind, box.text) for box in chart.boxes} and arrows == [(arrow.source, arrow.target, arrow.text) for arrow in chart.arrows], fence.content
    return chart


def read_shape(review: ReviewSource) -> tuple[object, ...]:
    """글 말고 흐름도에 든 것 모두."""
    chart = read_chart(review)
    boxes, arrows = [(box.id, box.kind) for box in chart.boxes], [(arrow.source, arrow.target) for arrow in chart.arrows]
    return chart.direction, boxes, arrows, dict(chart.cells), chart.comments


@pytest.mark.parametrize(("nth", "box"), [(0, "n2"), (1, "n4"), (2, "n5")])
def test_a_suggestion_on_one_of_the_same_texts_goes_to_that_box(nth: int, box: str) -> None:
    change = check_suggestion(FLOW, "확인", "점검", None, nth=nth)
    assert change is not None
    before, after = read_chart(build_review_source(FLOW)), read_chart(change.review)

    assert [new.id for old, new in zip(before.boxes, after.boxes, strict=True) if old.text != new.text] == [box]


@pytest.mark.parametrize(
    ("quote", "suggestion", "expected"),
    [
        pytest.param("칭량", "계량", HAND.replace("칭량", "계량"), id="a word of a text without quotes"),
        pytest.param("확인", "확인 (2회)", "markup", id="brackets would close a box without quotes"),
        pytest.param("바로 적은 글", "바로 [적은] 글", HAND.replace("바로 적은", "바로 [적은]"), id="but not a text inside the arrow"),
        pytest.param("바로 적은 글", "바로 적은 No", HAND.replace("적은 글 -->", "적은 No -->"), id="which may end in an o before a blank"),
        pytest.param("확인", "확인|점검", "markup", id="a pipe"),
        pytest.param("칭량", "/ 칭량", "markup", id="a slash would open another shape"),
        pytest.param("칭량", "\\칭량", "markup", id="and a backslash"),
        pytest.param("칭량", "~~~ 칭량", "markup", id="three tildes are a link"),
        pytest.param("이어서", "~~~", "markup", id="in an arrow text too"),
        pytest.param("칭량", "칭량 / ~~~", HAND.replace("칭량", "칭량 / ~~~"), id="but not after another word"),
        pytest.param("확인", '"확인"', HAND.replace("& 확인]", "& #quot;확인#quot;]"), id="quotes have their own code"),
        pytest.param("칭량 & 확인", "", "markup", id="a box without quotes cannot be emptied"),
        pytest.param("바로 적은 글", "바로 적은--글", "markup", id="a dash pair ends an inline arrow text"),
        pytest.param("B", "나", "markup", id="a box that has only its id"),
        pytest.param("나눠 쓴 글", "다른 글", "markup", id="a text shared by two arrows"),
        pytest.param("이어서", "", "markup", id="an emptied arrow text would leave the drawing"),
        pytest.param("1", "b", "markup", id="the sign before the quote would open a tag"),
        pytest.param("<1", "<b", HAND.replace("a<1", "a#lt;b"), id="and is written as a code when it is in the quote"),
        pytest.param("a", "b", HAND.replace("a<1", "b<1"), id="hand-written codes beside the change stay"),
        pytest.param("° ℃", "℃", HAND.replace("&deg; #8451;", "#8451;"), id="a code goes as a whole"),
        pytest.param("`md`", "md", HAND.replace("`md`", "md"), id="a text Mermaid reads differently can be mended"),
        pytest.param("md", "가" * 499, "markup", id="a text over the limit"),
    ],
)
def test_suggestions_on_a_flowchart_written_by_hand(quote: str, suggestion: str, expected: str) -> None:
    check_suggestion(HAND, quote, suggestion, expected)


def test_a_box_beside_lines_that_are_not_read_still_takes_a_suggestion() -> None:
    """부분 집합 밖의 줄(묶음 · 점선 · 색)은 검사가 막지만 나머지는 그려져 있다 — 그 상자의 글은 고칠 수 있고, 읽지 못한 줄은 그대로 남는다."""
    source = FLOW.replace("    n1 --> n2\n", "    subgraph 묶음\n    n1 -.-> n2\n    end\n    style n1 fill:#fff\n")

    check_suggestion(source, "시작", "준비", source.replace("시작", "준비"))
    check_suggestion(source, "아니오", "아니오 (격리)", source.replace("아니오", "아니오 (격리)"))
    check_suggestion(source, "시작", "<시작>", source.replace("시작", "<시작>"))  # 한글 앞의 "<"는 태그가 아니다


def test_a_suggestion_that_cannot_go_into_a_flowchart_is_known_before_it_is_taken() -> None:
    review = build_review_source(HAND)
    refused = [("확인", "확인 (2회)"), ("B", "나"), ("B", "B2"), ("나눠 쓴 글", "다른 글"), ("이어서", ""), ("md", "가" * 499), ("1", "b"), (" 확인", "lt;")]

    for quote, suggestion in (*refused, ("칭량", "/칭량"), ("칭량", "\\칭량"), ("칭량", "~~~칭량"), ("이어서", "~~~이어서")):
        assert build_suggestion_edits(resolve_anchor(review, pick(review, quote)), suggestion) is None, (quote, suggestion)


def test_a_code_that_mermaid_would_break_is_not_taken_into_the_line() -> None:
    """"style"이 든 줄의 "가:"나"" — 진짜 Mermaid는 마지막 코드의 ";"를 뗀다. 고른 글 안이면 콜론까지 코드로 적고, 콜론이 고른 글 밖이면 넣지 않는다."""
    source = FLOW.replace("시작", "style 가:나")

    check_suggestion(source, "가:나", '가:"나"', source.replace("가:나", "가#58;#quot;나#quot;"))
    check_suggestion(source, "나", '"나"', "markup")
    check_suggestion(FLOW.replace("n4", "style4").replace("확인", "가:나"), "가:나", '가:"나"', "markup", nth=1)  # 낱말이 상자 id에 있다


@pytest.mark.parametrize("seed", range(3))
def test_random_flowcharts_take_and_return_suggestions(seed: int) -> None:
    """아무 글이나 아무 제안으로, 여러 번 받았다 취소해도 처음 원문이다 — 받으면 그 글만 바뀌고 모양은 그대로다."""
    rng = random.Random(seed)
    words = ["확인", " ", "", "\n", "(", '"', "#3;", "<b>", "&lt;", "|", "-->", "😀", "℃", "\\n", "`", "direction TB", "%%{", "예", "\t", "\N{NO-BREAK SPACE}", "style", ":", "~~~", "/"]
    accepted = refused = 0
    for _ in range(50):
        source = build_flowchart_source(rng)
        review = build_review_source(source)
        block = next(block for marked in review.parsed.blocks if (block := review.get_block(str(marked.id))) is not None and block.labels)
        for part in rng.sample(block.parts, min(len(block.parts), 3)):
            if part.start == part.end:
                continue
            start = rng.randrange(part.start, part.end)
            end = rng.randint(start + 1, part.end)
            suggestion, anchor = "".join(rng.choices(words, k=rng.randint(0, 4))), build_anchor(block, start, end)
            is_offered = build_suggestion_edits(resolve_anchor(review, anchor), suggestion) is not None
            for _ in range(2):
                change = apply_suggestion(review, anchor, suggestion)
                assert is_offered is isinstance(change, SourceChange)  # 받기 단추가 켜져 있으면 받아진다
                if isinstance(change, str):  # 다 지운 화살표 글, 고른 글 밖의 빈칸 · "<" · "&"가 새 글과 붙어 달리 읽히는 드문 것
                    assert change == "markup"
                    refused += 1
                    break
                accepted += 1
                assert change.applied is not None and read_shape(change.review) == read_shape(review)
                after = change.review.get_block(block.id)
                assert after is not None and [label.text for label in after.labels if label.name != part.name] == [label.text for label in block.labels if label.name != part.name]
                back = revert_suggestion(change.review, change.applied)
                assert back is not None and back.review.parsed.source == source, source
    assert accepted > 100 and refused * 10 < accepted


def test_a_box_comment_follows_its_box_when_the_drawing_is_rearranged() -> None:
    anchor = pick(build_review_source(FLOW), "확인", nth=2)
    moved = FLOW.replace("n5:4,2", "n5:2,2").replace('    n4["확인"]\n    n5["확인"]\n', '    n5["확인"]\n    n6["확인"]\n    n4["확인"]\n').replace("TD", "LR")

    assert find_box(moved, anchor) == "n5"
    assert find_box(f"1. 단계 {{#b-p009}}\n\n   {FLOW.replace(chr(10), chr(10) + '   ')}\n", anchor) == "n5"  # 목록 안으로 옮겼다


def find_box(source: str, anchor: Anchor) -> str | None:
    """닻이 가리키는 상자 · 화살표의 이름 — 못 찾으면 까닭."""
    resolved = resolve_anchor(build_review_source(source), anchor)
    if resolved.block is None or resolved.text_range is None:
        return resolved.reason
    part = resolved.block.find_part(*resolved.text_range)
    return part.name if part is not None else None


@pytest.mark.parametrize(
    "changed",
    [
        pytest.param(FLOW.replace('n5["확인"]', 'n5["점검"]'), id="its text was changed"),
        pytest.param(FLOW.replace('    n5["확인"]\n', "").replace('    n3 -->|"아니오"| n5\n', "").replace(" n5:4,2", ""), id="the box was deleted"),
        pytest.param(FLOW.replace("n5", "n6"), id="the box got another id"),
        pytest.param(FLOW.replace('n5["확인"]', 'n5["미확인"]'), id="its text grew into another word"),
        pytest.param(FLOW.replace("flowchart TD", "flowchat TD"), id="the drawing became its source"),
    ],
)
def test_a_box_comment_goes_stale_instead_of_moving_to_the_same_text(changed: str) -> None:
    anchor = pick(build_review_source(FLOW), "확인", nth=2)

    assert find_box(changed, anchor) == "text_changed"  # n2 · n4에도 "확인"이 있다
    assert apply_suggestion(build_review_source(changed), anchor, "점검") == "stale"


def test_a_comment_on_the_source_text_does_not_move_into_the_drawing() -> None:
    literal = FLOW.replace("flowchart TD", "flowchat TD")
    anchor = pick(build_review_source(literal), "시작")

    assert find_again(anchor, literal) is not None and resolve_anchor(build_review_source(literal), anchor).state == "ok"
    assert find_box(FLOW, anchor) == "text_changed"


@pytest.mark.parametrize("indent", ["", "   "], ids=["alone", "in a list item"])
def test_a_suggestion_can_turn_the_source_text_into_a_drawing(indent: str) -> None:
    """그리지 못한 흐름도에는 원문이 보인다 — 오타를 고친 제안을 받으면 보이는 글이 통째로 달라지지만 원문에서 바뀐 것은 그 낱말뿐이다."""
    drawn = "1. 단계 {#b-s001}\n\n" + "\n".join(indent + line for line in FLOW.split("\n")) + NEXT
    source = drawn.replace("flowchart TD", "flowchat TD")
    review = build_review_source(source)
    typo, beside = pick(review, "flowchat"), pick(review, "시작")

    assert build_suggestion_edits(resolve_anchor(review, typo), "flowchart") is not None
    change = apply_suggestion(review, typo, "flowchart")
    assert isinstance(change, SourceChange) and change.applied is not None and change.review.parsed.source == drawn
    carried = carry_anchor(review, change, beside).anchor
    assert [resolve_anchor(change.review, anchor).state for anchor in (change.applied.anchor, carried)] == ["stale", "stale"]  # 그림의 글이 아니다

    boxed = apply_suggestion(change.review, pick(change.review, "아니오"), "아니오 (격리)")  # 그림이 된 뒤 상자의 제안도 받았다
    assert isinstance(boxed, SourceChange) and can_revert(boxed.review, change.applied)
    back = revert_suggestion(boxed.review, change.applied)
    assert back is not None and back.review.parsed.source == source.replace("아니오", "아니오 (격리)")
    assert find_box(back.review.parsed.source, carry_anchor(boxed.review, back, carried).anchor) is None  # 다시 원문에서 찾는다
    assert back.block.text[slice(*back.target[:2])] != "flowchat" and back.block.text.startswith("flowchat TD")


def test_a_comment_on_an_arrow_text_stays_on_that_arrow() -> None:
    source = FLOW.removesuffix("```") + '    n4 -->|"예"| n1\n    n5 -->|"아니오"| n1\n    n3 -->|"아니오"| n4\n```'
    anchor = pick(build_review_source(source), "아니오", nth=1)

    assert find_box(source, anchor) == "n5>n1"
    assert find_box(source.replace('    n3 -->|"아니오"| n5\n', ""), anchor) == "n5>n1"
    assert find_box(source.replace('    n5 -->|"아니오"| n1\n', ""), anchor) == "text_changed"


def test_a_comment_on_an_arrow_text_follows_the_arrow_when_its_end_moves() -> None:
    """화살표에 상자를 끼우면 글은 나가는 상자 곁에 남고 들어가는 상자만 바뀐다 — 그 상자에서 나가는 똑같은 글이 하나뿐일 때만 따라간다."""
    review = build_review_source(FLOW)
    whole, word = pick(review, "아니오"), pick(review, "니오")
    inserted = FLOW.replace('n3 -->|"아니오"| n5', 'n3 -->|"아니오"| n6\n    n6["격리"]\n    n6 --> n5')

    assert find_box(inserted, whole) == find_box(inserted, word) == "n3>n6"
    assert find_box(inserted.replace("아니오", "아님"), whole) == "text_changed"
    assert find_box(inserted.replace('"예"', '"아니오"'), whole) == "text_changed"  # n3에서 "아니오"가 둘 나간다
    assert find_box(FLOW.replace('n3 -->|"아니오"| n5', 'n4 -->|"아니오"| n5'), whole) == "text_changed"  # 다른 상자의 글이 됐다


def test_a_comment_on_one_of_two_same_answers_does_not_move_to_the_other() -> None:
    source = FLOW.replace('"예"', '"아니오"')
    anchor = pick(build_review_source(source), "아니오", nth=1)

    assert find_box(source, anchor) == "n3>n5"
    assert find_box(source.replace('    n3 -->|"아니오"| n5\n', ""), anchor) == "text_changed"  # n3>n4의 "아니오"는 다른 답이다


def test_a_box_put_back_under_its_number_takes_its_comment_back() -> None:
    """그리기 창은 열 때 원문에 있는 번호까지만 안다 — 가장 큰 번호의 상자를 지워 적용하고 다시 열어 똑같은 글의 상자를 더하면 그 번호가 되살아난다. 같은 글을 되살린
    것이라 의견의 뜻은 틀리지 않아 받아들인다."""
    anchor = pick(build_review_source(FLOW), "확인", nth=2)
    without = FLOW.replace('    n5["확인"]\n', "").replace('    n3 -->|"아니오"| n5\n', "").replace(" n5:4,2", "")
    again = without.removesuffix("```") + '    n5["확인"]\n    n1 --> n5\n```'

    assert (find_box(without, anchor), find_box(again, anchor)) == ("text_changed", "n5")


def test_a_selection_across_two_boxes_is_refused() -> None:
    """화면은 첫 상자까지만 보낸다 — 걸친 글은 어느 상자의 의견도 아니다."""
    block = build_review_source(FLOW).get_block("b-p001")
    assert block is not None
    start = block.text.index("확인\n확인")

    assert capture_selection(block, sent_from(block, start, start + 5)) is None
    assert capture_selection(block, sent_from(block, start, start + 2)) == build_anchor(block, start, start + 2)
    assert capture_selection(block, sent_from(block, start + 3, start + 5)) == build_anchor(block, start + 3, start + 5)
    with pytest.raises(ValueError):
        build_anchor(block, start, start + 5)


def test_a_box_picked_on_an_old_screen_is_not_guessed_among_the_same_ones() -> None:
    """"확인 · 기록"이 문맥 32자보다 길게 되풀이된다 — 화면이 본 뒤 앞에 상자가 들어왔으면 자리가 밀려 가까운 것이 바로 그 상자라는 보장이 없다."""
    rows = [f'    n{number}["{("확인", "기록")[number % 2]}"]' for number in range(40)]

    def build(*lines: str) -> ReviewBlock:
        block = build_review_source("\n".join(["{#b-p001}", "```mermaid", "flowchart TD", *lines, "```"])).get_block("b-p001")
        assert block is not None
        return block

    shown = build(*rows)
    part = shown.parts[20]
    sent = sent_from(shown, part.start, part.end)

    assert capture_selection(shown, sent) == build_anchor(shown, sent.start, sent.start + 2)
    assert capture_selection(build('    n90["새 상자"]', *rows), sent) is None
    assert capture_selection(build(*rows, '    n90["새 상자"]'), sent) == build_anchor(shown, sent.start, sent.start + 2)  # 뒤에 더한 것은 자리를 밀지 않는다


def sent_from(block: ReviewBlock, start: int, end: int) -> Anchor:
    """화면이 고른 자리에서 보내는 것 — 앞뒤 32자는 상자를 넘어 블록 글에서."""
    text = block.text
    return Anchor(block.id, text[start:end], text[max(0, start - 32) : start], text[end : end + 32], start)


def test_a_comment_on_the_whole_flowchart_covers_all_its_texts() -> None:
    review = build_review_source(HAND)
    whole = resolve_anchor(review, Anchor("b-p001"))

    assert whole.source_range is not None and review.parsed.source[slice(*whole.source_range)] == HAND[HAND.index("칭량") : HAND.index("`\"]") + 1]


# ── 문서 전체


def test_every_block_of_a_long_document_resolves_to_the_picked_words() -> None:
    rng = random.Random(3)
    review = build_review_source(mark_blocks(build_long_source()))

    for anchor in pick_words(review, rng):
        resolved = resolve_anchor(ReviewSource(review.parsed) if rng.random() < 0.02 else review, anchor)
        assert resolved.state == "ok" and resolved.block is not None and resolved.source_range is not None
        assert resolved.text_range == (anchor.start, anchor.start + len(anchor.quote))
        assert review.parsed.source[slice(*resolved.source_range)] == anchor.quote


def test_reading_a_long_paragraph_stays_linear(monkeypatch: pytest.MonkeyPatch) -> None:
    """표시가 많은 긴 문단 — 글 조각마다 문단 끝까지 이스케이프를 찾으면 45만 자에 53초가 든다. 찾은 범위의 합을 본다."""
    source = "**세척** 3회 `코드` 정제수로 " * 2_000 + "헹군다. {#b-p001}\n"
    block = build_review_source(source).get_block("b-p001")
    assert block is not None
    scanned: list[int] = []

    class CountingPattern:
        def search(self, text: str, start: int, end: int) -> re.Match[str] | None:
            scanned.append(end - start)
            return re.compile(r"[\\&]").search(text, start, end)

    monkeypatch.setattr(positions, "_SPECIAL_RE", CountingPattern())

    assert block.find_source_range(0, 2) == (2, 4)
    assert len(scanned) > 2_000 and sum(scanned) <= 2 * len(source)


def test_every_block_of_a_long_document_takes_and_returns_a_suggestion() -> None:
    rng = random.Random(4)
    review = build_review_source(mark_blocks(build_long_source(8_000)))
    source = review.parsed.source

    for anchor in pick_words(review, rng):
        assert anchor.block_id is not None
        change = apply_suggestion(review, anchor, "바꾼 *글* | 1.")
        assert isinstance(change, SourceChange) and change.applied is not None, anchor
        before, after = review.get_block(anchor.block_id), change.review.get_block(anchor.block_id)
        assert before is not None and after is not None
        assert after.text == before.text[: anchor.start] + "바꾼 *글* | 1." + before.text[anchor.start + len(anchor.quote) :]
        back = revert_suggestion(change.review, change.applied)
        assert back is not None and back.review.parsed.source == source


def pick_words(review: ReviewSource, rng: random.Random) -> list[Anchor]:
    """블록마다 낱말 하나."""
    anchors: list[Anchor] = []
    for marked in review.parsed.blocks:
        block = review.get_block(str(marked.id))
        assert block is not None
        anchors.append(build_anchor(block, *rng.choice(list(re.finditer(r"\S+", block.text))).span()))
    return anchors


@pytest.mark.parametrize("seed", range(4))
def test_random_markup_never_takes_a_suggestion_wrongly(seed: int) -> None:
    """겹치고 끊긴 마크다운에 아무 제안이나 — 받으면 그 글만 바뀌고 취소하면 처음 원문이다. 못 넣는 것은 괜찮다."""
    rng = random.Random(seed)
    words = ["세척", "**굵게**", "1. ", "# ", "[x](y)", "`", "|", "<br>", "&amp;", "\\", "_", " ", "::: note", "---", "{#b-abcd}", "😀", "", ""]
    accepted = 0
    for _ in range(80):
        source = build_random_source(rng)
        if source is None:
            continue
        review = build_review_source(source)
        blocks = [block for marked in review.parsed.blocks if (block := review.get_block(str(marked.id))) is not None and block.text]
        for block in rng.sample(blocks, min(len(blocks), 3)):
            start = rng.randrange(len(block.text))
            end = min(len(block.text), start + rng.choice([1, 3, 8, 40]))
            kept = rng.randint(start, end)
            suggestion = block.text[start:kept] + rng.choice(words) + (block.text[kept:end] if rng.random() < 0.5 else "")
            change = apply_suggestion(review, build_anchor(block, start, end), suggestion)
            if isinstance(change, str):
                assert change == "markup"
                continue
            accepted += 1
            assert change.applied is not None
            after = change.review.get_block(block.id)
            assert after is not None and " ".join(after.text.split()) == " ".join((block.text[:start] + suggestion + block.text[end:]).split()), source
            back = revert_suggestion(change.review, change.applied)
            assert back is not None and back.review.parsed.source == source, source
    assert accepted > 60


def test_review_anchors_are_pure() -> None:
    stdlib_ok = {"bisect", "collections", "dataclasses", "difflib", "functools", "itertools", "re", "typing"}
    app_ok = {"app.dialect", "app.review.anchors", "app.review.blocks"}  # app.dialect.*도 된다
    root = pathlib.Path(__file__).resolve().parents[2] / "app" / "review"
    for path in (root / name for name in ("__init__.py", "blocks.py", "anchors.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            for name in names:
                assert name.split(".")[0] in stdlib_ok or name in app_ok or name.startswith("app.dialect."), (
                    f"{path.name} imports {name} — the anchors stay pure (stdlib, app.dialect). "
                    "Put DB or API code in its own module (service.py, router.py) and import that module directly, not from app/review/__init__.py"
                )
