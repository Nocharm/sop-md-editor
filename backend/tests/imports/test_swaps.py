"""표시 바꾸기 — 아이콘 · 그림만 갈리고 글 · 번호 · 표 모양은 그대로인지. 손으로 고른 위험한 자리와, 무작위 Word 문서에서 바꾼 초안으로 본다. 바꾼 원문은 늘 되읽어 견준다."""

import hashlib
import random
import re
from collections.abc import Callable, Sequence
from typing import Any

import pytest

from app.dialect import build_doc_tree, check_dialect, parse_document
from app.imports import swaps as swaps_module
from app.imports.swaps import Swap, swap_media
from app.word.draft import ImportDraft
from app.word.markdown import PLACE_WORDS, BlockReading, read_blocks
from tests.word import docx_factory as f
from tests.word.converting import convert, convert_body, get_source
from tests.word.random_docs import build_random_doc
from tests.word.shapes import ALPHA, BULLET, MEDIA, PAREN, cell, icon, lists, order_nums, para, row, table

ICON, PHOTO = ":icon[w-0123456789ab]", "a-01234567"
DROP = {"icon:w-0123456789ab": Swap("drop")}
STAND_INS = re.compile("|".join([*(f"〔{''.join(word.split())}〕" for _, word in PLACE_WORDS.values()), "—", "·"]))  # 바꾼 자리에 우리가 두는 글(빈칸을 뺀 꼴)


def drop(source: str) -> str:
    return swap_media(source, "ko", DROP).source


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (f"{ICON} 두 명이 작업한다. {{#b-0001}}\n", "두 명이 작업한다. {#b-0001}\n"),
        (f"밸브 {ICON} 를 연다. {{#b-0001}}\n", "밸브 를 연다. {#b-0001}\n"),
        (f"10{ICON}6 CFU {{#b-0001}}\n", "10 6 CFU {#b-0001}\n"),  # 붙이면 106이라는 다른 수가 된다
        (f"**가**{ICON}**나** {{#b-0001}}\n", "**가** **나** {#b-0001}\n"),  # 붙이면 ****이 글로 보인다
        (f"{ICON} 1. 장갑 {{#b-0001}}\n", "1\\. 장갑 {#b-0001}\n"),  # 줄 머리로 온 글이 목록 · 제목이 되지 않게
        (f"{ICON} # 샵 {{#b-0001}}\n", "\\# 샵 {#b-0001}\n"),
        (f"- {ICON} - 줄표 {{#b-0001}}\n  - 안쪽 {{#b-0002}}\n", "- \\- 줄표 {#b-0001}\n  - 안쪽 {#b-0002}\n"),
        # 표시가 앞 글자를 줄 머리의 문법에서 떼어 놓고 있었다 — 빈칸으로 닫으면 제목 · 목록이 된다
        (f"#{ICON} 샵 {{#b-0001}}\n", "\\# 샵 {#b-0001}\n"),
        (f"-{ICON} 줄표 {{#b-0001}}\n", "\\- 줄표 {#b-0001}\n"),
        (f"+{ICON} 더하기 {{#b-0001}}\n", "\\+ 더하기 {#b-0001}\n"),
        (f"1.{ICON} 한 가지 {{#b-0001}}\n", "1\\. 한 가지 {#b-0001}\n"),
        (f"2. 2){ICON} 두 가지 {{#b-0001}}\n", "2. 2\\) 두 가지 {#b-0001}\n"),
        # 글자 ~ 뒤의 취소선 — 줄 머리에 오면 울타리가 되어 뒤 글이 모두 코드로 읽힌다
        (f"{ICON}~~~지운 글~~ {{#b-0001}}\n\n뒤 {{#b-0002}}\n", "\\~~~지운 글~~ {#b-0001}\n\n뒤 {#b-0002}\n"),
        (f"{ICON}::: note {{#b-0001}}\n\n뒤 {{#b-0002}}\n", "\\::: note {#b-0001}\n\n뒤 {#b-0002}\n"),
        (f"# {ICON} {{#b-0001}}\n", "# — {#b-0001}\n"),  # 글이 없는 제목은 두지 않는다
        (f"1. {ICON} {{#b-0001}}\n2. 다음 {{#b-0002}}\n", "1. — {#b-0001}\n2. 다음 {#b-0002}\n"),  # 항목을 빼면 뒤 번호가 밀린다
        (f"앞 {{#b-0001}}\n\n{ICON} {{#b-0002}}\n\n뒤 {{#b-0003}}\n", "앞 {#b-0001}\n\n뒤 {#b-0003}\n"),
        # 두 목록 사이의 문단을 빼면 한 목록으로 이어져 둘째 목록의 1이 2가 된다
        (f"1. 가 {{#b-0001}}\n\n{ICON} {{#b-0002}}\n\n{ICON} {{#b-0003}}\n\n1. 나 {{#b-0004}}\n", "1. 가 {#b-0001}\n\n— {#b-0003}\n\n1. 나 {#b-0004}\n"),
        (f"{ICON} {{#b-0001}}\n", "— {#b-0001}\n"),
        (f"![그림 1 {ICON} 밸브](asset:{PHOTO}) {{#b-0001}}\n", f"![그림 1 밸브](asset:{PHOTO}) {{#b-0001}}\n"),
        (
            f"{{#b-0001}}\n| 구분 | {ICON} |\n| --- | --- |\n| {ICON}<br>글 | 값 |\n| 둘 | {ICON} ^^ |\n",
            "{#b-0001}\n| 구분 |     |\n| ---- | --- |\n| 글   | 값  |\n| 둘   | \\^^ |\n",  # 그대로 둔 ^^는 위 칸과 합치는 표시로 읽힌다
        ),
    ],
)
def test_dropping_an_icon_leaves_the_text_and_the_numbers_alone(before: str, after: str) -> None:
    assert drop(before) == after


def test_a_box_never_loses_its_last_block_and_adjacent_icon_paragraphs_go_with_one_blank_line_each() -> None:
    source = f":::why\n{ICON} {{#b-0001}}\n\n{ICON} {{#b-0002}}\n:::\n\n끝 {{#b-0003}}\n"

    assert drop(source) == ":::why\n— {#b-0002}\n:::\n\n끝 {#b-0003}\n"


def test_when_a_space_would_change_the_marks_a_middle_dot_keeps_the_place() -> None:
    """바꾸기는 아이콘을 굵게 안에 넣지 않지만, 넣더라도 별표가 글로 드러나지 않는다."""
    assert drop(f"**{ICON} 주의** {{#b-0001}}\n") == "**· 주의** {#b-0001}\n"


def test_a_picture_that_cannot_be_used_leaves_its_place_and_its_caption() -> None:
    swaps = {f"asset:{PHOTO}": Swap("missing"), "icon:w-0123456789ab": Swap("missing")}
    source = f"![그림 1. 밸브](asset:{PHOTO}) {{#b-0001}}\n\n![](asset:{PHOTO}) {{#b-0002}}\n\n앞 ![](asset:{PHOTO}) 뒤 {ICON} {{#b-0003}}\n"

    ko, en = (swap_media(source, lang, swaps) for lang in ("ko", "en"))

    assert ko.source == "〔그림을 넣으세요〕 그림 1. 밸브 {#b-0001}\n\n〔그림을 넣으세요〕 {#b-0002}\n\n앞 〔그림을 넣으세요〕 뒤 〔그림을 넣으세요〕 {#b-0003}\n"
    assert ko.uses == {f"asset:{PHOTO}": {"b-0001": 1, "b-0002": 1, "b-0003": 1}, "icon:w-0123456789ab": {"b-0003": 1}}
    assert en.source.startswith("〔Insert the picture here〕 그림 1. 밸브 {#b-0001}")


def test_an_icon_becomes_another_icon_or_a_picture_and_the_table_columns_stay_straight() -> None:
    source = f"{{#b-0001}}\n| 표시              | 뜻   |\n| --- | --- |\n| {ICON} | 주의 |\n\n{ICON} {{#b-0002}}\n"

    linked = swap_media(source, "ko", {"icon:w-0123456789ab": Swap("icon", "goggles")}).source
    pictured = swap_media(source, "ko", {"icon:w-0123456789ab": Swap("image", "a-abcdefgh"), "asset:a-zzzzzzzz": Swap("missing")}).source

    assert linked == "{#b-0001}\n| 표시           | 뜻   |\n| -------------- | ---- |\n| :icon[goggles] | 주의 |\n\n:icon[goggles] {#b-0002}\n"
    assert build_doc_tree(parse_document(pictured), steps="clause")["blocks"][-1] == {"t": "figure", "line": 5, "id": "b-0002", "asset": "a-abcdefgh", "c": [], "depth": 0}


def test_text_that_only_looks_like_a_mark_is_left_alone() -> None:
    source = f"글 \\![\\](asset:{PHOTO}) 와 :icon[goggles] {{#b-0001}}\n"

    assert swap_media(source, "ko", {f"asset:{PHOTO}": Swap("missing")}).source == source


def test_every_mark_is_counted_where_it_stood_even_when_nothing_changes() -> None:
    """어디에 쓰였는지로 보고의 자리를 단다 — 캡션이 있는 그림 · 글 사이 · 표 칸, 그대로 둔 표시도."""
    source = f"![그림 {ICON}](asset:{PHOTO}) {{#b-0001}}\n\n{{#b-0002}}\n| {ICON} | ![](asset:{PHOTO}) |\n| {'-' * 21} | {'-' * 21} |\n| {ICON} | 값{' ' * 19} |\n"

    kept = swap_media(source, "ko", {f"asset:{PHOTO}": Swap("image", PHOTO)})

    assert kept.source == source
    assert kept.uses == {f"asset:{PHOTO}": {"b-0001": 1, "b-0002": 1}, "icon:w-0123456789ab": {"b-0001": 1, "b-0002": 2}}


# --- 되읽기 ---


def test_a_block_that_still_reads_differently_gets_a_letter_in_place_of_its_mark(monkeypatch: pytest.MonkeyPatch) -> None:
    """줄 머리의 이스케이프가 모르는 꼴이 또 있어도 글이 목록 · 울타리로 바뀐 채 나가지 않는다 — 그 규칙을 꺼 두고 본다."""
    monkeypatch.setattr(swaps_module, "escape_line_start", lambda text: text)
    source = f"앞 {ICON} 글 {{#b-0001}}\n\n-{ICON} 줄표 {{#b-0002}}\n\n{ICON}~~~지운 글~~ {{#b-0003}}\n\n뒤 {ICON} 글 {{#b-0004}}\n"

    swapped = swap_media(source, "ko", DROP)

    assert "-· 줄표 {#b-0002}\n\n·~~~지운 글~~ {#b-0003}\n" in swapped.source and swapped.source.startswith("앞 글 {#b-0001}\n") and not swapped.broken


def test_a_block_that_cannot_be_kept_is_named(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(swaps_module, "escape_line_start", lambda text: text)
    monkeypatch.setattr(swaps_module, "_STAND_IN", "")

    assert swap_media(f"-{ICON} 줄표 {{#b-0001}}\n\n뒤 {{#b-0002}}\n", "ko", DROP).broken == {"b-0001": "- 줄표"}


# --- Why ---


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (  # 항목 안의 문단은 제자리에서, 잇단 문단은 한 상자로
            f"1. 켠다. {{#b-0001}}\n\n   {ICON} 예열한다. {{#b-0002}}\n\n   {ICON} - 안정된다. {{#b-0003}}\n\n2. 끈다. {{#b-0004}}\n",
            "1. 켠다. {#b-0001}\n\n   :::why\n   예열한다. {#b-0002}\n\n   \\- 안정된다. {#b-0003}\n   :::\n\n2. 끈다. {#b-0004}\n",
        ),
        (  # 목록 바로 뒤의 문단은 마지막 항목 안으로
            f"1. 켠다. {{#b-0001}}\n10. 끈다. {{#b-0002}}\n\n{ICON} 식힌다. {{#b-0003}}\n\n끝 {{#b-0004}}\n",
            "1. 켠다. {#b-0001}\n10. 끈다. {#b-0002}\n\n    :::why\n    식힌다. {#b-0003}\n    :::\n\n끝 {#b-0004}\n",
        ),
        (  # 안쪽 목록까지 내려가, 처음부터 아는 아이콘이었을 때와 같은 자리로
            f"1. 켠다. {{#b-0001}}\n   - 본다. {{#b-0002}}\n\n{ICON} 식힌다. {{#b-0003}}\n",
            "1. 켠다. {#b-0001}\n   - 본다. {#b-0002}\n\n     :::why\n     식힌다. {#b-0003}\n     :::\n",
        ),
        (  # 사이의 문단을 옮기면 두 목록이 이어져 뒤의 1이 2가 된다 — 표시를 바꿔 가른다. 거기 붙은 목록도 다시 가른다
            f"1. 켠다. {{#b-0001}}\n\n{ICON} 예열한다. {{#b-0002}}\n\n1. 연다. {{#b-0003}}\n1) 닫는다. {{#b-0004}}\n",
            "1. 켠다. {#b-0001}\n\n   :::why\n   예열한다. {#b-0002}\n   :::\n\n1) 연다. {#b-0003}\n1. 닫는다. {#b-0004}\n",
        ),
        (  # 번호가 이어지는 목록이면 하나가 되어도 번호가 같다
            f"1. 켠다. {{#b-0001}}\n\n{ICON} 예열한다. {{#b-0002}}\n\n2. 연다. {{#b-0003}}\n",
            "1. 켠다. {#b-0001}\n\n   :::why\n   예열한다. {#b-0002}\n   :::\n\n2. 연다. {#b-0003}\n",
        ),
        # 번호 목록 밖 · 글머리 목록 뒤 · 다른 글 뒤 · 항목 자신 · 뒤에 글이 없는 아이콘은 상자가 아니다
        (f"글 {{#b-0001}}\n\n{ICON} 까닭 {{#b-0002}}\n", "글 {#b-0001}\n\n:icon[why] 까닭 {#b-0002}\n"),
        (f"- 점 {{#b-0001}}\n\n{ICON} 까닭 {{#b-0002}}\n", "- 점 {#b-0001}\n\n:icon[why] 까닭 {#b-0002}\n"),
        (f"1. 켠다. {{#b-0001}}\n\n글 {{#b-0002}}\n\n{ICON} 까닭 {{#b-0003}}\n", "1. 켠다. {#b-0001}\n\n글 {#b-0002}\n\n:icon[why] 까닭 {#b-0003}\n"),
        (f"1. {ICON} 까닭 {{#b-0001}}\n", "1. :icon[why] 까닭 {#b-0001}\n"),
        (f"1. 켠다. {{#b-0001}}\n\n   {ICON} {{#b-0002}}\n", "1. 켠다. {#b-0001}\n\n   :icon[why] {#b-0002}\n"),
    ],
)
def test_a_picture_linked_to_why_opens_a_box_where_reading_would_have(before: str, after: str) -> None:
    linked = swap_media(before, "ko", {"icon:w-0123456789ab": Swap("icon", "why")})

    assert linked.source == after and not linked.broken
    assert not [issue.code for issue in check_dialect(parse_document(linked.source)) if issue.code == "why_outside_list"]


WHY_SHA256 = hashlib.sha256(MEDIA["icon_key.png"]).hexdigest()
STEP_LISTS = (41, 42, PAREN)  # 두 단짜리 번호 목록 둘과 "1)" 꼴 하나
NUMBERING = order_nums(lists() + f.make_list(40, [("decimal", "%1."), ("decimal", "%2)")], [41, 42]))


def build_steps(rng: random.Random) -> str:
    """번호 단계 사이에 Why 문단이 놓인 절차 — 글머리 목록은 Why 바로 뒤에 두지 않는다: 읽기는 그 목록까지 항목 안에 들이지만, 고른 뒤에는 그 문단만 옮긴다."""
    num_id, parts, last = rng.choice(STEP_LISTS), [f.p("1. 순서", "Heading1")], ""
    for _ in range(rng.randint(3, 10)):
        kind = rng.choice(("step", "step", "step", "step", "why", "why", "why", "bullet", "text", "list", "mark", "table", "heading"))
        if kind == "step":
            parts.append(para(f.run(rng.choice(("켠다.", "잡는다."))), ppr=make_number(num_id, rng.choice((0, 0, 0, 1)))))
        elif kind == "why":
            why = para(icon("icon_key.png"), f.run(rng.choice((" 예열한다.", "+ 오차를 없앤다.", " # 안정된다.", "~ 막는다."))))
            parts.append(why * rng.choice((1, 1, 2)))
        elif kind == "bullet" and last != "why":
            parts.append(para(f.run("점 하나"), ppr=make_number(BULLET, rng.choice((0, 0, 1)))))
        elif kind == "list":
            num_id = rng.choice(STEP_LISTS)
            continue
        elif kind == "mark":
            parts.append(rng.choice((para(icon("icon_key.png")), para(icon("icon_safety.png"), f.run(" 장갑을 낀다.")))))
        elif kind == "table":
            parts.append(table(2, row(cell(para(icon("icon_key.png"), f.run(" 칸"))), "값")))
        else:
            parts.append(f.p("설명 글이다.") if kind != "heading" else f.p("2. 다음", "Heading1"))
        last = kind
    return "".join(parts)


def make_number(num_id: int, level: int = 0) -> str:
    return f'<w:numPr><w:ilvl w:val="{level}"/><w:numId w:val="{num_id}"/></w:numPr>'


def list_boxed(source: str) -> list[str]:
    """상자 안 블록의 표지 — 문서 차례."""
    out: list[str] = []

    def walk(blocks: Sequence[dict[str, Any]], *, is_boxed: bool) -> None:
        for block in blocks:
            for item in block.get("items", ()):
                walk(item["blocks"], is_boxed=is_boxed)
            walk(block.get("blocks", ()), is_boxed=True)
            if is_boxed and "blocks" not in block:
                out.append(block["id"])

    walk(build_doc_tree(parse_document(source), steps="clause")["blocks"], is_boxed=False)
    return out


TEXTS = {  # 절차의 줄마다 (국문, 영문)
    "step": (("전원을 켠다.", "Switch on the power."), ("영점을 잡는다.", "Set the zero point."), ("값을 기록한다.", "Record the value.")),
    "why": (("예열이 필요하다.", "It needs warming up."), ("오차를 없앤다.", "It removes the error.")),
    "text": (("설명 글이다.", "This is an explanation."),),
}


def build_paired_steps(rng: random.Random) -> str:
    """두 언어로 쓴 절차 — 줄마다 연달아 · 한 줄에 나란히 · 앞뒤로 두 세트."""
    kinds = [rng.choice(("step", "step", "why", "text")) for _ in range(rng.randint(2, 6))]
    lines = [(kind, *rng.choice(TEXTS[kind])) for kind in kinds]

    def make(kind: str, text: str, num_id: int) -> str:
        return para(icon("icon_key.png"), f.run(f" {text}")) if kind == "why" else para(f.run(text), ppr=make_number(num_id) if kind == "step" else "")

    if (layout := rng.randrange(3)) == 0:  # 번호는 앞의 국문 줄에만 있다
        return f.p("1. 순서", "Heading1") + f.p("1. Procedure", "Heading1") + "".join(make(kind, ko, 41) + (f.p(en) if kind == "step" else make(kind, en, 41)) for kind, ko, en in lines)
    if layout == 1:
        return f.p("1. 순서 / Procedure", "Heading1") + "".join(make(kind, f"{ko} / {en}", 41) for kind, ko, en in lines)
    ko_set, en_set = ("".join(make(line[0], line[index], num_id) for line in lines) for index, num_id in ((1, 41), (2, 42)))
    return f.p("1. 순서", "Heading1") + ko_set + f.p("1. Procedure", "Heading1") + en_set


@pytest.mark.parametrize("group", range(4))
@pytest.mark.parametrize("build", [build_steps, build_paired_steps])
def test_linking_to_why_afterwards_boxes_exactly_what_reading_boxes(build: Callable[[random.Random], str], group: int) -> None:
    """먼저 읽고 나중에 Why에 이은 것과, 처음부터 Why로 안 것이 같다 — 상자가 되는 문단 · 글 · 번호 · 보고 모두."""
    boxes = 0
    for seed in range(group * 40, (group + 1) * 40):
        body = build(random.Random(seed))
        later, known = convert_body(body, numbering=NUMBERING), convert_body(body, numbering=NUMBERING, icons={WHY_SHA256: "why"})
        swaps = {f"icon:{item.key}": Swap("icon", "why") for item in later.icons if item.sha256 == WHY_SHA256}
        assert [item.code for item in later.report] == [item.code for item in known.report], seed
        for item in later.sources:
            linked, expected = swap_media(item.text, item.lang, swaps), get_source(known, item.lang)

            assert not linked.broken and list_boxed(linked.source) == list_boxed(expected), seed
            assert [(block.text, block.marker) for block in read_source(linked.source).values()] == [(block.text, block.marker) for block in read_source(expected).values()], seed
            assert "why_outside_list" not in {issue.code for issue in check_dialect(parse_document(expected))}, seed
            boxes += linked.source.count(":::why")
    assert boxes > 10


# --- 무작위 문서 ---

# 줄 머리나 다른 글자 옆에서 뜻이 달라지는 글자들 — 아이콘이 이것들을 떼어 놓거나 붙여 놓고 있던 자리에서 사고가 난다
EDGES = ("#", "##", "-", "+", "*", "1.", "2)", "~", "~~", "~~~", ">", "\x60", "\x60\x60\x60", ":::", "::: note", "=", "---", "|", "\\", "_", "!", "[", "](x)", "<", "&", "10", "6", ".", ")")
WORDS = ("글", "밸브", "세척한다.", "10 분", "valve")
FORMATS = ("", "", "", "<w:b/>", "<w:i/>", "<w:strike/>", "<w:b/><w:strike/>")


def build_edged_line(rng: random.Random) -> str:
    """아이콘 · 그림의 바로 앞뒤에 EDGES가 붙은 줄."""
    runs = []
    for _ in range(rng.randint(1, 3)):
        runs += [f.run(rng.choice(EDGES), rng.choice(FORMATS))] if rng.random() < 0.6 else []
        runs.append(icon(rng.choice(("icon_safety.png", "icon_key.png", "icon_unknown.png"))) if rng.random() < 0.85 else f.make_drawing_run("photo1.png"))
        runs += [f.run(rng.choice(("", "", " ")) + rng.choice(EDGES), rng.choice(FORMATS))] if rng.random() < 0.7 else []
        runs += [f.run(rng.choice((" ", " ", "")) + rng.choice(WORDS), rng.choice(FORMATS))] if rng.random() < 0.7 else []
    return "".join(runs)


def build_edged_doc(seed: int) -> ImportDraft:
    rng = random.Random(seed)
    parts = [f.p("1. 목적", "Heading1")]
    for _ in range(rng.randint(3, 8)):
        kind = rng.randrange(8)
        if kind <= 3:
            number = make_number(rng.choice((41, BULLET, ALPHA)), rng.choice((0, 0, 1))) if kind == 3 else ""
            parts.append(para(build_edged_line(rng), ppr=number))
        elif kind == 4:
            parts.append(para(icon("icon_key.png")) + f.p("뒤 글"))
        elif kind == 5:
            parts.append(para(build_edged_line(rng), ppr='<w:pStyle w:val="Heading2"/>'))
        elif kind == 6:
            parts.append(table(2, *(row(cell(para(build_edged_line(rng))), cell(para(build_edged_line(rng)))) for _ in range(2))))
        else:
            parts.append(para(f.make_drawing_run("photo2.png")) + para(f.run("그림 1. "), build_edged_line(rng)))
    return convert_body("".join(parts), numbering=NUMBERING)


def read_source(source: str) -> dict[str, BlockReading]:
    return read_blocks(build_doc_tree(parse_document(source), steps="clause"))


def read_letters(reading: BlockReading) -> list[tuple[str, bool, str]]:
    """글자마다 (글자, 취소선, 링크) — 우리가 둔 글은 뺀다."""
    letters = [(char, struck, address) for text, struck, address in reading.marks for char in text]
    text = "".join(char for char, _, _ in letters)
    gone = {index for found in STAND_INS.finditer(text) for index in range(*found.span())}
    return [letter for index, letter in enumerate(letters) if index not in gone]


def pick_swaps(source: str, rng: random.Random) -> dict[str, Swap]:
    names = sorted({*(f"icon:{key}" for key in re.findall(r":icon\[([^\]]+)\]", source)), *(f"asset:{name}" for name in re.findall(r"\(asset:(a-\w{8})\)", source))})
    choices = (Swap("drop"), Swap("drop"), Swap("drop"), Swap("missing"), Swap("icon", "goggles"), Swap("image", "a-abcdefgh"))
    return {name: rng.choice(choices if name.startswith("icon:") else (Swap("missing"), Swap("image", "a-abcdefgh"))) for name in names if rng.random() < 0.9}


@pytest.mark.parametrize("group", range(6))
@pytest.mark.parametrize("make", [lambda seed: convert(build_random_doc(seed).data), build_edged_doc], ids=["mixed", "edged"])
def test_random_documents_keep_every_letter_number_and_shape(make: Any, group: int, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(swaps_module, "_find_changed", refuse_changes)  # 되읽기가 고쳐 주기 전에 — 규칙만으로 처음부터 맞아야 한다
    swapped = 0
    for seed in range(group * 60, (group + 1) * 60):
        rng = random.Random(seed)
        for item in make(seed).sources:
            swaps = pick_swaps(item.text, rng)

            new = swap_media(item.text, item.lang, swaps).source

            swapped += new != item.text
            before, after = read_source(item.text), read_source(new)
            assert [name for name in before if name in after] == list(after), seed  # 새 블록이 없고 차례가 같다
            for name, reading in before.items():
                if name not in after:
                    assert (reading.kind, reading.text, reading.marker) == ("para", "", ""), (seed, name)  # 아이콘뿐이던 문단만 사라진다
                    continue
                found = after[name]
                assert read_letters(found) == read_letters(reading), (seed, name)
                assert (found.marker, found.depth) == (reading.marker, reading.depth), (seed, name)
                assert found.kind == reading.kind or {found.kind, reading.kind} == {"para", "figure"}, (seed, name)
                assert found.shape in (reading.shape, reading.shape[1:]), (seed, name)  # 머리가 아이콘뿐이던 표는 머리 없는 표가 된다
            assert not [issue for issue in check_dialect(parse_document(new)) if issue.severity == "block"], seed
            assert not [name for name, swap in swaps.items() if swap.kind in ("drop", "missing") and name.split(":", 1)[1] in new], seed
    assert swapped > 20


_find_changed = swaps_module._find_changed


def refuse_changes(*args: Any) -> set[str]:
    changed = _find_changed(*args)
    assert not changed, f"the first try already changed {sorted(changed)}"
    return set()
