"""The model's answer, piece by piece (D77) — every reason code of the contract, what is only asked again, how an answer is written into its place, and that a hostile answer cannot leave its piece."""

import html
import time
from typing import get_args

import pytest

from app.ai.replies import SOFT_PROBLEMS, UNANSWERED, DraftFailure, Problem, check_reply, clean_reply, describe_problem, encode_text, fit_cell, read_items
from app.ai.segments import Segment, SegmentKind, read_segments
from tests.pairs import make_side

KO = "30분 동안 칭량한다."


def seg(text: str, kind: SegmentKind = "text", **fields: str) -> Segment:
    return Segment(kind, text, text, 0, len(text), is_line_start=kind == "text", **fields)


def check(sent: Segment, reply: str | None, to_lang: str = "en") -> Problem | None:
    return check_reply(sent, None if reply is None else clean_reply(reply, sent), to_lang)


# --- 까닭마다 ---------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("sent", "reply", "problem"),
    [
        (seg(KO), "Weigh for 30 minutes.", None),
        (seg(KO), "  Weigh for 30 minutes.\n", None),
        (seg(KO), None, "no_reply"),
        (seg(KO), "   ", "empty"),
        (seg(KO), "30분  동안 칭량한다.", "same"),
        (seg(KO), "Weigh 칭량한다 for 30 minutes.", "language"),
        (seg(KO), "Weigh for 30분.", "language"),  # one syllable is not a word, but a unit left on its number is
        (seg("끝", "label"), "끝 (end)", None),  # a single syllable next to English is let through — the person reads it
        (seg("끝", "cell"), "이음", "language"),
        (seg(KO), "Weigh for 30 minutes. " + "This sentence explains the translation. " * 5, "long"),
        (seg("끝", "label"), "x" * 501, "long"),
        (seg(KO), "- Weigh for 30 minutes.", "marks"),
        (seg(KO), "## Weigh for 30 minutes.", "marks"),
        (seg(KO), "1. Weigh for 30 minutes.", "marks"),
        (seg(KO), "> Weigh for 30 minutes.", "marks"),
        (seg(KO), "::: note Weigh for 30 minutes.", "marks"),
        (seg(KO), "```\nWeigh for 30 minutes.\n```", "marks"),
        (seg(KO), "Weigh for `30` minutes.", "marks"),
        (seg(KO), "<b>Weigh</b> for 30 minutes.", "marks"),
        (seg(KO), "Weigh<br>for 30 minutes.", "marks"),  # a line break belongs to cells and boxes only
        (seg(KO), "Weigh for 30 minutes. {#b-zzzz}", "marks"),
        (seg(KO), "Weigh for 30 minutes. {#b-zzzz .ai-draft}", "marks"),
        (seg(KO), "**Weigh for 30 minutes.", "marks"),
        (seg(KO), "Weigh for 30\x07 minutes.", "marks"),
        (seg(KO), "Weigh for 30\x00 minutes.", "marks"),
        (seg(KO), "Weigh for 30\N{ZERO WIDTH SPACE} minutes.", "marks"),
        (seg(KO), "Weigh for 30 \N{RIGHT-TO-LEFT OVERRIDE}setunim.", "marks"),  # it would read as something else than what is saved
        (seg(KO), "Weigh for 30 minutes. " + chr(0xD83D), "marks"),
        (seg("세척", "cell"), "^^", "marks"),
        (seg("두 줄<br>글", "cell"), "Two lines<br>of text", None),
        (seg("두 줄<br>글", "cell"), "Two lines<div>of text", "marks"),
        (seg("시작", "label"), "<script>alert(1)</script>", "marks"),
        (seg("시작", "label"), "**Start**", "marks"),
        (seg("시작", "label"), "Start<br>here", None),
        (seg(":icon[goggles] 보안경을 쓴다"), "Wear goggles", "icons"),
        (seg(":icon[goggles] 보안경과 :icon[gloves] 장갑"), "Wear :icon[gloves] gloves and :icon[goggles] goggles", "icons"),
        (seg("보안경을 쓴다"), "Wear :icon[goggles] goggles", "icons"),
        (seg(":icon[goggles] 보안경을 쓴다"), "Wear :icon[goggles] goggles", None),
        (seg("[기준서](https://a.b/1)를 본다"), "See [the standard](https://evil.example/1)", "links"),
        (seg("[기준서](https://a.b/1)를 본다"), "See the standard", "links"),
        (seg("전원을 끈다"), "Turn [it](https://evil.example) off", "links"),
        (seg("전원을 끈다"), "Turn it off ![x](https://evil.example/pixel.png)", "links"),
        (seg("전원을 끈다"), "Turn it off <https://evil.example>", "links"),
        (seg("[기준서](https://a.b/1)를 본다"), 'See [the standard](https://a.b/1 "approved by QA")', "links"),  # a title is saved but shown nowhere
        (seg('[기준서](https://a.b/1 "제목")를 본다'), 'See [the standard](https://a.b/1 "a title")', None),
        (seg("[가](https://a.b/1)와 [나](https://a.b/2)"), "[B](https://a.b/2) and [A](https://a.b/1)", None),  # the words may come in another order
        (seg(KO), "Weigh for 3 minutes.", "numbers"),
        (seg(KO), "Weigh.", "numbers"),
        (seg(KO), "Weigh for 30 hours.", "units"),
        (seg("3.5 mL를 넣는다"), "3.5 mL is added.", None),  # a number at the start is not a list mark
        (seg("영하 20℃에서 보관한다"), "-20 °C is the storage temperature.", "numbers"),
        (seg("\\- 5 ℃에서 보관한다"), "- 5 °C is the storage temperature.", None),  # the original starts with that mark too
        (seg("1) 저울", "cell"), "1) Balance", None),
        (seg("`시작`을 누른다"), "Press `시작`", None),
        (seg("`시작`을 누른다"), "Press `Start`", "marks"),
    ],
)
def test_each_answer_gets_the_first_reason_that_stops_it(sent: Segment, reply: str | None, problem: Problem | None) -> None:
    assert check(sent, reply) == problem


@pytest.mark.parametrize(
    ("sent", "reply", "problem"),
    [
        (seg("저울을 켠다."), "打開天平電源。", "language"),  # the company model knows Chinese best
        (seg("저울을 켠다."), "Turn on the 天平.", "language"),
        (seg("저울을 켠다."), "はかりをつける", "language"),
        (seg("저울을 켠다."), "Включить весы.", "language"),
        (seg("저울을 켠다.", "label"), "開始", "language"),
        (seg("원료(原料)를 칭량한다."), "Weigh the raw material (原料).", None),  # the original gives the characters itself
        (seg("원료(原料)를 칭량한다."), "Weigh the raw material (物料).", "language"),
        (seg("온도", "cell"), "-", "marks"),  # it could start a list
        (seg("온도", "cell"), "…", "language"),  # not a letter of the language in it
        (seg("5회", "cell"), "5", "language"),
        (seg("5회", "cell"), "5 times", None),
        (seg("온도", "cell"), "&nbsp;", "empty"),
        (seg("온도", "cell"), " &#160;<br>", "empty"),
        (seg("2 μL를 넣는다."), "Add 2 μL.", None),  # Greek is how units and variables are written
    ],
)
def test_an_answer_in_a_third_language_or_without_a_word_is_not_a_translation(sent: Segment, reply: str, problem: Problem | None) -> None:
    assert check(sent, reply) == problem


@pytest.mark.parametrize(
    ("sent", "reply", "problem"),
    [
        (seg("Weigh the material slowly."), "慢慢稱量原料。", "language"),
        (seg("Weigh the material slowly."), "Weigh slowly.", "language"),
        (seg("Weigh the material slowly."), "원료를 천천히 칭량한다.", None),
        (seg("Weigh the material slowly."), "Weigh the material slowly.", "same"),
        (seg("Weigh the material slowly."), "Weigh all of the material very slowly.", "language"),
        (seg("Weigh the raw material slowly and record it."), "원료를 weigh 하고 the raw material slowly and 기록한다.", "language"),  # four of its words left in a row
        (seg("Milli-Q", "cell"), "Milli-Q", None),  # a name may stay as it is — a whole block that stays as it is does not pass (drafts.py)
        (seg("Empower", "cell"), "Empower", None),
        (seg("Mix for 30 min."), "30분 동안 섞는다.", None),
        (seg("Mix for 30 min."), "30시간 동안 섞는다.", "units"),
    ],
)
def test_the_same_reasons_for_korean(sent: Segment, reply: str, problem: Problem | None) -> None:
    assert check(sent, reply, "ko") == problem


# --- 참조식 링크 -----------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "reply", "problem"),
    [
        ("[기준서][std]를 본다.", "See [the standard][std].", None),
        ("[기준서][std]를 본다.", "See [the standard][STD].", None),
        ("[기준서][std]를 본다.", "See [the standard](https://a.b/1).", None),  # the same address, written out
        ("[기준서][std]를 본다.", "See the standard.", "links"),
        ("[기준서][std]를 본다.", "See [the standard][other].", "links"),
        ("[기준서][std]를 본다.", "See [the standard][nope].", "links"),
        ("[std]를 본다.", "See [std].", None),
        ("[std]를 본다.", "See the standard.", "links"),
        ("기준서를 본다.", "See the [other] standard.", "links"),
        ("[가]를 본다.", "See [A].", None),  # brackets that are no link
    ],
)
@pytest.mark.parametrize("is_cell", [False, True], ids=["text", "cell"])
def test_a_link_by_name_is_followed_to_its_address(text: str, reply: str, problem: Problem | None, is_cell: bool) -> None:
    body = f"{{#b-p001}}\n| {text} |\n|---|\n" if is_cell else f"{text} {{#b-p001}}\n"
    [sent] = read_segments(make_side("ko", body + "\n[std]: https://a.b/1\n[other]: https://c.d/2 'title'\n"), "b-p001") or ()

    assert check(sent, reply) == problem


# --- 글자 참조 --------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("reference", ["&#x202E;", "&#8238;", "&rlm;", "&ZeroWidthSpace;", "&shy;", "&#8232;", "&#x3164;"])
@pytest.mark.parametrize("kind", ["heading", "text", "cell", "caption", "label"])
def test_an_invisible_character_is_seen_through_its_reference(kind: SegmentKind, reference: str) -> None:
    sent = seg("저울을 켠다.", kind)

    assert check(sent, f"Turn {reference}on the scale.") == "marks" == check(sent, f"Turn {html.unescape(reference)}on the scale.")
    assert check_reply(sent, f"Turn {reference}on the scale.", "en") == "marks"  # also when nobody cleaned it first
    assert check(seg(f"저울을{reference} 켠다.", kind), f"Turn on{reference} the scale.") is None  # the original has it already
    assert check(seg(f"저울을{html.unescape(reference)} 켠다.", kind), f"Turn on{reference} the scale.") is None


def test_a_box_also_reads_the_codes_of_mermaid() -> None:
    assert check(seg("시작", "label"), "Start #8238;now") == check(seg("시작", "label"), "Start #rlm;now") == "marks"
    assert check(seg("시작한다"), "Start #8238; now") == "numbers"  # in a paragraph that is only text with a number in it


@pytest.mark.parametrize("reply", ["Weigh&NewLine;it.", "Weigh&#10;it.", "Weigh&Tab;it.", "Weigh it. &#123;#b-p009}", "&#35; Weigh it.", "Weigh it.&#12;"])
def test_what_a_reference_stands_for_is_judged_like_the_character(reply: str) -> None:
    assert check(seg("칭량한다."), reply) == "marks"


def test_references_people_do_write_are_read_as_what_they_show() -> None:
    assert check(seg("25&#176;C에서 보관한다."), "Store at 25 °C.") is None and check(seg("25 ℃에서 보관한다."), "Store at 25&nbsp;&deg;C.") is None
    assert check(seg("R&amp;D 부서에 알린다."), "Tell the R&D department.") is None
    assert check(seg("저울을&nbsp;켠다."), "저울을 켠다.") == "same"
    assert check(seg("저울을 켠다."), "Turn on &#xC800;&#xC6B8;.") == "language"


def test_a_box_shows_a_reference_as_letters_so_it_is_turned_into_its_character() -> None:
    label = seg("pH < 7이면 섞는다", "label", lead="n1")

    assert clean_reply(" Mix if pH &lt; 7 &amp; dry ", label) == "Mix if pH < 7 & dry" and encode_text("Mix if pH < 7 & dry", label) == "Mix if pH < 7 & dry"
    assert clean_reply("Write &lt; here", seg("&lt;라고 쓴다", "label")) == "Write &lt; here"  # a document about references keeps them
    assert clean_reply("pH &lt; 7", seg("pH < 7")) == "pH &lt; 7"  # Markdown reads it


def test_every_reason_is_a_contract_code_or_one_that_is_only_asked_again() -> None:
    assert set(get_args(Problem)) - SOFT_PROBLEMS - UNANSWERED == set(get_args(DraftFailure)) - {"no_reply", "shape", "too_long", "changed"}
    assert SOFT_PROBLEMS == {"numbers", "units"} and UNANSWERED == {"no_reply", "mixed"}  # both reach the screen as no_reply


def test_the_model_is_told_what_was_wrong_in_one_sentence_without_the_text() -> None:
    sent = seg("30분 동안 2회 섞는다.")

    for problem in get_args(Problem):
        told = describe_problem(problem, sent, "Mix 3 times for 30 hours. SECRET", "en")
        assert told.endswith(".") and "SECRET" not in told and "섞는다" not in told
    assert describe_problem("numbers", sent, "Mix 3 times for 30 minutes.", "en") == "The numbers differ from the original. Only in the original: 2. Only in the earlier answer: 3."
    assert describe_problem("units", sent, "Mix 2 times for 30 hours.", "en") == "A unit differs from the original: 30 min became 30 h."


# --- 답 읽기 -----------------------------------------------------------------------------------------------------------------------


KEYS = {"k47", "r08", "b00"}


def test_an_item_without_a_text_is_only_missing() -> None:
    data = {"items": [{"key": "k47", "text": "a", "html": "<b>"}, {"key": " R08 ", "text": "b"}, {"key": "b00", "text": None}]}

    assert read_items(data, KEYS) == {"k47": "a", "r08": "b"}
    assert read_items({}, KEYS) == read_items({"items": None}, KEYS) == read_items({"items": {"key": "k47"}}, KEYS) == {}


@pytest.mark.parametrize("odd", [{"key": "x99", "text": "c"}, {"key": "k47", "text": "c"}, {"key": "k47"}, {"key": 1, "text": "c"}, {"n": 2, "text": "c"}, {"text": "c"}, "c", None])
def test_one_item_nobody_asked_for_makes_the_whole_answer_doubtful(odd: object) -> None:
    assert read_items({"items": [{"key": "k47", "text": "a"}, odd]}, KEYS) is None


def test_a_clause_number_the_model_put_back_is_taken_off() -> None:
    heading = seg("원료 칭량", "heading", number="6.2")

    assert clean_reply(" 6.2 Weighing ", heading) == "Weighing"
    assert clean_reply("6.25 Weighing", heading) == "6.25 Weighing" and clean_reply("6.2", heading) == "6.2"
    assert clean_reply("30 minutes", seg("30분")) == "30 minutes"


# --- 쓰는 꼴 ------------------------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "written"),
    [
        ("Weigh it.", "Weigh it."),
        ("two\n\n lines", "two lines"),
        ("- 5 °C", "\\- 5 °C"),
        ("# 3 tank", "\\# 3 tank"),
        ("#3 tank", "#3 tank"),
        ("-20 °C", "-20 °C"),
        ("> 5 °C", "\\> 5 °C"),
        ("1. first", "1\\. first"),
        ("1) first", "1\\) first"),
        ("1.5 mL", "1.5 mL"),
        ("---", "\\---"),
        ("[a]: https://x.y", "\\[a]: https://x.y"),
        ("::: note", "\\::: note"),
    ],
)
def test_a_paragraph_stays_a_paragraph(text: str, written: str) -> None:
    from app.dialect import parse_document

    assert encode_text(text, seg("글")) == written
    assert encode_text(text, Segment("heading", "글", "글", 0, 1)) == text.replace("\n\n ", " ")  # behind "## 6.2" nothing can start a block
    parsed = parse_document(encode_text(text, seg("글")) + " {#b-p001}\n")
    assert [(block.kind, block.id) for block in parsed.blocks] == [("paragraph", "b-p001")]


def test_cells_keep_their_bars_and_boxes_their_quotes() -> None:
    cell = seg("가", "cell")

    assert encode_text("a|b \\| c\nd", cell) == r"a\|b \| c<br>d"
    assert encode_text('Say "go" <now>', seg("가", "label", lead="n1")) == "Say #quot;go#quot; #lt;now>"
    assert encode_text("one<br>two\nthree", seg("가", "label", lead="n1")) == "one<br>two<br>three"
    assert encode_text("C:\\data\\", cell) == "C:\\data\\ " and encode_text("C:\\\\", cell) == "C:\\\\ "  # right before a bar the backslash would make it a letter
    empty = Segment("cell", "", "   ", 5, 8)
    assert (fit_cell("text", empty), fit_cell("", empty), fit_cell("", cell)) == (" text ", "   ", " ")  # "||" would join two cells


def test_long_hostile_answers_are_checked_in_linear_time() -> None:
    sent = seg("가" * 16_000)
    started = time.perf_counter()
    for reply in ("a" * 60_000, "a " * 30_000, " " * 30_000 + "a", "a" + " " * 60_000 + "b", "](" * 30_000, "a, " * 20_000, "<" * 60_000, "`" * 60_000, "\n \n" * 20_000 + "a", "&#" + "9" * 60_000 + ";", "&" * 60_000, "&#x202E" * 8_000):
        check(sent, reply)
        check(seg("가" * 16_000, "label"), reply)
        encode_text(reply, seg("글"))

    assert time.perf_counter() - started < 5.0
