"""Anchor tests — visible block text, finding a quote again after edits, putting suggestions into the source and taking them back."""

import ast
import pathlib
import random
import re
from html.parser import HTMLParser

import pytest

from app.dialect import TextEdit, apply_edits, build_doc_tree, render_html, to_utf16_edits
from app.review import (
    Anchor,
    ReviewSource,
    SourceChange,
    apply_suggestion,
    build_anchor,
    build_review_source,
    build_suggestion_edits,
    capture_selection,
    find_anchor,
    resolve_anchor,
    revert_suggestion,
)
from tests.documents import apply_utf16_edits
from tests.review import pick
from tests.review.block_text_cases import REGENERATE, build_case, load_cases
from tests.synthetic import build_long_source, build_random_source, mark_blocks

NEXT = "\n\n다음 문단은 그대로다. {#b-p002}\n\n{#b-t002}\n| 다음 표 | 값 |\n|---|---|\n| 그대로 | 1 |\n"  # 제안이 건드리면 안 되는 뒤 블록들


class ScreenReader(HTMLParser):
    """화면이 미리보기에서 블록 글을 모으는 규칙(docs/architecture/review-api.md)을 서버 함수와 따로 적은 것 — 둘이 같은 글을 내는지 본다."""

    SKIPPED = frozenset({"md-icon-missing", "md-missing", "md-raw"})
    VOID = frozenset({"br", "hr", "img"})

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

    def handle_endtag(self, tag: str) -> None:
        if len(self.path) == self.block_depth:
            self.block_depth = 0
        if len(self.path) == self.skip_depth:
            self.skip_depth = 0
        assert self.path.pop() == tag

    def handle_data(self, data: str) -> None:
        is_literal = "pre" in self.path
        text = data.lstrip("\n") if is_literal and self.blocks and not self.blocks[-1][1] else data
        self.add(text if is_literal else text.replace("\n", " "))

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

    for source in sources:
        review, screen = build_review_source(source), ScreenReader()
        screen.feed(render_html(build_doc_tree(review.parsed), icons={}))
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
    assert block is not None and find_anchor(block.text, sent) is not None  # 쌍둥이를 세지 않은 닻이면 거기 붙었다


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


def test_a_whole_context_is_enough_only_at_the_block_edges() -> None:
    anchor = pick(build_review_source("주 3회 {#b-p001}\n"), "3회")

    assert find_again(anchor, "주 3회 {#b-p001}\n") == "주 [3회]"  # 짧은 블록 — 근거 4자지만 닻이 가진 것이 다 맞는다
    assert find_again(anchor, "주 3회 이상 {#b-p001}\n") == "text_changed"  # 뒤 문맥이 없던 것은 블록 끝이었기 때문이다
    assert find_again(anchor, "매주 3회 {#b-p001}\n") == "text_changed"


def test_repeated_text_goes_by_context_then_by_the_first_place() -> None:
    source = "정제수로 3회 세척하고 주사용수로 3회 헹군다. {#b-p001}\n"
    review = build_review_source(source)

    first, second = pick(review, "3회"), pick(review, "3회", nth=1)

    assert (first.twin_context, second.twin_context) == (4, 4)  # 앞 "수로 " · 뒤 " "까지는 다른 "3회"도 맞는다
    assert find_again(first, source) == "정제수로 [3회] 세척하고 주사용수로 3회 헹군다."
    assert find_again(second, source) == "정제수로 3회 세척하고 주사용수로 [3회] 헹군다."
    copied = "정제수로 충분히 세척하고 건조한다."
    once = Anchor("b-p001", "세척하고", "정제수로 충분히 ", " 건조한다.", 9)
    assert find_anchor(f"{copied} {copied}", once) == (9, 13)  # 나중에 문장을 베껴 붙였다 — 문맥이 똑같이 맞으면 처음 자리에 가까운 쪽
    assert find_anchor(f"{copied} {copied}", Anchor("b-p001", "세척하고", "정제수로 충분히 ", " 건조한다.", 30)) == (29, 33)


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
    assert str(find_again(anchor, edit_row(6, "3회", "5회"))).startswith("단계\t횟수\t시간\n세척\t3회\t30분 이상\n세척\t[3회]\t30분 이상\n")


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
    pytest.param("[a](b)b {#b-p001}", "a", "가", "[가](b)b {#b-p001}", id="link label"),
    pytest.param("[a](b)b {#b-p001}", "ab", "ac", "[a](b)c {#b-p001}", id="text after a link"),
    pytest.param("1. **1** kg {#b-p001}", "1 kg", "2 kg", "1. **2** kg {#b-p001}", id="list item"),
    pytest.param("- 첫 줄\n  둘째 줄 {#b-p001}", "첫 줄 둘째 줄", "첫 줄, 셋째 줄", "- 첫 줄,\n  셋째 줄 {#b-p001}", id="two lines in a list item"),
    pytest.param("> 첫 줄\n> 둘째 줄 {#b-p001}", "줄 둘째", "줄둘째", "> 첫 줄둘째 줄 {#b-p001}", id="remove a line break in a quote"),
    pytest.param("1. 단계 {#b-s001}\n\n   ::: why\n   예열이 필요하다. {#b-p001}\n   :::", "예열이", "예열과 안정이", "1. 단계 {#b-s001}\n\n   ::: why\n   예열과 안정이 필요하다. {#b-p001}\n   :::", id="why box"),
    pytest.param("::: note\n참고 글 {#b-p001}\n:::", "글", "문서", "::: note\n참고 문서 {#b-p001}\n:::", id="note box"),
    pytest.param("## 6.2 원료 칭량 {#b-p001}", "6.2 원료 칭량", "6.3 원료 계량", "## 6.3 원료 계량 {#b-p001}", id="numbered heading"),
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


def check_suggestion(source: str, quote: str, suggestion: str, expected: str | None) -> SourceChange | None:
    """받으면 expected 원문이 되고(또는 못 넣는 까닭이고), 취소하면 처음 원문으로 돌아온다."""
    source = f"앞 문단 {{#b-p000}}\n\n{source}{NEXT}"
    review = build_review_source(source)
    anchor = pick(review, quote)
    block = review.get_block("b-p001")
    change = apply_suggestion(review, anchor, suggestion)
    if isinstance(change, str):
        assert change == expected
        return None
    after = change.review.get_block("b-p001")
    assert block is not None and after is not None and change.applied is not None
    assert expected is None or change.review.parsed.source == f"앞 문단 {{#b-p000}}\n\n{expected}{NEXT}"
    assert apply_edits(source, change.edits) == change.review.parsed.source
    assert after.text == block.text[: anchor.start] + suggestion + block.text[anchor.start + len(quote) :]
    assert build_suggestion_edits(resolve_anchor(review, anchor), suggestion) is not None
    utf16 = [{"start": edit.start, "end": edit.end, "text": edit.text} for edit in to_utf16_edits(source, change.edits)]
    assert apply_utf16_edits(source, utf16) == change.review.parsed.source  # API가 내는 고침도 같은 글을 만든다
    back = revert_suggestion(build_review_source(change.review.parsed.source), change.applied)
    assert back is not None and back.review.parsed.source == source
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
        back = revert_suggestion(build_review_source(text), applied)
        return None if back is None else back.review.parsed.source

    assert revert(accepted) == source
    assert revert(accepted.replace("5분", "10분")) == source.replace("5분", "10분")  # 다른 곳을 고친 것은 그대로 둔다
    assert revert("새 문단 {#b-p009}\n\n- " + accepted) == "새 문단 {#b-p009}\n\n- " + source
    assert revert(accepted.replace("5회", "6회")) is None
    assert revert(accepted.replace("**5회**", "5회")) is None  # 글은 같아도 원문이 바뀌었다
    assert revert(accepted.replace("b-p001", "b-new1")) is None


def test_revert_of_a_deletion_needs_the_whole_context() -> None:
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
    repeated = accept(f"{twice}꼭 {twice}{{#b-p001}}\n", "꼭 ", "")
    assert repeated.applied is not None and revert_suggestion(repeated.review, repeated.applied) is None  # 앞뒤 문맥이 맞닿은 곳이 여럿이다


# ── 문서 전체


def test_every_block_of_a_long_document_resolves_to_the_picked_words() -> None:
    rng = random.Random(3)
    review = build_review_source(mark_blocks(build_long_source()))

    for anchor in pick_words(review, rng):
        resolved = resolve_anchor(ReviewSource(review.parsed) if rng.random() < 0.02 else review, anchor)
        assert resolved.state == "ok" and resolved.block is not None and resolved.source_range is not None
        assert resolved.text_range == (anchor.start, anchor.start + len(anchor.quote))
        assert review.parsed.source[slice(*resolved.source_range)] == anchor.quote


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
    app_ok = {"app.dialect", "app.review.anchors", "app.review.blocks"}
    root = pathlib.Path(__file__).resolve().parents[2] / "app" / "review"
    for path in (root / name for name in ("__init__.py", "blocks.py", "anchors.py")):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            for name in names:
                assert name.split(".")[0] in stdlib_ok or name in app_ok or name.startswith("app.dialect."), (
                    f"{path.name} imports {name} — the anchors stay pure (stdlib, app.dialect). "
                    "Put DB or API code in its own module (service.py, router.py) and import that module directly, not from app/review/__init__.py"
                )
