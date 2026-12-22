"""표시 바꾸기 — 아이콘 · 그림만 갈리고 글 · 번호 · 표 모양은 그대로인지. 손으로 고른 위험한 자리와, 무작위 Word 문서에서 바꾼 초안으로 본다."""

import random
import re

import pytest

from app.dialect import build_doc_tree, check_dialect, parse_document
from app.imports.swaps import Swap, swap_media
from app.word.markdown import PLACE_WORDS, _iter_readings, _Reading
from tests.word.converting import convert
from tests.word.random_docs import build_random_doc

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
        (f"# 1 {ICON} {{#b-0001}}\n", "# 1 — {#b-0001}\n"),  # 번호만 남으면 방언이 조항으로 읽지 않는다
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
    assert dict(ko.missing) == {"b-0001": 1, "b-0002": 1, "b-0003": 2}
    assert en.source.startswith("〔Insert the picture here〕 그림 1. 밸브 {#b-0001}")


def test_an_icon_becomes_another_icon_or_a_picture_and_the_table_columns_stay_straight() -> None:
    source = f"{{#b-0001}}\n| 표시              | 뜻   |\n| --- | --- |\n| {ICON} | 주의 |\n\n{ICON} {{#b-0002}}\n"

    linked = swap_media(source, "ko", {"icon:w-0123456789ab": Swap("icon", "goggles")}).source
    pictured = swap_media(source, "ko", {"icon:w-0123456789ab": Swap("image", "a-abcdefgh"), "asset:a-zzzzzzzz": Swap("missing")}).source

    assert linked == "{#b-0001}\n| 표시           | 뜻   |\n| -------------- | ---- |\n| :icon[goggles] | 주의 |\n\n:icon[goggles] {#b-0002}\n"
    assert build_doc_tree(parse_document(pictured))["blocks"][-1] == {"t": "figure", "line": 5, "id": "b-0002", "asset": "a-abcdefgh", "c": []}


def test_text_that_only_looks_like_a_mark_is_left_alone() -> None:
    source = f"글 \\![\\](asset:{PHOTO}) 와 :icon[goggles] {{#b-0001}}\n"

    assert swap_media(source, "ko", {f"asset:{PHOTO}": Swap("missing")}).source == source


# --- 무작위 문서 ---


def read_blocks(source: str) -> dict[str, _Reading]:
    return dict(_iter_readings(build_doc_tree(parse_document(source))["blocks"], 0, ""))


def read_letters(reading: _Reading) -> list[tuple[str, bool, str]]:
    """글자마다 (글자, 취소선, 링크) — 우리가 둔 글은 뺀다."""
    letters = [(char, struck, address) for text, struck, address in reading.marks for char in text]
    text = "".join(char for char, _, _ in letters)
    gone = {index for found in STAND_INS.finditer(text) for index in range(*found.span())}
    return [letter for index, letter in enumerate(letters) if index not in gone]


def pick_swaps(source: str, rng: random.Random) -> dict[str, Swap]:
    names = sorted({*(f"icon:{key}" for key in re.findall(r":icon\[([^\]]+)\]", source)), *(f"asset:{name}" for name in re.findall(r"\(asset:(a-\w{8})\)", source))})
    choices = (Swap("drop"), Swap("drop"), Swap("missing"), Swap("icon", "goggles"), Swap("image", "a-abcdefgh"))
    return {name: rng.choice(choices if name.startswith("icon:") else (Swap("missing"), Swap("image", "a-abcdefgh"))) for name in names if rng.random() < 0.9}


@pytest.mark.parametrize("group", range(6))
def test_random_documents_keep_every_letter_number_and_shape(group: int) -> None:
    swapped = 0
    for seed in range(group * 60, (group + 1) * 60):
        rng = random.Random(seed)
        for item in convert(build_random_doc(seed).data).sources:
            swaps = pick_swaps(item.text, rng)

            new = swap_media(item.text, item.lang, swaps).source

            swapped += new != item.text
            before, after = read_blocks(item.text), read_blocks(new)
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
