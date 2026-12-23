"""번호 대조(S9) — 조항 번호를 원문에 적지 않으니, Word와 다르게 세어지는 조항은 꼭 볼 것으로 · 꼴이 바뀐 목록과 새로 붙은 번호는 알림으로 나온다."""

import hashlib

import pytest

from app.dialect import parse_document
from app.dialect.numbers import number_clauses
from app.word.blocks import Block
from app.word.clauses import read_parts
from app.word.draft import ImportDraft
from app.word.renumbered import list_renumbered_clauses
from tests.word import docx_factory as f
from tests.word.converting import convert_body, get_source, list_codes, list_pair_issues, list_shown, read_body, read_word_numbers
from tests.word.pair_docs import convert_doc
from tests.word.random_docs import build_random_doc
from tests.word.shapes import ALPHA, MEDIA, PAREN, STYLES, build_shapes, cl, icon, lists, order_nums, para, row, table


def list_changes(*pairs: tuple[str, str]) -> list[tuple[str, int]]:
    """(Word의 번호, 센 번호 — 없으면 "")들 → (뭉치의 글, 조항 수)."""
    blocks = [(f"b-{index}", Block("heading", parts=read_parts(word) or ())) for index, (word, _) in enumerate(pairs)]
    shown = {f"b-{index}": own for index, (_, own) in enumerate(pairs)}
    return [(finding.text, finding.count) for _, finding in list_renumbered_clauses(blocks, shown)]


def list_reports(draft: ImportDraft) -> list[tuple[str, str, str, int]]:
    return [(item.code, item.lang, item.text, item.count) for item in draft.report if item.code in ("clause_renumbered", "number_restyled", "number_added")]


def heads(*lines: str) -> str:
    """"5.3 세척" → 그 마디 수의 제목 스타일."""
    return "".join(f.p(line, f"Heading{line.split(' ')[0].count('.') + 1}") for line in lines)


def title(text: str, level: int = 1) -> str:
    """번호 없는 제목 스타일."""
    return f.p(text, f"Heading{level}")


def list_unnumbered(source: str) -> list[str]:
    """번호 없음 표시가 달린 제목의 글."""
    return [line.split(" {#")[0].lstrip("# ") for line in source.split("\n") if line.endswith(" .no-number}")]


# --- 달라진 조항을 뭉치로 ---


def test_clauses_that_keep_their_number_are_not_reported() -> None:
    assert list_changes(("1", "1"), ("1.1", "1.1"), ("2", "2")) == []


def test_clauses_after_a_gap_are_one_entry_with_the_first_of_them() -> None:
    assert list_changes(("5", "5"), ("5.1", "5.1"), ("5.3", "5.2"), ("5.4", "5.3"), ("6", "6")) == [("5.3 → 5.2", 2)]


def test_clauses_after_a_number_used_twice_are_one_entry() -> None:
    assert list_changes(("1", "1"), ("1.1", "1.1"), ("1.1", "1.2"), ("1.2", "1.3")) == [("1.1 → 1.2", 2)]


def test_a_clause_that_only_follows_the_one_above_is_counted_with_it() -> None:
    """장 하나가 밀리면 그 아래가 모두 밀린다 — 조항마다 한 줄씩이면 정작 볼 곳이 묻힌다."""
    assert list_changes(("1", "1"), ("3", "2"), ("3.1", "2.1"), ("3.1.1", "2.1.1"), ("3.2", "2.2"), ("4", "3"), ("4.1", "3.1")) == [("3 → 2", 6)]


def test_a_gap_below_a_moved_clause_is_an_entry_of_its_own() -> None:
    assert list_changes(("3", "2"), ("3.1", "2.1"), ("3.4", "2.2"), ("3.5", "2.3"), ("4", "3")) == [("3 → 2", 3), ("3.4 → 2.2", 2)]


def test_a_new_entry_starts_after_a_clause_that_is_right_again() -> None:
    assert list_changes(("1.2", "1.1"), ("1.2", "1.2"), ("1.4", "1.3")) == [("1.2 → 1.1", 1), ("1.4 → 1.3", 1)]


def test_clauses_without_the_clause_above_them() -> None:
    assert list_changes(("7.1", "1.1"), ("7.2", "1.2"), ("7.2.1", "1.2.1")) == [("7.1 → 1.1", 3)]


def test_clauses_that_have_no_number_any_more_are_one_entry_with_those_below() -> None:
    assert list_changes(("1", "1"), ("1.1", ""), ("1.1.1", ""), ("1.2", ""), ("2", "2"), ("2.1", "2.1")) == [("1.1 → —", 3)]


# --- 바꾼 문서에서 ---


def test_the_report_points_at_the_first_clause_that_moved() -> None:
    draft = convert_body(heads("1 목적", "2 절차", "2.1 준비", "2.3 세척", "2.4 건조", "2.4.1 확인", "4 기록"))

    assert [(item.code, item.level, item.lang, item.text, item.count) for item in draft.report] == [
        ("clause_renumbered", "must", "ko", "2.3 → 2.2", 3), ("clause_renumbered", "must", "ko", "4 → 3", 1),
    ]
    first = draft.report[0].block_id
    assert f"## 세척 {{#{first}}}" in get_source(draft).split("\n")
    assert "text_lost" not in list_codes(draft)  # 번호는 원문에 없지만 잃은 글이 아니다


def test_each_source_is_told_about_its_own_clauses() -> None:
    """국문에만 있는 2.2 때문에 영문만 밀리면 두 언어의 번호가 갈린다. 둘이 같게 밀렸어도 한 언어를 빼고 넣을 수 있어 원문마다 알린다."""
    assert list_reports(convert_doc("sets_ko_en_missing")) == [("clause_renumbered", "en", "2.3 → 2.2", 1)]

    ko, en = ("1 목적", "저울 사용 방법을 정한다.", "3 준비", "전원을 켠다."), ("1 Purpose", "Describes how to use the balance.", "3 Preparation", "Switch on the power.")
    both = convert_body("".join(f.p(line, "Heading1" if line[0].isdigit() else "") for line in (*ko, *en)))
    assert list_reports(both) == [("clause_renumbered", "en", "3 → 2", 1), ("clause_renumbered", "ko", "3 → 2", 1)]


def test_a_list_that_goes_on_with_the_clause_number_is_a_note() -> None:
    body = heads("1 준비") + f.numbered("켠다.", PAREN) + f.numbered("끈다.", PAREN) + f.p("본문이다.") + f.p("① 밸브를 연다.") + f.p("② 밸브를 닫는다.")

    assert list_reports(convert_body(body)) == [("number_restyled", "", "1) → 1.1 · ① → 1.3", 4)]


@pytest.mark.parametrize(("steps", "expected"), [("clause", [("number_restyled", "", "1. → 1.1", 2)]), ("plain", [])])
def test_the_rules_of_the_kind_that_was_read_decide_how_a_list_is_counted(steps: str, expected: list[tuple[str, str, str, int]]) -> None:
    body = heads("1 준비") + f.p("1. 켠다.") + f.p("2. 끈다.")
    other = {"clause": "plain", "plain": "clause"}[steps]

    draft = convert_body(body, file_name="SOP-QA-0101 저울.docx", steps={"SOP": steps, "WI": other})
    assert (list_reports(draft), read_body(draft)) == (expected, "# 준비\n\n1. 켠다.\n2. 끈다.")  # 원문은 어느 쪽이든 같다


def test_the_look_of_a_chapter_number_is_a_note_when_its_value_stays() -> None:
    body = table(2, row("Chapter 1. 준비", ""), row("A", "켠다.")) + heads("2.0 기록")

    assert list_reports(convert_body(body, file_name="WI-QA-0101 저울.docx")) == [("number_restyled", "", "Chapter 1. → 1 · A → 1.1 · 2.0 → 2", 3)]


# --- Word에서 번호가 없던 제목 ---


def test_titles_stay_without_a_number_where_others_of_their_level_have_one() -> None:
    """WI의 부분 제목 · 부록 · 조항 사이의 안내 제목 — 세면 그 뒤의 번호가 모두 밀린다. 그 아래 목록은 이을 번호가 없어 1부터다."""
    draft = convert_body(
        title("Instruction") + heads("1 준비", "1.1 장갑") + title("주의 사항", 2) + f.numbered("본다.", PAREN) + heads("1.2 세척", "2 기록") + title("부록 1. 점검표")
    )

    assert list_shown(get_source(draft)) == ["Instruction", "1 준비", "1.1 장갑", "주의 사항", "본다.", "1.2 세척", "2 기록", "부록 1. 점검표"]
    assert list_unnumbered(get_source(draft)) == ["Instruction", "주의 사항", "부록 1. 점검표"]
    assert list_reports(draft) == [("number_restyled", "", "1) → 1", 1)]


def test_titles_get_a_number_where_none_of_their_level_has_one_and_it_is_said() -> None:
    """번호 없이 쓴 문서도 회사 양식대로 번호를 갖는다 — 단계마다 따로 본다."""
    plain = convert_body(title("목적") + f.p("정한다.") + title("절차") + f.p("켠다."))
    below = convert_body(heads("1 준비") + title("장갑", 2) + title("안경", 2) + heads("2 세척"))

    assert (list_shown(get_source(plain)), list_reports(plain)) == (["1 목적", "정한다.", "2 절차", "켠다."], [("number_added", "", "목적", 2)])
    assert (list_shown(get_source(below)), list_reports(below)) == (["1 준비", "1.1 장갑", "1.2 안경", "2 세척"], [("number_added", "", "장갑", 2)])


@pytest.mark.parametrize(
    ("body", "shown"),
    [
        (heads("1 목적") + title("절차") + heads("2.1 준비", "2.2 세척", "3 기록"), ["1 목적", "2 절차", "2.1 준비", "2.2 세척", "3 기록"]),
        (title("절차") + heads("1.1 준비", "1.2 세척", "2 기록"), ["1 절차", "1.1 준비", "1.2 세척", "2 기록"]),
    ],
    ids=["in the middle", "the first chapter"],
)
def test_a_title_whose_clauses_carry_its_number_is_counted(body: str, shown: list[str]) -> None:
    """번호를 잃은 장 — 번호 없음으로 두면 그 아래의 조항까지 번호를 잃는다."""
    draft = convert_body(body)

    assert (list_shown(get_source(draft)), list_reports(draft)) == (shown, [("number_added", "", "절차", 1)])


def test_a_title_inside_a_clause_goes_down_so_that_the_clauses_go_on() -> None:
    """앞 조항의 하위 조항이 제목 뒤에 이어진다 — 같은 단계로 두면 하위 조항이 번호 없는 제목의 아래가 되어 번호를 잃는다. 제목을 다른 언어로 한 번 더 쓴 문서가 그렇다."""
    twice = convert_body(heads("1 Purpose") + title("목적") + heads("1.1 정한다", "1.2 쓴다", "2 Scope") + title("범위") + heads("2.1 시험실이다"), layout="ko_only")
    note = convert_body(heads("1 준비", "1.1 장갑") + title("주의 사항", 2) + heads("1.1.1 고른다", "1.1.2 낀다", "1.2 세척"))

    assert list_shown(get_source(twice)) == ["1 Purpose", "목적", "1.1 정한다", "1.2 쓴다", "2 Scope", "범위", "2.1 시험실이다"]
    assert "### 주의 사항 {.no-number}\n\n### 고른다" in read_body(note) and list_shown(get_source(note))[-3:] == ["1.1.1 고른다", "1.1.2 낀다", "1.2 세척"]
    assert list_reports(twice) == list_reports(note) == []


def test_a_title_has_a_number_in_both_languages_or_in_neither() -> None:
    """영문에는 장 제목이 없어 그 언어만 보면 세는 제목이다 — 두 언어가 갈리면 짝 검사가 확정을 막는다."""
    lines = [title("작업 지시"), title("Instruction"), heads("1 준비"), f.p("전원을 켠다."), f.p("Switch on the power."), heads("2 기록"), f.p("값을 적는다."), f.p("Write the value.")]
    draft = convert_body("".join(lines), layout="interleaved")

    assert [list_unnumbered(get_source(draft, lang)) for lang in ("ko", "en")] == [["작업 지시"], ["Instruction"]]
    assert "pair_heading_number" not in dict(list_pair_issues(draft))


def test_a_title_goes_down_in_both_languages_or_in_neither() -> None:
    """영문에는 그 아래의 조항이 없어 그 언어만 보면 제자리에 둘 제목이다."""
    lines = [heads("1 준비", "1 Preparation"), title("주의 사항"), title("Cautions"), heads("1.1 장갑을 낀다"), f.p("값을 적는다."), f.p("Write the value.")]
    draft = convert_body("".join(lines), layout="interleaved")

    assert [read_body(draft, lang).split("\n\n")[1] for lang in ("ko", "en")] == ["## 주의 사항 {.no-number}", "## Cautions {.no-number}"]
    assert "pair_heading" not in dict(list_pair_issues(draft))


def test_letters_stay_text_and_are_not_counted() -> None:
    assert list_reports(convert_body(heads("1 준비") + f.numbered("전원", ALPHA))) == []


# --- 일곱 마디부터 ---


DEEP = "".join(cl(level, f.run(f"{level + 1}단")) for level in range(6))


def test_a_deep_clause_keeps_its_number_as_a_step() -> None:
    body = DEEP + cl(6, f.run("7단")) + cl(7, f.run("8단")) + cl(6, f.run("다시 7단"))
    draft, numbers = read_word_numbers(f.build_docx(body, styles=STYLES, numbering=order_nums(lists())))

    counted = {line.block_id: line.label for line in number_clauses(parse_document(get_source(draft)))}
    assert list(numbers["ko"].values())[-3:] == ["1.1.1.1.1.1.1", "1.1.1.1.1.1.1.1", "1.1.1.1.1.1.2"]
    assert counted == numbers["ko"] and list_reports(draft) == []


def test_a_list_before_a_deep_clause_takes_its_number() -> None:
    body = DEEP + f.numbered("먼저 온 단계", PAREN) + f.p("본문이다.") + cl(6, f.run("7단"))

    assert list_reports(convert_body(body)) == [("clause_renumbered", "ko", "1.1.1.1.1.1.1 → 1.1.1.1.1.1.2", 1), ("number_restyled", "", "1) → 1.1.1.1.1.1.1", 1)]


def test_a_deep_clause_is_a_plain_one_where_steps_are_plain() -> None:
    draft = convert_body(DEEP + cl(6, f.run("7단")), steps={"SOP": "plain"})

    assert list_reports(draft) == [("clause_renumbered", "ko", "1.1.1.1.1.1.1 → 1", 1)]


def test_a_why_below_a_deep_clause_is_a_box_like_in_any_step() -> None:
    why = para(icon("icon_key.png"), " 압력을 먼저 낮춘다.")

    body = read_body(convert_body(DEEP + cl(6, f.run("7단")) + why, icons={hashlib.sha256(MEDIA["icon_key.png"]).hexdigest(): "why"}))
    assert body.split("\n\n", 6)[6] == "1. 7단\n\n   :::why\n   압력을 먼저 낮춘다.\n   :::"


# --- 어떤 문서에서도 ---


@pytest.mark.parametrize("steps", ["clause", "plain"])
def test_every_number_of_word_is_the_counted_one_or_is_reported(steps: str) -> None:
    """무작위 문서와 꼴 일곱 — 번호가 다른 조항의 수가 보고의 수와 같다. 조용히 바뀐 번호가 없다."""
    moved_docs = 0
    for name, data in [*build_shapes().items(), *((str(seed), build_random_doc(seed).data) for seed in range(80))]:
        draft, numbers = read_word_numbers(data, layout="ko_only", steps={"SOP": steps, "WI": steps})
        counted = {line.block_id: line.label for line in number_clauses(parse_document(get_source(draft)), steps=steps)}
        moved = sum(counted.get(block_id) != number for block_id, number in numbers["ko"].items())
        assert sum(count for code, *_, count in list_reports(draft) if code == "clause_renumbered") == moved, name
        moved_docs += moved > 0
    assert moved_docs > 10
