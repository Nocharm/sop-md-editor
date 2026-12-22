"""글 폭 표 · 줄 나누기 — 표는 글꼴 파일과 맞아야 한다(화면 · PDF 글 폭이 같으니 표 하나로 줄을 정한다)."""

import random
import unicodedata

import app.dialect.flowchart.text as text_module
from app.dialect.flowchart.text import _TOKEN_RE, ASCII_WIDTHS, FONT_SIZE, HANGUL_WIDTH, LETTERLIKE_WIDTH, OTHER_WIDTH, UNIT_WIDTH, count_broken_words, measure_text, wrap_text
from tests.dialect.flowchart import count_calls
from tests.dialect.flowchart.geometry import load_fonts
from tests.dialect.flowchart.random_charts import EN_WORDS, KO_WORDS


def find_real_width(char: str) -> float | None:
    """PDF 글꼴 차례대로 처음 있는 글꼴의 폭(1/1000 em)."""
    for upm, cmap, hmtx in load_fonts():
        if ord(char) in cmap:
            return hmtx[cmap[ord(char)]][0] / upm * 1000
    return None


def test_ascii_table_matches_pretendard() -> None:
    assert len(ASCII_WIDTHS) == 0x7E - 0x20 + 1
    for code in range(0x20, 0x7F):
        real = find_real_width(chr(code))
        assert real is not None
        assert abs(ASCII_WIDTHS[code - 0x20] - real) <= 1, f"{chr(code)!r}: table {ASCII_WIDTHS[code - 0x20]} vs font {real:.1f}"  # 표는 글꼴 폭을 반올림한 값 — 1/1000 em 안


def test_hangul_width_covers_every_syllable_and_compat_jamo_in_pretendard() -> None:
    _, cmap, _ = load_fonts()[0]
    codes = [*range(0xAC00, 0xD7A4), *(c for c in range(0x3131, 0x318F) if c in cmap)]
    assert len(codes) > 11_172
    for code in codes:
        real = find_real_width(chr(code))
        assert real is not None and 0 <= HANGUL_WIDTH - real < 1.5, f"U+{code:04X}: table {HANGUL_WIDTH} vs font {real}"
        assert measure_text(chr(code)) == HANGUL_WIDTH * FONT_SIZE / 1000


def test_other_characters_are_not_narrower_than_the_fonts() -> None:
    """그 밖의 글자는 넉넉한 값. 1 em보다 넓은 글자(‰ · Ǳ 같은 것) · 폭 0으로 센 서식 · 결합 글자 · 옛 호환 자모는 알려진 빈틈이라 뺀다 — 쓰면 상자 글이 조금 넘칠 수 있다."""
    narrower = []
    for _upm, cmap, _hmtx in load_fonts():
        for code in cmap:
            char = chr(code)
            if 0x20 <= code <= 0x7E or 0xAC00 <= code <= 0xD7A3 or 0x3131 <= code <= 0x318E or unicodedata.category(char) in ("Cf", "Mn", "Me"):
                continue
            real = find_real_width(char)
            if real is not None and real <= OTHER_WIDTH and measure_text(char) * 1000 / FONT_SIZE < real - 1:
                narrower.append((hex(code), real))
    assert narrower == [], narrower[:10]


def test_square_units_and_letterlike_symbols_are_covered() -> None:
    """㎜ · ㎫ · ㎯ · ℃ · Ⅷ · ㈜처럼 1 em보다 넓은 네모 글자도 어림이 글꼴 폭 이상이다."""
    for code in (*range(0x3300, 0x3400), *range(0x2100, 0x2190), *range(0x3200, 0x3300)):
        real = find_real_width(chr(code))
        if real is not None:
            assert measure_text(chr(code)) * 1000 / FONT_SIZE >= real - 1, hex(code)
    assert UNIT_WIDTH >= 2700 and LETTERLIKE_WIDTH >= 1380


def test_wrap_keeps_the_text_when_the_lines_are_joined() -> None:
    rng = random.Random(5)
    for _ in range(200):
        text = " ".join(rng.choice(rng.choice((KO_WORDS, EN_WORDS, ["가", "ab", "한글한글한글한글한글", "A" * 40]))) for _ in range(rng.randint(0, 14)))
        if rng.random() < 0.3:
            text = text.replace(" ", "\n", 1)
        width = rng.choice((30, 55.5, 72, 120))
        assert "".join(wrap_text(text, width)) == text


def test_wrap_fits_the_width_unless_one_character_is_wider() -> None:
    rng = random.Random(6)
    for _ in range(100):
        text = " ".join(rng.choice(KO_WORDS + EN_WORDS) for _ in range(rng.randint(1, 12)))
        width = rng.choice((40.0, 72.0, 100.0))
        for line in wrap_text(text, width):
            assert measure_text(line.rstrip()) <= width or len(line.rstrip()) == 1


def test_wrap_breaks_between_words_first_and_inside_a_word_only_when_it_is_too_long() -> None:
    assert wrap_text("가나다 라마바 사아자", 40) == ["가나다 ", "라마바 ", "사아자"]
    long = "가" * 12
    assert len(wrap_text(long, 40)) > 1 and "".join(wrap_text(long, 40)) == long
    assert wrap_text("짧은 글", 200) == ["짧은 글"]


def test_wrap_keeps_explicit_line_breaks_and_blank_lines() -> None:
    assert wrap_text("첫째\n\n셋째", 200) == ["첫째\n", "\n", "셋째"]
    assert wrap_text("", 100) == [""]


def test_wrap_balances_so_the_last_line_is_not_one_letter() -> None:
    lines = wrap_text("원료 칭량 확인 후 기록지에 서명하고 품질부서 승인을 받는다", 100)
    assert len(lines) > 1 and all(len(line.strip()) > 1 for line in lines)


def test_count_broken_words() -> None:
    assert count_broken_words(["가나다 ", "라마바 ", "사아자"]) == 0
    assert count_broken_words(["가나다라", "마바 ", "사"]) == 1
    assert count_broken_words(["하나"]) == 0


def test_measure_text_uses_the_table() -> None:
    assert measure_text("") == 0
    assert measure_text("A") == ASCII_WIDTHS[ord("A") - 0x20] * FONT_SIZE / 1000
    assert measure_text(chr(0x301)) == 0  # 결합 글자는 폭이 없다
    assert measure_text("㎎") > measure_text("가")  # 네모 단위 글자는 넉넉하게


def wrap_slowly(text: str, width: float) -> list[str]:
    """줄 전체를 글자마다 다시 재는 옛 구현 — 선형 구현과 같은 줄을 내는지 대조하는 기준."""
    lines = [""]
    for token in _TOKEN_RE.findall(text):
        if measure_text((lines[-1] + token).rstrip()) <= width:
            lines[-1] += token
            continue
        if lines[-1]:
            lines.append("")
        for char in token:
            if lines[-1] and measure_text((lines[-1] + char).rstrip()) > width:
                lines.append("")
            lines[-1] += char
    return lines


def test_linear_wrap_gives_the_same_lines_as_remeasuring_every_line() -> None:
    from app.dialect.flowchart.text import _wrap

    rng = random.Random(8)
    pieces = [*KO_WORDS, *EN_WORDS, " ", "  ", "\t", "가", "A" * 30, "한" * 25]
    for _ in range(300):
        text = "".join(rng.choice(pieces) + rng.choice(("", " ", " ")) for _ in range(rng.randint(0, 25)))
        width = rng.choice((20.0, 33.3, 55.0, 72.0, 140.0))
        assert _wrap(text, width) == wrap_slowly(text, width), (text, width)


def test_wrapping_a_very_long_text_measures_each_letter_a_fixed_number_of_times() -> None:
    """한 글자를 스물한 번까지 — 폭 일곱 가지로 나눠 보고, 나눌 때마다 낱말째 · 빈칸을 뗀 낱말째 · 글자째 잰다. 줄을 처음부터 다시 재면 넘는다."""
    for text in ("가" * 20_000, "A" * 20_000, "가 " * 10_000):
        with count_calls(text_module, "_find_width") as read_measured:
            wrap_text(text, 60.0)
        assert 0 < read_measured() <= 21 * len(text)
