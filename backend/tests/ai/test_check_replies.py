"""번역 확인의 답 보기(순수) — 열쇠 · 판정 · 말한 낱말이 그 글에 있는지 · 까닭을 글로만."""

import time

import pytest

from app.ai.check_replies import MAX_NOTE_CHARS, ReadVerdict, clean_note, find_shifted, find_word, read_check_items, read_verdict

KEYS = {"k47", "r08"}


def test_items_are_read_by_key_and_a_missing_key_is_not_a_problem() -> None:
    assert read_check_items({"items": [{"key": " K47 ", "verdict": "ok"}]}, KEYS) == {"k47": {"key": " K47 ", "verdict": "ok"}}
    assert read_check_items({"items": []}, KEYS) == {}
    assert read_check_items({}, KEYS) == {}  # items가 없는 답은 아무것도 안 본 것이다


@pytest.mark.parametrize(
    "items",
    [
        [{"key": "zz9", "verdict": "ok"}],  # 보내지 않은 열쇠
        [{"key": "k47", "verdict": "ok"}, {"key": "k47", "verdict": "meaning"}],  # 겹친 열쇠
        [{"key": "k47", "verdict": "ok"}, "r08"],  # 객체가 아닌 항목
        [{"verdict": "ok"}],  # 열쇠가 없음
    ],
)
def test_a_mixed_up_answer_is_none_so_that_everything_is_asked_again(items: list[object]) -> None:
    assert read_check_items({"items": items}, KEYS) is None


def test_a_verdict_is_one_of_three_and_ok_carries_nothing() -> None:
    assert read_verdict({"verdict": " OK ", "en": "30 hours", "note_en": "x"}, "30 hours", "30분") == ReadVerdict("ok")
    assert read_verdict({"verdict": "maybe"}, "a", "b") is None
    assert read_verdict({"verdict": None}, "a", "b") is None
    assert read_verdict({}, "a", "b") is None
    assert read_verdict({"verdict": "missing"}, "a", "b") == ReadVerdict("missing")  # 낱말 · 까닭이 없어도 의심은 의심이다


def test_a_word_must_be_in_its_own_text() -> None:
    assert find_word("30  hours", "within 30 hours") == "30 hours"  # 빈칸을 모아 견준다
    assert find_word("30분", "within 30 hours") == ""  # 다른 쪽 글의 낱말
    assert find_word("x" * 300, "x" * 300) == ""  # 길이 상한
    assert find_word(None, "a") == find_word("", "a") == find_word(7, "a") == ""
    assert find_word("Hours", "within 30 hours") == ""  # 베낀 낱말은 글자 그대로다


def test_the_note_is_text_only_and_short() -> None:
    assert clean_note("It <b>differs</b>.") == "It differs ."
    assert clean_note("See [the SOP](https://x.example/a?b=1) now") == "See the SOP now"
    assert clean_note("Open http://x.example/a or www.y.example/b") == "Open or"
    assert clean_note("a" + chr(0x202E) + "b\x01c\n\n d") == "a b c d"  # 글 방향을 뒤집는 글자 · 제어 글자 · 줄바꿈
    assert clean_note("ok" + chr(0xD83D)) == clean_note("nul\x00") == ""  # 저장할 수 없는 글자(짝 없는 서로게이트 · NUL)가 든 글은 통째로 버린다
    assert clean_note("5 < 6 and 7 > 3") == "5 < 6 and 7 > 3"  # 태그가 아닌 부등호는 글이다
    assert clean_note("<img src=x onerror=alert(1)") == "<img src=x onerror=alert(1)"  # 닫히지 않은 꺾쇠는 글이다 — 화면이 글로만 그린다
    assert clean_note("below <LOD and <b>bold</b>") == "below <LOD and bold"
    assert len(clean_note("가" * 1000)) == MAX_NOTE_CHARS
    assert clean_note(None) == clean_note(5) == ""


def test_a_word_is_not_found_in_the_middle_of_a_longer_number_or_word() -> None:
    assert find_word("5%", "limit ±0.5% only") == "" and find_word("0.5%", "limit ±0.5% only") == "0.5%"
    assert find_word("min", "30 minutes") == "" and find_word("30", "within 30 minutes") == "30"
    assert find_word("30분", "30분을 넘는다") == "30분"  # 한글은 조사가 붙는다
    assert find_word("5%", "a 15% and then 5% more") == "5%"  # 이어지지 않은 둘째 자리는 찾는다
    assert find_word("ab" + chr(0xD83D), "ab") == ""


def test_a_verdict_one_place_early_is_found_by_the_words_that_are_not_in_their_own_pair() -> None:
    texts = {"k47": ("Wash for 2 minutes", "2분 동안 씻는다"), "r08": ("Within 30 hours", "30분 안에"), "m11": ("Turn it off", "전원을 끈다")}
    own = {"r08": {"verdict": "meaning", "en": "30 hours", "ko": "30분"}}
    early = {"k47": {"verdict": "meaning", "en": "30 hours", "ko": "30분"}, "r08": {"verdict": "ok"}}  # 둘째의 판정이 첫째 열쇠에 적혔다

    assert find_shifted(own, texts, has_missing=True) is False  # 제 짝의 글에서 따온 낱말
    assert find_shifted(early, texts, has_missing=False) is True  # 낱말이 다른 짝 글에 있다
    assert find_shifted({"k47": {"verdict": "meaning", "en": "nowhere"}}, texts, has_missing=False) is False  # 어디에도 없는 낱말은 낱말만 버린다
    assert find_shifted({"k47": {"verdict": "meaning", "en": "nowhere"}}, texts, has_missing=True) is True  # 빠진 열쇠가 있으면 밀린 것으로 본다
    assert find_shifted({"k47": {"verdict": "meaning"}}, texts, has_missing=True) is False  # 낱말 없이 의심만 한 것은 따지지 않는다
    assert find_shifted({"k47": {"verdict": "ok", "en": "30 hours"}}, texts, has_missing=True) is False


@pytest.mark.parametrize("unit", ["<a", "[", "[a](", "www", "a.", "http://", "<!"])
def test_a_huge_note_is_cut_before_the_patterns_run(unit: str) -> None:
    start = time.perf_counter()
    result = clean_note(unit * 200_000)

    assert len(result) <= MAX_NOTE_CHARS and time.perf_counter() - start < 0.5
