"""오래 걸리는 꼴 — 긴 줄 · 줄바꿈이 많은 문단이 제곱으로 느려지지 않는다(자식의 기한은 60초이고 한 번에 하나만 돈다)."""

import time

import pytest

from tests.word import docx_factory as f
from tests.word.converting import convert_body, list_codes

SIZE = 40_000
MAX_SECONDS = 6.0  # 이 맥에서 모두 1.5초 안 — 고치기 전에는 점선 6천 자에 1초, 4만 자면 40초가 넘었다


@pytest.mark.parametrize("pattern", ["." * 10, "…", " ", "1. ", "[", "**", "&a", "(", "다) ", "그림 "])
def test_one_long_line(pattern: str) -> None:
    text = "앞" + pattern * (SIZE // len(pattern)) + "뒤"
    started = time.perf_counter()

    draft = convert_body(f.p(text))

    assert time.perf_counter() - started < MAX_SECONDS
    assert "text_lost" not in list_codes(draft)


@pytest.mark.parametrize("line", ["같은 줄이다.", "1. 같은 줄이다.", "- 같은 줄", "2.5 mL 같은 줄"])
def test_a_paragraph_with_many_line_breaks(line: str) -> None:
    started = time.perf_counter()

    draft = convert_body("<w:p>" + "<w:r><w:br/></w:r>".join([f.run(line)] * 400) + "</w:p>")

    assert time.perf_counter() - started < MAX_SECONDS
    assert "text_lost" not in list_codes(draft)
