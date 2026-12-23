"""Wrong-language text tests (D82 pair_wrong_lang) — the hole after a copy (D23) and the samples that must stay quiet."""

import pytest

from app.pairs import check_pairs
from app.pairs.wrong_lang import is_wrong_lang_text
from tests.pairs import FRONT_EN, FRONT_KO, check_bodies, list_found, make_side

KO_BODY = "# 목적 {#b-h001}\n\n원료를 천천히 칭량한다. {#b-p001}\n\n저울을 확인한다. {#b-p002}\n"


def test_the_hole_after_a_copy_edit_the_original_language_and_the_copy_warns() -> None:
    """Copy (D23) → fix a Korean paragraph with no numbers → the English copy still holds the old Korean. Before this rule: 0 issues."""
    ko_old = KO_BODY
    en_copy = ko_old  # 사본은 한국어 글 그대로(머리의 lang만 바뀐다)
    ko_new = ko_old.replace("원료를 천천히 칭량한다.", "원료를 빠르게 칭량한다.")

    from_en = [i for i in check_pairs(make_side("en", en_copy), make_side("ko", ko_new)) if i.code == "pair_wrong_lang"]
    from_ko = [i for i in check_pairs(make_side("ko", ko_new), make_side("en", en_copy)) if i.code == "pair_wrong_lang"]

    assert [(i.block_id, dict(i.args)) for i in from_en] == [("b-p001", {})]  # 번역 안 된 쪽에만 — 그 블록의 줄에, 안 고친 블록은 pair_same_text 몫
    assert from_ko == []


def test_before_the_edit_the_untranslated_copy_is_left_to_same_text() -> None:
    assert check_bodies(KO_BODY, KO_BODY) == [("pair_same_text", "warn", {})] * 3


def test_korean_side_without_hangul_and_three_english_words() -> None:
    assert check_bodies("Weigh the material slowly. {#b-p001}\n", "Weigh the material carefully. {#b-p001}\n") == [
        ("pair_wrong_lang", "warn", {})
    ]
    assert check_bodies("Weigh slowly. {#b-p001}\n", "Weigh carefully. {#b-p001}\n") == []  # 둘뿐이면 안 낸다


@pytest.mark.parametrize(
    ("ko", "en"),
    [
        ("SOP-QA-001 Rev. A {#b-p001}\n", "SOP-QA-001 Rev. B {#b-p001}\n"),  # 문서 번호 · 약어
        ("GMP QA FDA ISO {#b-p001}\n", "GMP QA FDA ISO GCP {#b-p001}\n"),  # 약어만
        ("Waters Alliance 2695 {#b-p001}\n", "Waters Alliance 2695 System {#b-p001}\n"),  # 장비 이름은 셋 아래
        ("N/A {#b-p001}\n", "N/A {#b-p001}\n"),
        ("Tris-HCl 10 mM, NaCl 150 mM, pH 7.4 {#b-p001}\n", "10 mM Tris-HCl, 150 mM NaCl, pH 7.4 {#b-p001}\n"),  # 단위와 화학식은 영어 낱말이 아니다
        ("30 {#b-p001}\n", "30.0 {#b-p001}\n"),
        ("용어 {#b-p001}\n", "Term {#b-p001}\n"),
        ("원료를 칭량한다. {#b-p001}\n", "Weigh the material (시) {#b-p001}\n"),  # 한 글자는 낱말이 아니다
    ],
)
def test_names_codes_and_abbreviations_stay_quiet(ko: str, en: str) -> None:
    assert check_bodies(ko, en) == []


def test_a_bilingual_table_stays_quiet_even_when_the_texts_differ() -> None:
    ko = "{#b-t001}\n| 용어 | 뜻 |\n|---|---|\n| 영점 Zero | 표시가 0인 상태 The display shows 0 |\n"
    en = "{#b-t001}\n| Term | Meaning |\n|---|---|\n| Zero 영점 | The display shows 0 표시가 0인 상태 |\n"

    assert check_bodies(ko, en) == []
    assert list_found(check_pairs(make_side("en", en), make_side("ko", ko))) == []


def test_a_table_with_mostly_hangul_in_the_english_side_warns() -> None:
    ko = "{#b-t001}\n| 용어 | 뜻 |\n|---|---|\n| 영점 | 표시가 0인 상태 |\n"
    en = "{#b-t001}\n| 용어 | 뜻 |\n|---|---|\n| Zero | 표시가 0인 상태이다 |\n"

    assert list_found(check_pairs(make_side("en", en), make_side("ko", ko))) == [("pair_wrong_lang", "warn", {})]


def test_one_untranslated_table_row_warns_however_many_latin_names_the_table_has() -> None:
    """장비 · 시약 표는 영어 이름이 많아 글자 몫으로는 번역이 안 된 것을 못 본다 — 머리 줄이 한국어 그대로면 낸다."""
    ko = "{#b-t001}\n| 장비명 | 모델 | 제조사 |\n|---|---|---|\n| 원심분리기 | Allegra X-30R | Beckman Coulter |\n"
    en = "{#b-t001}\n| 장비명 | 모델 | 제조사 |\n|---|---|---|\n| Centrifuge | Allegra X-30R | Beckman Coulter |\n"

    assert list_found(check_pairs(make_side("en", en), make_side("ko", ko))) == [("pair_wrong_lang", "warn", {})]


def test_decomposed_hangul_is_still_hangul() -> None:
    import unicodedata

    assert is_wrong_lang_text(unicodedata.normalize("NFD", "원료를 칭량한다"), "en")


def test_a_mixed_paragraph_with_a_hangul_word_on_the_english_side_warns() -> None:
    en = "Close the rotor cover. 설정 화면에서 속도를 입력한다. {#b-p001}\n"

    assert list_found(check_pairs(make_side("en", en), make_side("ko", "로터 커버를 닫는다. 속도를 입력한다. {#b-p001}\n"))) == [
        ("pair_wrong_lang", "warn", {})
    ]


def test_header_title_and_dept_are_checked_with_the_field() -> None:
    en = make_side("en", "").parsed.source.replace('title: "Weighing"', 'title: "원료 칭량 절차"').replace('dept: "QA"', 'dept: "품질 보증"') + "# Purpose {#b-h001}\n"
    ko = FRONT_KO.replace('title: "원료 칭량"', 'title: "Weigh the raw materials"') + "# 목적 {#b-h001}\n"
    from app.pairs import build_pair_side

    from_en = list_found(check_pairs(build_pair_side("en", en, steps="clause"), build_pair_side("ko", ko, steps="clause")))
    from_ko = list_found(check_pairs(build_pair_side("ko", ko, steps="clause"), build_pair_side("en", en, steps="clause")))

    assert from_en == [("pair_header_lang", "warn", {"field": "title"}), ("pair_header_lang", "warn", {"field": "dept"})]
    assert from_ko == [("pair_header_lang", "warn", {"field": "title"})]  # dept "품질보증"은 한국어 쪽에서는 맞는 언어


def test_header_copied_untranslated_warns_even_with_the_same_value() -> None:
    """사본 직후 — 영어 머리 title · dept가 한국어 그대로여도 낸다(머리에는 pair_same_text가 없다)."""
    from app.pairs import build_pair_side

    en = build_pair_side("en", FRONT_KO.replace("lang: ko", "lang: en") + "# Purpose {#b-h001}\n", steps="clause")
    ko = build_pair_side("ko", FRONT_KO + "# 목적 {#b-h001}\n", steps="clause")

    assert list_found(check_pairs(en, ko)) == [("pair_header_lang", "warn", {"field": "title"}), ("pair_header_lang", "warn", {"field": "dept"})]
    assert list_found(check_pairs(ko, en)) == []


def test_header_with_a_name_or_code_stays_quiet_even_when_the_same() -> None:
    from app.pairs import build_pair_side

    front_en = FRONT_EN.replace('title: "Weighing"', 'title: "SOP-QA-001 GMP"')
    front_ko = FRONT_KO.replace('title: "원료 칭량"', 'title: "SOP-QA-001 GMP"')

    assert check_pairs(build_pair_side("en", front_en + "x\n", steps="clause"), build_pair_side("ko", front_ko + "x\n", steps="clause")) == []


def test_header_is_not_read_when_a_header_is_broken() -> None:
    from app.pairs import build_pair_side

    broken = "---\ntitle: [\n---\n\n본문\n"
    en = build_pair_side("en", FRONT_EN.replace('title: "Weighing"', 'title: "칭량 절차"') + "x\n", steps="clause")

    assert [i.code for i in check_pairs(en, build_pair_side("ko", broken, steps="clause")) if i.code == "pair_header_lang"] == []


def test_a_one_letter_hangul_text_is_untranslated_only_without_latin_letters() -> None:
    """흐름도의 "예" · "끝"처럼 글 전체가 한글 한 글자 — 영어 글 속의 한 글자("(시)")는 전처럼 조용하다."""
    assert all(is_wrong_lang_text(text, "en") for text in ("예", "끝", "5 회", "끝."))
    assert not any(is_wrong_lang_text(text, "en") for text in ("Weigh the material (시)", "5 mL 을", "5", "→"))


def test_wrong_lang_text_predicate() -> None:
    assert is_wrong_lang_text("열 개씩", "en") and not is_wrong_lang_text("ten items", "en")
    assert is_wrong_lang_text("Weigh the sample now", "ko") and not is_wrong_lang_text("Weigh the sample 시료", "ko")
    assert not is_wrong_lang_text("anything", "fr")
