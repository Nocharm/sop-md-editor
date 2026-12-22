"""번역 짝 — 맞춘 짝과 비워 둔 자리, 물려받은 번호, "짝 확인"(D58 · D59). 문서는 pair_docs.py · number_cases.py · shapes.py."""

from collections.abc import Sequence

import pytest

from app.word.pairing import WINDOW, align
from tests.word import docx_factory as f
from tests.word.converting import convert, convert_body, get_source, list_issues, list_pair_issues, read_body, read_pairs
from tests.word.number_cases import CASES, NumberCase, build_case
from tests.word.pair_docs import build_doc, convert_doc, measure_pairs
from tests.word.shapes import build_shapes, row, table

SHAPES = {name: f"SHAPE_{name}.docx" for name in ("1_band_step_ko_then_en", "2_auto_number_interleaved", "3_ko_en_two_columns")}


def convert_lines(text: str, **options: object):  # type: ignore[no-untyped-def]  # noqa: ANN201
    return convert(build_case(NumberCase(text, "")), **options)


def list_checks(draft) -> list[tuple[str, str, int]]:  # type: ignore[no-untyped-def]  # noqa: ANN001
    """사람이 짝을 볼 조항 — (조항 제목의 표지, 글, 짝 없는 블록과 약한 짝의 수)."""
    assert all(item.level == "must" for item in draft.report if item.code == "pair_check")
    return [(item.block_id, item.text, item.count) for item in draft.report if item.code == "pair_check"]


# --- 다 옮긴 문서 ---


@pytest.mark.parametrize("name", [*SHAPES, "ko_en_alternating", "asis_interleaved", "demo_balance", "showcase_equipment", "showcase_tobe_sop", "tobe_wi", "wi_chapter_letters", "wi_front_tables"])
def test_a_fully_translated_document_has_no_blocking_pair_issue(name: str) -> None:
    """두 원문을 앱의 짝 검사로 재면 막는 것이 없다 — 표지 · 제목 번호 · 표 모양 · 아이콘 · 차례가 만들 때 같아진다."""
    draft = convert(build_shapes()[SHAPES[name]] if name in SHAPES else build_case(CASES[name]))

    assert [source.lang for source in draft.sources] == ["en", "ko"]
    assert [issue for issue in list_pair_issues(draft) if issue[1] == "block"] == []
    assert list_issues(draft) == []
    assert list_checks(draft) == []


def test_lines_follow_each_other_one_by_one_and_take_the_number_of_their_pair() -> None:
    draft = convert_doc("interleaved")

    assert read_pairs(draft) == [
        ("1 목적", "1 Purpose"),
        ("저울 사용 방법을 정한다.", "Describes how to use the balance."),
        ("2 준비", "2 Preparation"),
        ("전원을 켜고 30분 동안 예열한다.", "Switch on the balance and warm it up for 30 minutes."),
        ("부위 | 방법 | 시간 | 저울판 | 닦는다 | 5 min", "Part | Method | Time | Pan | Wipe | 5 min"),
        ("수평계의 기포를 가운데에 맞춘다.", "Center the bubble of the level indicator."),
        ("3 기록", "3 Records"),
        ("SOP-QA-0004 기록 관리", "SOP-QA-0004 Record management"),
        ("FRM-QA-0001", "FRM-QA-0001"),
    ]
    assert "- Describes how to use the balance." in read_body(draft, "en")  # 목록 표시도 앞 줄의 것
    assert list_checks(draft) == []


def test_paragraphs_grouped_by_language_are_paired_in_order() -> None:
    assert read_pairs(convert_doc("blockwise")) == [
        ("1 목적", "1 Purpose"),
        ("이 절차는 저울 사용 방법을 정한다.", "This procedure describes how to use the balance."),
        ("시험실의 모든 저울에 적용한다.", "It applies to all balances in the laboratory."),
        ("2 준비", "2 Preparation"),
        ("전원을 켜고 30분 동안 예열한다.", "Switch on the balance and warm it up for 30 minutes."),
        ("수평계의 기포를 가운데에 맞춘다.", "Center the bubble of the level indicator."),
        ("저울판을 닦는다.", "Wipe the pan."),
    ]


def test_a_line_that_holds_both_languages_becomes_a_pair() -> None:
    assert read_pairs(convert_doc("inline")) == [
        ("1 목적", "1 Purpose"),
        ("이 절차는 저울 사용 방법을 정한다.", "This procedure describes how to use the balance."),
        ("2 준비물", "2 Materials"),
        ("보안경", "Safety glasses"),
        ("마른 천", "Dry wipes"),
        ("3 준비", "3 Preparation"),
        ("전원을 켠다.", "Switch on the power."),
        ("START 단추를 누른다.", "Press the START button."),
    ]


def test_a_set_without_numbers_takes_them_from_the_other_set() -> None:
    draft = convert_doc("sets_numbered_once")

    assert [(ko, en) for ko, en in read_pairs(draft) if ko[:1].isdigit() or en[:1].isdigit()] == [("1 목적", "1 Purpose"), ("2 절차", "2 Procedure"), ("3 기록", "3 Records")]
    assert [issue for issue in list_pair_issues(draft) if issue[1] == "block"] == []


# --- 한쪽에만 있는 글 ---


def test_a_clause_in_one_language_only_stays_unpaired() -> None:
    """국문에만 있는 2.2의 글이 앞뒤 조항의 영문과 짝지어지지 않는다."""
    draft = convert_doc("sets_ko_en_missing")

    assert read_pairs(draft) == [
        ("1 목적", "1 Purpose"),
        ("이 절차는 시료의 무게를 재는 방법을 정한다.", "This procedure describes how to weigh a sample."),
        ("2 절차", "2 Procedure"),
        ("2.1 준비", "2.1 Preparation"),
        ("저울을 켜고 30분 동안 기다린다.", "Switch on the balance and wait for 30 minutes."),
        ("수평계를 확인한다.", "Check the level indicator."),
        ("2.2 청소", ""),
        ("저울판을 마른 천으로 닦는다.", ""),
        ("쓴 천을 지정된 통에 버린다.", ""),
        ("2.3 칭량", "2.3 Weighing"),
        ("시료를 저울판에 올린다.", "Place the sample on the pan."),
        ("3 기록", "3 Records"),
        ("기록은 5년 동안 보관한다.", "Keep the record for five years."),
        ("", "4 Attachments"),
        ("", "Attach the record sheet."),
    ]
    assert list_checks(draft) == [("b-0007", "2.2 청소", 3), ("b-0014", "4 Attachments", 2)]
    assert {issue for issue in list_pair_issues(draft) if issue[1] == "block"} == {("pair_missing", "block")}


def test_a_title_is_not_paired_with_the_first_sentence_of_the_other_set() -> None:
    """국문 세트의 제목은 머리 칸으로 갔고 영문 세트의 제목은 본문에 남았다 — 첫 조항 앞의 빈자리도 그 자리에서 알린다."""
    drafts = [convert(build_case(CASES[name])) for name in ("asis_separate", "ko_en_halves")]

    assert [sorted(read_pairs(draft)[:2])[0] for draft in drafts] == [("", "Synthetic filter change procedure"), ("", "Synthetic filter change")]
    assert [[count for _, _, count in list_checks(draft)] for draft in drafts] == [[2, 2], [1, 2]]
    assert [[text for _, text, _ in list_checks(draft)][1:] for draft in drafts] == [["7.4 Disposal"], ["2.3 Disposal"]]


@pytest.mark.parametrize(
    "text",
    [
        """
# 1 목적
저울 사용 방법을 정한다.
# 2 준비
전원을 켜고 30분 동안 예열한다.
수평계의 기포를 가운데에 맞춘다.
# 4 기록
값을 기록지에 적는다.
# 1 Purpose
Describes how to use the balance.
# 2 Preparation
Switch on the balance and warm it up for 30 minutes.
# 3 Cleaning
Wipe the pan with a dry cloth.
# 4 Records
Write the value on the record sheet.
""",
        """
# 1 목적
Purpose
저울 사용 방법을 정한다.
Describes how to use the balance.
# 2 준비
Preparation
전원을 켜고 30분 동안 예열한다.
Switch on the balance and warm it up for 30 minutes.
수평계의 기포를 가운데에 맞춘다.
# 3 Cleaning
Wipe the pan with a dry cloth.
# 4 기록
Records
값을 기록지에 적는다.
Write the value on the record sheet.
""",
        """
# 1 목적
Purpose
저울 사용 방법을 정한다.
Describes how to use the balance.
# 2 준비
Preparation
전원을 켜고 30분 동안 예열한다.
Switch on the balance and warm it up for 30 minutes.
청소 도구
# 3 Cleaning
Wipe the pan with a dry cloth.
# 4 기록
Records
값을 기록지에 적는다.
Write the value on the record sheet.
""",
    ],
    ids=["sets", "lines", "title_like_line"],
)
def test_a_line_and_a_clause_left_side_by_side_are_not_a_pair(text: str) -> None:
    """국문에만 있는 줄(2장)과 영문에만 있는 조항(3장)이 이웃한다 — 짝짓지 않고 두 조항을 다 알린다. 줄이 남의 조항으로 밀리면 2장은 멀쩡해 보인다."""
    draft = convert_lines(text)

    assert read_pairs(draft)[2:7] == [
        ("2 준비", "2 Preparation"), ("전원을 켜고 30분 동안 예열한다.", "Switch on the balance and warm it up for 30 minutes."), ("청소 도구" if "청소" in text else "수평계의 기포를 가운데에 맞춘다.", ""),
        ("", "3 Cleaning"), ("", "Wipe the pan with a dry cloth."),
    ]
    assert [(text, count) for _, text, count in list_checks(draft)] == [("2 준비", 1), ("3 Cleaning", 2)]


def test_tables_and_pictures_of_different_clauses_are_not_a_pair_either() -> None:
    """2장의 국문 표와 영문에만 있는 3장의 표 — 모양이 같아도 다른 표다."""
    texts = ("1 목적", "저울 사용 방법을 정한다.", "2 준비", "1 Purpose", "Describes how to use the balance.", "2 Preparation", "3 Cleaning")
    lines = {text: f.p(text, "Heading1" if text[0].isdigit() else "") for text in texts}
    grids = [table(2, row("부품", "수량"), row("받침", "하나")), table(2, row("Part", "Method"), row("Pan", "Wipe"))]

    draft = convert_body("".join(lines[text] for text in texts[:3]) + grids[0] + "".join(lines[text] for text in texts[3:]) + grids[1])

    assert read_pairs(draft)[2:] == [("2 준비", "2 Preparation"), ("부품 | 수량 | 받침 | 하나", ""), ("", "3 Cleaning"), ("", "Part | Method | Pan | Wipe")]


def test_an_english_title_over_a_korean_line_is_not_its_translation() -> None:
    """번호 물려받기는 번역 짝일 때만 — "9 Document Change History" 아래 본문이 제목이 되면 안 된다."""
    draft = convert_lines("""
# 1 목적
Purpose
저울 사용 방법을 정한다.
Describes how to use the balance.
# 2 범위
Scope
모든 시험실에 적용한다.
Applies to all laboratories.
# 9 Document Change History
개정 내용을 표에 적고 품질 부서의 확인을 받는다.
""")

    assert draft.layout == "interleaved"
    assert read_pairs(draft)[-2:] == [("", "9 Document Change History"), ("개정 내용을 표에 적고 품질 부서의 확인을 받는다.", "")]
    assert [text for _, text, _ in list_checks(draft)] == ["9 Document Change History"]


def test_a_missing_line_leaves_a_blank_instead_of_a_wrong_pair() -> None:
    """어느 줄이 빠졌는지 글만으로 모르는 짧은 목록 — 확실한 앞뒤만 맞추고 나머지는 비운다."""
    draft = convert_lines("""
# 1 준비물
@•0 보안경
@•0 장갑
@•0 안전화
@•0 마른 천
@•0 표준 분동
# 2 정리
저울판을 마른 천으로 닦는다.
# 1 Materials
@•0 Safety glasses
@•0 Gloves
@•0 Dry wipes
@•0 Check weights
# 2 Cleanup
Wipe the pan with a dry wipe.
""")

    truth = {"보안경": "Safety glasses", "장갑": "Gloves", "마른 천": "Dry wipes", "표준 분동": "Check weights"}
    items = [(ko, en) for ko, en in read_pairs(draft)[1:-2] if ko]
    assert [(ko, en) for ko, en in items if en and truth.get(ko) != en] == []
    assert ("안전화", "") in items
    assert [text for _, text, _ in list_checks(draft)] == ["1 준비물"]


def test_a_name_at_the_end_of_a_line_is_not_taken_for_its_translation() -> None:
    """번역이 다음 줄에 따로 있으면 이 줄의 영문은 이름이다 — 떼면 국문에서 이름이 빠지고 다음 줄은 짝을 잃는다."""
    draft = convert_lines("""
# 1 부품
Parts
로터 Fixed angle
Rotor: Fixed angle
# 2 점검
Check
로터를 돌려 본다.
Turn the rotor by hand.
로터의 금을 본다.
Look for cracks in the rotor.
""")

    assert draft.layout == "interleaved"
    assert read_pairs(draft)[1] == ("로터 Fixed angle", "Rotor: Fixed angle")
    assert list_checks(draft) == []


def test_an_untranslated_cell_leaves_its_line_alone() -> None:
    lines = [("덮개를 닫는다.", "Close the cover."), ("전원을 켠다.", "Switch on the power."), ("기록지에 서명한다.", ""), ("", "Return the key."), ("전원을 끈다.", "Switch off the power.")]

    draft = convert_body(table(2, row("국문", "English"), *(row(*line) for line in lines)))

    assert draft.layout == "columns"
    assert read_pairs(draft) == lines
    assert [count for _, _, count in list_checks(draft)] == [2]


def test_two_tables_of_different_shapes_are_not_forced_into_a_pair() -> None:
    """번역이 있는데 모양이 다른 표 — 하나를 두 쪽에 넣으면 다른 쪽 글이 사라진 것처럼 보인다."""
    grids = [table(2, row("부위", "방법"), row("저울판", "마른 천으로 닦는다.")), table(3, row("Part", "Method", "Time"), row("Pan", "Wipe with a dry cloth.", "5 min"))]
    lines = [f.p(text, "Heading1") for text in ("1 청소", "1 Cleaning")]
    more = "".join(f.p(text) for text in ("저울판을 비운다.", "Empty the pan.", "전원을 끈다.", "Switch off the power."))

    draft = convert_body("".join(lines) + more + "".join(grids))

    assert read_pairs(draft)[-2:] == [("부위 | 방법 | 저울판 | 마른 천으로 닦는다.", ""), ("", "Part | Method | Time | Pan | Wipe with a dry cloth. | 5 min")]
    assert [count for _, _, count in list_checks(draft)] == [2]


@pytest.mark.parametrize(
    ("line", "pairs", "count"),
    [
        ("탱크의 밸브 V-101을 잠그고 압력이 0.5 bar 아래인지 확인한다.", [("", "Put on the gloves."), ("탱크의 밸브 V-101을 잠그고 압력이 0.5 bar 아래인지 확인한다.", "")], 2),
        ("밸브를 2회 돌린다.", [("밸브를 2회 돌린다.", "Put on the gloves.")], 1),  # 차례로는 짝이라 맞춰 두지만 수가 다르다
    ],
)
def test_the_only_two_lines_left_in_a_clause_are_not_simply_taken_for_a_pair(line: str, pairs: list[tuple[str, str]], count: int) -> None:
    """양쪽에서 다른 줄이 하나씩 빠지면 남은 둘이 짝처럼 보인다 — 닮지 않았으면 비우고, 맞춰도 닮은 데가 모자라면 그 조항을 확인하게 한다."""
    draft = convert_lines(f"""
# 1 준비
{line}
# 2 정리
저울판을 닦는다.
# 3 기록
값을 기록한다.
# 1 Preparation
Put on the gloves.
# 2 Cleanup
Wipe the pan.
# 3 Records
Record the value.
""")

    assert read_pairs(draft)[1:-4] == pairs
    assert list_checks(draft) == [("b-0001", "1 준비", count)]


# --- 차례 맞춤 ---


def score_words(left: Sequence[str], right: Sequence[str]):  # type: ignore[no-untyped-def]  # noqa: ANN201
    return lambda i, j: None if left[i] == "x" or right[j] == "x" else 4.0 if left[i] == right[j] else -4.0


@pytest.mark.parametrize(
    ("left", "right", "pairs"),
    [
        ("", "", []),
        ("abc", "", []),
        ("abc", "abc", [(0, 0), (1, 1), (2, 2)]),
        ("abcd", "abd", [(0, 0), (1, 1), (3, 2)]),
        ("ab", "ba", []),  # 엇갈린 둘은 어느 쪽이 맞는지 모른다
        ("axb", "axb", [(0, 0), (2, 2)]),  # 짝일 수 없는 둘
        ("aab", "ab", [(2, 1)]),  # 같은 a 둘 — 어느 것인지 모른다
    ],
)
def test_align_keeps_only_pairs_it_is_sure_of(left: str, right: str, pairs: list[tuple[int, int]]) -> None:
    assert align(len(left), len(right), score_words(left, right)) == pairs


def test_align_goes_through_a_segment_longer_than_its_window() -> None:
    left = [str(number) for number in range(WINDOW * 3)]
    right = [text for text in left if int(text) % 7]

    pairs = align(len(left), len(right), score_words(left, right))

    assert pairs == [(int(text), index) for index, text in enumerate(right)]


def test_a_line_missing_near_the_end_of_a_window_does_not_shift_the_pairs_after_it() -> None:
    """창 끝에서는 뒤가 보이지 않아 어긋난 채로도 그럴듯하다 — 그 짝은 다음 창에서 다시 봐야 한다."""
    left = list(range(WINDOW * 2))
    right = [number for number in left if not WINDOW - 6 <= number < WINDOW - 3]

    pairs = align(len(left), len(right), lambda i, j: 4.0 if left[i] == right[j] else 1.0)

    assert [(left[i], right[j]) for i, j in pairs] == [(number, number) for number in right]


# --- 견딤 ---

NOISE_DOCS = (*SHAPES, "showcase_equipment", "showcase_tobe_sop", "tobe_wi", "wi_chapter_letters", "blockwise")


@pytest.mark.parametrize("by_clause", [False, True])
@pytest.mark.parametrize("name", NOISE_DOCS)
def test_pairs_survive_missing_translations(name: str, by_clause: bool) -> None:
    """다 옮긴 문서에서 다섯에 하나를 언어마다 따로 빼도 남은 참 짝을 거의 찾고, 틀린 짝은 드물며, 틀린 짝이 난 조항은 거의 모두 알린다."""
    data = build_shapes()[SHAPES[name]] if name in SHAPES else build_case(CASES[name]) if name in CASES else build_doc(name)

    counts = measure_pairs(data, 0.2, seeds=20, by_clause=by_clause)

    assert counts["total"] > 100
    assert counts["right"] >= 0.93 * counts["total"], dict(counts)
    assert counts["wrong"] <= 0.10 * counts["total"], dict(counts)
    assert counts["silent"] <= 0.02 * counts["total"], dict(counts)


def test_each_language_reads_well_alone() -> None:
    """번역이 빠져도 원문 하나하나는 온전하다 — 짝이 비면 다른 쪽에만 있을 뿐이다."""
    draft = convert_doc("sets_ko_en_missing")

    assert [line for line in read_body(draft, "ko").splitlines() if line.startswith("#")] == ["# 1 목적", "# 2 절차", "## 2.1 준비", "## 2.2 청소", "## 2.3 칭량", "# 3 기록"]
    assert "2.2" not in get_source(draft, "en")
