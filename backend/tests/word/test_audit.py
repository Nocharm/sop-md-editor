"""누락 대조와 보고 — 일부러 뺀 글 · 바꾼 수를 찾는지, 까닭이 있는 것만 봐주는지(D64)."""

import ast
import itertools
import pathlib
import re
from collections.abc import Iterable, Sequence
from dataclasses import replace

import pytest

from app.dialect import build_doc_tree, parse_document
from app.word import convert as convert_module
from app.word.audit import (
    MAX_ITEMS_PER_CODE,
    MAX_REPORT_CHARS,
    MUST,
    NOTE,
    REPORT_LEVELS,
    Unit,
    build_report,
    count_shown_objects,
    find_lost,
    list_units,
    list_word_texts,
    merge_units,
    rewrite_split_lines,
)
from app.word.reader import read_word
from app.word.text import OBJECT_MARK, Finding, InlineReader
from app.word.types import WordLimits
from tests.word import docx_factory as f
from tests.word.converting import convert, list_codes
from tests.word.number_cases import CASES, build_case
from tests.word.pair_docs import DOCS, build_doc
from tests.word.random_docs import build_random_doc
from tests.word.shapes import BULLET, CLAUSE, MEDIA, PAREN, STYLES, build_shapes, cell, icon, lists, order_nums, para, row, sup, table

ROOT = pathlib.Path(__file__).resolve().parents[2] / "app" / "word"


def find(raw: Sequence[str], shown: Sequence[str | tuple[str, str]], **options: object) -> list[str]:
    """shown은 원문에 보이는 줄 — 목록이면 (표시, 글), 제목이면 앞에 #."""
    units = [
        Unit(item.removeprefix("#"), f"b-{index}", is_heading=item.startswith("#")) if isinstance(item, str) else Unit(item[1], f"b-{index}", item[0])
        for index, item in enumerate(shown)
    ]
    return [text for text, _ in find_lost(raw, units, **options)]  # type: ignore[arg-type]


def test_the_same_text_twice_must_be_there_twice() -> None:
    assert find(["기록한다.", "값", "기록한다."], ["기록한다.", "값"]) == ["기록한다."]
    assert find(["기록한다.", "값", "기록한다."], ["기록한다.", "값", "기록한다."]) == []


@pytest.mark.parametrize(
    ("raw", "shown"),
    [
        (["1. 목적"], ["#1 목적"]), (["Chapter 2. 점검"], ["#2 점검"]), (["2.0 적용"], ["#2 적용"]), (["2.0", "적용"], ["#2 적용"]), (["Chapter 3."], ["#3 —"]), (["2."], [("2.", "—")]),  # 번호 모양만 바뀌었다
        (["점검"], ["6.1 점검"]), (["켠다."], ["a. 켠다."]), (["점검표"], ["Appendix 1. 점검표"]), (["① 켠다."], [("1.", "켠다.")]), (["2) 켠다."], [("2.", "켠다.")]), (["켠다."], [("2.", "켠다.")]), (["• 켠다."], [("-", "켠다.")]),
        (["5.1", "준비"], ["5.1 준비"]),  # 띠 표의 번호 칸과 제목 칸
        (["첫 줄 둘째 줄"], ["첫 줄", "둘째 줄"]), (["점검 >  10 분"], ["점검 >", "10 분"]),  # 문단 안 줄바꿈
        (["그림 1. 밸브", "Figure 1. Valve"], ["그림 1. 밸브 / Figure 1. Valve"]), (["시작", "7.1 확인"], ["〔도형: 시작 / 7.1 확인〕"]),
        (["온도 (°C)", "하한"], ["온도 (°C) / 하한"]),
    ],
)
def test_text_that_only_moved_or_changed_its_number_style_is_not_lost(raw: list[str], shown: list[str | tuple[str, str]]) -> None:
    assert find(raw, shown) == []


@pytest.mark.parametrize(
    ("raw", "shown", "lost"),
    [
        (["0.5 mL를 넣는다."], ["5 mL를 넣는다."], ["0.5 mL를 넣는다."]), (["-20 °C 이하"], ["20 °C 이하"], ["-20 °C 이하"]), (["-  20 °C 이하"], ["20 °C 이하"], ["-  20 °C 이하"]), (["2. 켠다."], [("3.", "켠다.")], ["2. 켠다."]),
        (["1.2", "81.2 kg"], ["81.2 kg"], ["1.2"]), (["5", "15 분"], ["15 분"], ["5"]), (["6.1 점검"], ["6.2 점검"], ["6.1 점검"]), (["5.1", "준비"], ["준비"], ["5.1"]),
        (["첫 줄 둘째 줄"], ["첫 줄"], ["첫 줄 둘째 줄"]), (["2. 5 °C에 둔다. 확인한다."], [("3.", "5 °C에 둔다."), "확인한다."], ["2. 5 °C에 둔다. 확인한다."]),
        (["가. 켠다."], ["켠다."], ["가. 켠다."]), (["Appendix 1 점검표"], ["1 점검표"], ["Appendix 1 점검표"]),  # "가항" · "부록 1"로 부르는 이름이다
        (["5.0 mL를 취한다."], [("5.", "mL를 취한다.")], ["5.0 mL를 취한다."]), (["5 mL를 취한다."], [("5.", "mL를 취한다.")], ["5 mL를 취한다."]), (["2.0 g"], ["2 g"], ["2.0 g"]),  # 값의 수는 번호가 아니다
        (["3.", "켠다."], [("4.", "켠다.")], ["3."]), (["2."], [("3.", "—")], ["2."]), (["Appendix 1.", "점검표"], ["#Appendix 2. 점검표"], ["Appendix 1."]), (["10⁶ CFU"], ["106 CFU"], ["10⁶ CFU"]),
        (["■ 적합 □ 부적합"], ["적합 부적합"], ["■ 적합 □ 부적합"]), (["○"], ["×"], ["○"]), (["≥ 95 %"], ["≤ 95 %"], ["≥ 95 %"]),
    ],
)
def test_a_changed_or_missing_number_or_sign_is_lost_text(raw: list[str], shown: list[str | tuple[str, str]], lost: list[str]) -> None:
    assert find(raw, shown) == lost


def test_dropped_text_is_forgiven_once_and_only_with_a_reason() -> None:
    assert find(["단계", "준비", "단계"], ["준비"], dropped=["단계"]) == ["단계"]


def test_a_number_written_twice_does_not_stand_in_for_a_lost_number_cell() -> None:
    assert find(["3", "점검"], ["#3 점검"]) == []
    assert find(["3", "점검"], ["#3 점검"], auto_numbered={"b-0"}) == ["3"]


def test_a_dropped_letter_does_not_take_the_line_of_another_text() -> None:
    assert find(["C", "밸브를 닫는다.", "B C"], [("3.", "밸브를 닫는다."), "B", "C"], dropped=["C"]) == []


def test_a_footnote_inside_the_line_must_be_there_too() -> None:
    assert find(["압력을 본다."], ["압력 (게이지 값)을 본다."], inserted=["게이지 값"]) == []
    assert find(["압력을 본다."], ["(게이지 값) 압력을 본다."], inserted=["게이지 값"]) == []
    assert find(["압력을 본다."], ["압력을 본다."], inserted=["게이지 값"]) == ["게이지 값"]
    assert find(["압력을 본다.", "값은 압력이다."], ["압력을 본다.", "값 (압력)은 압력이다."], inserted=["압력"]) == []  # 짧은 각주는 다른 글의 낱말이기도 하다


def test_the_texts_to_find_carry_what_only_word_showed() -> None:
    """Word가 찍던 번호 · 첨자 · 글 없는 번호 줄 — raw_texts에는 없다. 나무가 빠뜨린 문단은 raw_texts의 글로 남는다."""
    body = "".join([
        f.numbered("켠다.", PAREN), f.numbered("", PAREN), f.numbered("장갑", BULLET), para("10", sup("6"), " CFU"), table(2, row(cell(f.numbered("", CLAUSE)), "준비")), f.p("준비"),
    ])
    tree = read_word(f.build_docx(body, styles=STYLES, numbering=order_nums(lists())), WordLimits())

    assert list_word_texts(tree, InlineReader(tree, {})) == ["1) 켠다.", "2)", "장갑", "10⁶ CFU", "1.", "준비", "준비"]
    assert list_word_texts(replace(tree, body=tree.body[1:]), InlineReader(tree, {}))[-1] == "켠다."


def test_objects_are_counted_the_same_way_in_word_and_in_the_source() -> None:
    linked = f.make_drawing_run("photo1.png").replace("r:embed", "r:link")
    chart = "<w:r><w:pict><v:rect/></w:pict></w:r>"
    icons = para(icon("icon_safety.png"), "보안경 ", icon("icon_safety.png"))
    note = '<w:r><w:footnoteReference w:id="1"/></w:r>'
    body = para(f.make_drawing_run("photo1.png")) + icons + table(1, row(cell(para(icon("icon_key.png"))))) + para(linked) + para(chart) + para("본문", note)
    data = f.build_docx(body, styles=STYLES, media=MEDIA, footnotes=[para("각주 ", icon("icon_key.png"))])
    tree = read_word(data, WordLimits())

    objects, notes = InlineReader(tree, {}).count_objects(tree.body)
    shown = count_shown_objects(build_doc_tree(parse_document(convert(data).sources[0].text), steps="clause"))

    assert (sorted(objects.values()), notes) == ([1, 1, 2, 3], [f"각주 {OBJECT_MARK}"])  # 바깥에 연결된 그림 · 그래픽 · 각주 안의 못 읽는 그림은 이름이 ""
    assert objects == shown


def test_lost_text_points_at_the_block_before_it() -> None:
    units = [Unit("준비", "b-0001"), Unit("점검", "b-0002"), Unit("기록", "b-0003")]

    assert find_lost(["준비", "점검", "사라진 문장이다.", "기록"], units) == [("사라진 문장이다.", "b-0002")]


# --- 두 원문 ---


def test_two_sources_are_read_back_in_word_order() -> None:
    """한 문단에 줄을 바꿔 쓴 두 언어는 두 원문으로 갈라진 뒤에도 이웃해야 이어 볼 수 있다."""
    sides = {"en": [Unit("Close the valve.", "b-0001"), Unit("Record it.", "b-0002")], "ko": [Unit("밸브를 닫는다.", "b-0001"), Unit("기록한다.", "b-0002")]}

    units = merge_units(sides, {"ko:b-0001": 0, "en:b-0001": 1, "ko:b-0002": 2, "en:b-0002": 3})

    assert [(unit.block_id, unit.text) for unit in units] == [("ko:b-0001", "밸브를 닫는다."), ("en:b-0001", "Close the valve."), ("ko:b-0002", "기록한다."), ("en:b-0002", "Record it.")]
    assert find_lost(["밸브를 닫는다. Close the valve.", "기록한다. Record it."], units) == []
    assert find_lost(["밸브를 닫는다. Close the valve. Twice."], units) == [("밸브를 닫는다. Close the valve. Twice.", "ko:b-0001")]


@pytest.mark.parametrize("lang", ["ko", "en"])
@pytest.mark.parametrize(
    ("name", "text", "block_ids"),
    [
        ("sets_en_ko", "New document", {"ko": "b-0002", "en": "b-0002"}),  # 두 언어가 함께 쓰는 표
        ("ko_en_halves", "Synthetic filter change", {"ko": "b-0009", "en": "b-0001"}),  # 어느 세트의 것인지 몰라 두 세트에 둔 줄
    ],
)
def test_a_text_put_in_both_sources_must_be_in_each_of_them(name: str, text: str, block_ids: dict[str, str], lang: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """두 원문을 합쳐 보면 한쪽에서 사라진 글을 다른 쪽의 사본이 가린다 — 사라진 원문의 그 블록을 가리켜 알린다."""
    data = build_doc(name) if name in DOCS else build_case(CASES[name])

    def cut(sides: dict[str, list[Unit]], order: dict[str, int]) -> list[Unit]:
        return merge_units({side: [unit for unit in units if side != lang or unit.text != text] for side, units in sides.items()}, order)

    assert "text_lost" not in list_codes(convert(data))
    monkeypatch.setattr(convert_module, "merge_units", cut)

    assert [(item.lang, item.block_id, item.text) for item in convert(data).report if item.code == "text_lost"] == [(lang, block_ids[lang], text)]


def test_a_copy_does_not_stand_in_for_the_same_text_lost_elsewhere(monkeypatch: pytest.MonkeyPatch) -> None:
    """함께 쓰는 표의 "온도"가 두 원문에 하나씩 있어도, 본문의 "온도"가 사라진 것은 다른 일이다."""
    body = "".join(f.p(text, "Heading1" if text[0].isdigit() else "") for text in ("1 기준", "1 Limits", "아래 표를 본다.", "See the table below.", "온도", "Temperature", "값을 적는다.", "Write the value."))
    data = f.build_docx(body + table(2, row("온도", "25 °C")), styles=STYLES)

    def cut(sides: dict[str, list[Unit]], order: dict[str, int]) -> list[Unit]:
        return merge_units({side: [unit for unit in units if unit.block_id != "b-0003"] for side, units in sides.items()}, order)

    monkeypatch.setattr(convert_module, "merge_units", cut)

    assert sorted((item.text, item.count) for item in convert(data).report if item.code == "text_lost") == [("Temperature", 11), ("온도", 2)]


@pytest.mark.parametrize(
    ("text", "splits", "expected"),
    [
        ("1. 목적 / Purpose", {"목적 / Purpose": "목적 Purpose"}, "1. 목적 Purpose"),
        ("부위\n로터 (Rotor)", {"로터 (Rotor)": "로터 Rotor"}, "부위 로터 Rotor"),
        ("켠다. / On. 끈다. / Off.", {"켠다. / On.": "켠다. On.", "끈다. / Off.": "끈다. Off."}, "켠다. On. 끈다. Off."),
        ("적합 / 부적합", {"목적 / Purpose": "목적 Purpose"}, None),  # 가르지 않은 빗금은 그대로 견준다
    ],
)
def test_a_separator_dropped_while_splitting_is_forgiven_only_in_that_line(text: str, splits: dict[str, str], expected: str | None) -> None:
    assert list(rewrite_split_lines([text], splits).values()) == ([] if expected is None else [expected])


# --- 진짜 문서를 일부러 망가뜨리기 ---


def _damage(units: Sequence[Unit]) -> list[tuple[str, list[Unit]]]:
    """줄마다 — 통째로 빼기 · 숫자 하나 바꾸기 · 소수점 빼기 · 부호나 기호 하나 빼기 · 목록 번호 바꾸기 · 빼기."""
    out: list[tuple[str, list[Unit]]] = []
    for index, unit in enumerate(units):
        changed: list[Unit | None] = [None]
        if digit := re.search(r"[0-9]", unit.text):
            changed.append(replace(unit, text=unit.text[: digit.start()] + str((int(digit.group()) + 1) % 10) + unit.text[digit.end() :]))
        if point := re.search(r"\d\.\d", unit.text):
            changed.append(replace(unit, text=unit.text[: point.start() + 1] + unit.text[point.start() + 2 :]))
        if sign := re.search(r"[-−±≥≤~%°■□✓→]", unit.text):
            changed.append(replace(unit, text=unit.text[: sign.start()] + unit.text[sign.end() :]))
        if unit.label.rstrip(".").isdigit():
            changed.extend([replace(unit, label=f"{int(unit.label.rstrip('.')) + 1}."), replace(unit, label="")])
        out.extend((f"{unit} → {other}", [*units[:index], *([other] if other is not None else []), *units[index + 1 :]]) for other in changed)
    return out


@pytest.mark.parametrize("name", [*build_shapes(), *DOCS, "random"])
def test_every_line_taken_out_or_altered_is_noticed(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[list[str], list[Unit], dict[str, Iterable[str]]]] = []

    def remember(raw: Sequence[str], units: Sequence[Unit], **options: Iterable[str]) -> list[tuple[str, str]]:
        kept = {key: value if isinstance(value, set | dict) else list(value) for key, value in options.items()}
        seen.append((list(raw), list(units), kept))
        return find_lost(raw, units, **kept)  # type: ignore[arg-type]

    monkeypatch.setattr(convert_module, "find_lost", remember)
    for data in [build_random_doc(seed).data for seed in range(12)] if name == "random" else [build_doc(name) if name in DOCS else build_shapes()[name]]:
        convert(data)

    missed = []
    for raw, units, options in seen:
        assert find_lost(raw, units, **options) == []  # type: ignore[arg-type]
        words = set(itertools.chain.from_iterable(text.split() for text in [*raw, *options["inserted"]]))
        for what, damaged in _damage(units):
            unit, other = next((unit, other) for unit, other in itertools.zip_longest(units, damaged) if unit is not other)
            assert unit is not None
            if unit.block_id in options["auto_numbered"] and len(damaged) == len(units) and unit.text.partition(" ")[2] == other.text.partition(" ")[2]:
                continue  # 짝에게서 물려받은 번호 — Word의 그 줄에는 없다(번호가 어긋나면 짝 검사가 막는다)
            is_from_word = bool(words & {*unit.text.split(), unit.label, unit.label.rstrip("."), unit.label.replace(".", ")")})  # 우리가 넣은 줄표 · 자리 글은 Word에 없다
            mates = [other.text for other in units if other.block_id == unit.block_id]
            is_repeated = any(sum(part in text for text in mates) > 1 for part in unit.text.split(" / ")) and unit.label == ""  # 가로로 합친 머리 글은 열마다 되풀이된다
            if is_from_word and not is_repeated and not find_lost(raw, damaged, **options):  # type: ignore[arg-type]
                missed.append(what)
    assert missed == []


def test_a_clause_number_left_out_of_the_source_is_put_back_before_comparing() -> None:
    """조항 번호는 앱이 센다 — 쓰는 쪽이 적지 않았다고 넘긴 번호는 잃은 글이 아니지만, 넘기지 않은 번호는 여전히 잃은 글이다."""
    tree = build_doc_tree(parse_document("###### 세척 {#b-0001}\n\n1. 닦는다. {#b-0002}\n2. 말린다. {#b-0003}\n"), steps="clause")
    raw = ["5.3.1.1.1.1", "세척", "5.3.1.1.1.1.4 닦는다.", "2) 말린다."]
    numbers = {"b-0001": "5.3.1.1.1.1", "b-0002": "5.3.1.1.1.1.4"}

    assert find_lost(raw, list_units(tree, numbers)) == []
    assert [text for text, _ in find_lost([*raw, "5.3.1.1.1.1.5"], list_units(tree, numbers))] == ["5.3.1.1.1.1.5"]
    assert [text for text, _ in find_lost(raw, list_units(tree, {}))] == ["5.3.1.1.1.1", "5.3.1.1.1.1.4 닦는다."]


# --- 보고 ---


def test_must_items_come_first_and_notes_are_one_line_per_code() -> None:
    report = build_report([
        ("b-1", Finding("letter_list_plain", "a.")), ("b-2", Finding("textbox_placed", "주의")), ("b-3", Finding("letter_list_plain", "b.")), ("b-2", Finding("textbox_placed", "주의")),
    ])

    assert [(item.code, item.level, item.block_id, item.text, item.count) for item in report] == [
        ("textbox_placed", MUST, "b-2", "주의", 2), ("letter_list_plain", NOTE, "b-1", "a.", 2),
    ]


def test_report_text_is_short_and_one_code_cannot_flood_the_list() -> None:
    report = build_report([(f"b-{number}", Finding("text_lost", "긴 글 " * 100, 400)) for number in range(MAX_ITEMS_PER_CODE + 50)])

    assert len(report) == MAX_ITEMS_PER_CODE
    assert {len(item.text) for item in report} == {MAX_REPORT_CHARS}


def test_every_code_the_converter_uses_has_a_level_and_every_level_is_used() -> None:
    """코드를 더하고 무게를 잊으면 build_report가 KeyError로 죽는다 — 글자 그대로 쓴 코드를 소스에서 모아 견준다."""
    used: set[str] = set()
    for path in ROOT.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("Finding", "Dropped") and node.args:
                used |= {item.value for item in ast.walk(node.args[0]) if isinstance(item, ast.Constant) and isinstance(item.value, str)}
        if path.name == "convert.py":
            used |= set(re.findall(r'\("([a-z]+_[a-z_]+)", ', path.read_text(encoding="utf-8")))

    codes = {code for code in used if "_" in code}
    assert codes == set(REPORT_LEVELS)
