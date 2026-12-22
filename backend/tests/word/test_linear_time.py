"""오래 걸리는 꼴 — 긴 줄 · 줄바꿈이 많은 문단이 제곱으로 느려지지 않는다(자식의 기한은 60초이고 한 번에 하나만 돈다)."""

import time

import pytest

from tests.word import docx_factory as f
from tests.word.converting import convert_body, list_codes
from tests.word.shapes import row, table

SIZE = 40_000
MAX_SECONDS = 6.0  # 이 맥에서 모두 1.5초 안 — 고치기 전에는 점선 6천 자에 1초, 4만 자면 40초가 넘었다


@pytest.mark.parametrize("pattern", ["." * 10, "…", " ", "1. ", "[", "**", "&a", "(", "다) ", "그림 ", "Aa ", "다. Aa bb. ", "가/Aa", "(가)"])
def test_one_long_line(pattern: str) -> None:
    text = "앞" + pattern * (SIZE // len(pattern)) + "뒤"
    started = time.perf_counter()

    draft = convert_body(f.p(text))

    assert time.perf_counter() - started < MAX_SECONDS
    assert "text_lost" not in list_codes(draft)


def test_a_number_followed_by_thousands_of_capital_names() -> None:
    """국문 뒤의 영문이 어디서 시작하는지 자리마다 수를 견준다 — 자리 수를 묶지 않으면 줄 길이의 제곱이다(이 줄에 6.5초, 묶으면 0.1초)."""
    started = time.perf_counter()

    draft = convert_body(f.p("통 1 " + "AB " * (SIZE // 3) + "containers"))

    assert time.perf_counter() - started < MAX_SECONDS / 3
    assert "text_lost" not in list_codes(draft)


@pytest.mark.parametrize("line", ["같은 줄이다.", "1. 같은 줄이다.", "- 같은 줄", "2.5 mL 같은 줄"])
def test_a_paragraph_with_many_line_breaks(line: str) -> None:
    started = time.perf_counter()

    draft = convert_body("<w:p>" + "<w:r><w:br/></w:r>".join([f.run(line)] * 400) + "</w:p>")

    assert time.perf_counter() - started < MAX_SECONDS
    assert "text_lost" not in list_codes(draft)


# --- 두 언어 ---

LINES = 1500  # 언어마다의 줄 수 — 실제 SOP는 많아야 몇백 줄이다
KO = "{0}번째 통의 라벨을 확인하고 값을 기록지에 적는다."
EN = "Check the label of container {0} and write the value on the record sheet."


def _build_lines(shape: str) -> str:
    """닻이 없거나 되풀이되는 두 언어 — 짝을 견줄 칸이 제곱으로 느는 꼴."""
    ko, en = [f.p(KO.format(n)) for n in range(LINES)], [f.p(EN.format(n)) for n in range(LINES)]
    same = [[f.p(text)] * LINES for text in ("값을 기록한다.", "Record the value.")]
    heads = [[f.p(f"{n % 9 + 1} {name}", "Heading1") for n in range(LINES)] for name in ("점검", "Check")]
    return {
        "halves": lambda: "".join([*ko, *en]), "same_lines": lambda: "".join([*same[0], *same[1]]), "restarts": lambda: "".join([*heads[0], *heads[1]]),
        "lines": lambda: "".join(a + b for a, b in zip(ko, en, strict=True)), "inline": lambda: "".join(f.p(f"{KO.format(n)} {EN.format(n)}") for n in range(LINES)),
        "columns": lambda: table(2, row("국문", "English"), *(row(KO.format(n), EN.format(n)) for n in range(LINES))),
    }[shape]()


@pytest.mark.parametrize("shape", ["halves", "same_lines", "restarts", "lines", "inline", "columns"])
def test_many_lines_in_two_languages(shape: str) -> None:
    body = _build_lines(shape)
    started = time.perf_counter()

    draft = convert_body(body)

    assert time.perf_counter() - started < MAX_SECONDS
    assert "text_lost" not in list_codes(draft)
    assert len(draft.sources) == 2
