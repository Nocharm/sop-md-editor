"""누락 대조와 보고 — 일부러 뺀 글 · 바꾼 수를 찾는지, 까닭이 있는 것만 봐주는지(D64)."""

import ast
import itertools
import pathlib
import re
from collections.abc import Sequence
from dataclasses import replace

import pytest

from app.word import convert as convert_module
from app.word.audit import MAX_ITEMS_PER_CODE, MAX_REPORT_CHARS, MUST, NOTE, REPORT_LEVELS, Unit, build_report, find_lost, merge_units, rewrite_split_lines
from app.word.text import Finding
from tests.word.converting import convert
from tests.word.pair_docs import DOCS, build_doc
from tests.word.random_docs import build_random_doc
from tests.word.shapes import build_shapes

ROOT = pathlib.Path(__file__).resolve().parents[2] / "app" / "word"


def find(raw: Sequence[str], shown: Sequence[str | tuple[str, str]], **options: object) -> list[str]:
    """shown은 원문에 보이는 줄 — 목록이면 (표시, 글)."""
    units = [Unit(item, f"b-{index}") if isinstance(item, str) else Unit(item[1], f"b-{index}", item[0]) for index, item in enumerate(shown)]
    return [text for text, _ in find_lost(raw, units, **options)]  # type: ignore[arg-type]


def test_the_same_text_twice_must_be_there_twice() -> None:
    assert find(["기록한다.", "값", "기록한다."], ["기록한다.", "값"]) == ["기록한다."]
    assert find(["기록한다.", "값", "기록한다."], ["기록한다.", "값", "기록한다."]) == []


@pytest.mark.parametrize(
    ("raw", "shown"),
    [
        (["1. 목적"], ["1 목적"]), (["Chapter 2. 점검"], ["2 점검"]), (["2.0 적용"], ["2 적용"]), (["Chapter 3."], ["3 —"]),  # 번호 모양만 바뀌었다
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
        (["■ 적합 □ 부적합"], ["적합 부적합"], ["■ 적합 □ 부적합"]), (["○"], ["×"], ["○"]), (["≥ 95 %"], ["≤ 95 %"], ["≥ 95 %"]),
    ],
)
def test_a_changed_or_missing_number_or_sign_is_lost_text(raw: list[str], shown: list[str | tuple[str, str]], lost: list[str]) -> None:
    assert find(raw, shown) == lost


def test_dropped_text_is_forgiven_once_and_only_with_a_reason() -> None:
    assert find(["단계", "준비", "단계"], ["준비"], dropped=["단계"]) == ["단계"]


def test_an_auto_number_does_not_stand_in_for_a_lost_number_cell() -> None:
    assert find(["3", "점검"], ["3 점검"]) == []
    assert find(["3", "점검"], ["3 점검"], auto_numbered={"b-0"}) == ["3"]


def test_a_footnote_inside_the_line_must_be_there_too() -> None:
    assert find(["압력을 본다."], ["압력 (게이지 값)을 본다."], inserted=["게이지 값"]) == []
    assert find(["압력을 본다."], ["압력을 본다."], inserted=["게이지 값"]) == ["게이지 값"]


def test_lost_text_points_at_the_block_before_it() -> None:
    units = [Unit("준비", "b-0001"), Unit("점검", "b-0002"), Unit("기록", "b-0003")]

    assert find_lost(["준비", "점검", "사라진 문장이다.", "기록"], units) == [("사라진 문장이다.", "b-0002")]


# --- 두 원문 ---


def test_two_sources_are_read_back_in_word_order() -> None:
    """한 문단에 줄을 바꿔 쓴 두 언어는 두 원문으로 갈라진 뒤에도 이웃해야 이어 볼 수 있다."""
    sides = {"en": [Unit("Close the valve.", "b-0001"), Unit("Record it.", "b-0002")], "ko": [Unit("밸브를 닫는다.", "b-0001"), Unit("기록한다.", "b-0002")]}

    units = merge_units(sides, {"ko:b-0001": 0, "en:b-0001": 1, "ko:b-0002": 2, "en:b-0002": 3}, set())

    assert [(unit.block_id, unit.text) for unit in units] == [("ko:b-0001", "밸브를 닫는다."), ("en:b-0001", "Close the valve."), ("ko:b-0002", "기록한다."), ("en:b-0002", "Record it.")]
    assert find_lost(["밸브를 닫는다. Close the valve.", "기록한다. Record it."], units) == []
    assert find_lost(["밸브를 닫는다. Close the valve. Twice."], units) == [("밸브를 닫는다. Close the valve. Twice.", "ko:b-0001")]


def test_a_block_put_in_both_sources_counts_once() -> None:
    """두 원문의 사본이 다른 자리에서 사라진 같은 글을 가려 주면 안 된다."""
    cells = [Unit("온도", "b-0001", cell=0), Unit("25 °C", "b-0001", cell=1)]

    units = merge_units({"en": cells, "ko": cells}, {"ko:b-0001": 0, "en:b-0001": 0}, {"b-0001"})

    assert [unit.block_id for unit in units] == ["ko:b-0001"] * 2
    assert find_lost(["온도", "25 °C", "온도"], units) == [("온도", "ko:b-0001")]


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
    assert list(rewrite_split_lines([text], splits, {}).values()) == ([] if expected is None else [expected])


# --- 진짜 문서를 일부러 망가뜨리기 ---


def _damage(units: Sequence[Unit]) -> list[tuple[str, list[Unit]]]:
    """줄마다 — 통째로 빼기 · 숫자 하나 바꾸기 · 소수점 빼기 · 부호나 기호 하나 빼기."""
    out: list[tuple[str, list[Unit]]] = []
    for index, unit in enumerate(units):
        changed = [None]
        if digit := re.search(r"[0-9]", unit.text):
            changed.append(unit.text[: digit.start()] + str((int(digit.group()) + 1) % 10) + unit.text[digit.end() :])
        if point := re.search(r"\d\.\d", unit.text):
            changed.append(unit.text[: point.start() + 1] + unit.text[point.start() + 2 :])
        if sign := re.search(r"[-−±≥≤~%°■□✓→]", unit.text):
            changed.append(unit.text[: sign.start()] + unit.text[sign.end() :])
        out.extend((f"{unit.text!r} → {text!r}", [*units[:index], *([replace(unit, text=text)] if text is not None else []), *units[index + 1 :]]) for text in changed)
    return out


@pytest.mark.parametrize("name", [*build_shapes(), *DOCS, "random"])
def test_every_line_taken_out_or_altered_is_noticed(name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[list[str], list[Unit], dict[str, object]]] = []

    def remember(raw: Sequence[str], units: Sequence[Unit], **options: object) -> list[tuple[str, str]]:
        kept = {key: value if isinstance(value, dict | set) else list(value) for key, value in options.items()}  # type: ignore[call-overload]
        seen.append((list(raw), list(units), kept))
        return find_lost(raw, units, **kept)  # type: ignore[arg-type]

    monkeypatch.setattr(convert_module, "find_lost", remember)
    for data in [build_random_doc(seed).data for seed in range(12)] if name == "random" else [build_doc(name) if name in DOCS else build_shapes()[name]]:
        convert(data)

    missed = []
    for raw, units, options in seen:
        assert find_lost(raw, units, **options) == []  # type: ignore[arg-type]
        words = set(itertools.chain.from_iterable(text.split() for text in [*raw, *options["inserted"]]))  # type: ignore[misc]
        texts = [unit.text for unit in units]
        for what, damaged in _damage(units):
            changed = next(unit for unit, other in itertools.zip_longest(units, damaged) if unit != other)
            assert changed is not None
            is_from_word = bool(words & set(changed.text.split()))
            is_repeated = any(sum(part in text for text in texts) > 1 for part in changed.text.split(" / "))  # 가로로 합친 머리 글은 열마다 되풀이된다
            if changed.block_id not in options["auto_numbered"] and is_from_word and not is_repeated and not find_lost(raw, damaged, **options):  # type: ignore[operator, arg-type]
                missed.append(what)
    assert missed == []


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
