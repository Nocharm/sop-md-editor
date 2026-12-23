"""보기용 사본의 줄 높이 — Word의 줄 간격을 그리개가 아는 수로 옮긴다(S14). 순수.

Word의 "한 줄"은 글자 크기가 아니라 글꼴이 정한 높이다(맑은 고딕은 글자 크기의 1.73배). 그리개(docx-preview)는 "1.08줄"을 글자 크기의 1.08배로 그려 글이 다닥다닥 붙고 쪽이 반쯤 빈다.
그래서 글꼴의 높이를 여기서 곱해 적는다. 글꼴이 없는 컴퓨터에서도 줄 높이는 Word와 같다.
"""

import math
import re
from collections.abc import Iterable
from functools import lru_cache
from xml.etree.ElementTree import Element

from app.word import ooxml as x
from app.word.view_cascade import read_number

W_LINE, W_LINE_RULE = x.w("line"), x.w("lineRule")
SINGLE_LINE = 240  # w:line이 말하는 한 줄
EAST_ASIAN_RE = re.compile("[ᄀ-ᇿ⺀-鿿ꥠ-ꥼ가-힣豈-龎！-￦]")  # 한글 · 한자 · 가나 · 전각 — 동아시아 글꼴로 그리는 글자
# 글자 크기에 대한 한 줄의 높이 — 글꼴 파일의 위 + 아래 길이(win 값). 동아시아 글꼴은 Word가 거기에 3할을 더 준다
_EAST_ASIAN_FACTOR, _LATIN_FACTOR = 1.3, 1.17  # 여기 없는 글꼴 — 한글 글꼴은 거의 위 + 아래가 글자 크기와 같고(바탕 · 굴림 · 돋움 · HY …), 로마자는 1.12 ~ 1.22 사이다
_FACTORS = {
    "맑은 고딕": 1.73, "malgun gothic": 1.73, "나눔고딕": 1.5, "nanumgothic": 1.5, "나눔명조": 1.5, "nanummyeongjo": 1.5, "함초롬바탕": 1.69, "함초롬돋움": 1.69,
    "바탕": 1.3, "batang": 1.3, "바탕체": 1.3, "batangche": 1.3, "굴림": 1.3, "gulim": 1.3, "굴림체": 1.3, "gulimche": 1.3, "돋움": 1.3, "dotum": 1.3, "돋움체": 1.3, "dotumche": 1.3, "궁서": 1.3, "gungsuh": 1.3,
    "times new roman": 1.15, "arial": 1.15, "helvetica": 1.15, "calibri": 1.22, "cambria": 1.17, "courier new": 1.13, "verdana": 1.22, "tahoma": 1.21, "georgia": 1.14, "segoe ui": 1.33,
}


@lru_cache(maxsize=256)
def find_factor(font: str) -> float:
    """그 글꼴의 한 줄 높이(글자 크기의 몇 배)."""
    return _FACTORS.get(font.strip().lower()) or (_EAST_ASIAN_FACTOR if EAST_ASIAN_RE.search(font) else _LATIN_FACTOR)


def measure_factor(pieces: Iterable[tuple[str, str, str]]) -> float:
    """(글, 로마자 글꼴, 동아시아 글꼴)들이 함께 선 줄의 높이 — 가장 높은 글꼴의 것. 글이 없으면 0."""
    factors = [0.0]
    for text, latin, east in pieces:
        has_east = EAST_ASIAN_RE.search(text) is not None
        factors.extend([find_factor(latin)] if not has_east or EAST_ASIAN_RE.sub("", text).strip() else [])
        factors.extend([max(find_factor(east), _EAST_ASIAN_FACTOR)] if has_east else [])
    return max(factors)


def write_line(spacing: Element | None, *, size: float, factor: float, pitch: float) -> dict[str, str]:
    """줄 간격(w:spacing의 line · lineRule) — size는 가장 큰 글자(pt), pitch는 문서 눈금의 간격(pt, 눈금에 맞추지 않으면 0).

    그리개는 exact를 그 높이로, auto를 글자 크기의 배수로 그린다. "적어도"는 글자 크기에 더해 버리므로 여기서 둘 중 하나로 정한다."""
    line, rule = max(read_number(spacing, "line", SINGLE_LINE), 0), spacing.get(W_LINE_RULE, "auto") if spacing is not None else "auto"
    natural = size * factor
    if rule == "exact" or rule == "atLeast" and line / 20 >= natural:
        return {W_LINE: str(line), W_LINE_RULE: "exact"}
    share = line / SINGLE_LINE if rule != "atLeast" else 1
    if pitch > 0:
        rows = max(math.ceil(natural / pitch - 0.01), 1)  # 눈금 하나를 조금 넘는 글이면 두 칸을 쓴다 — Word에서 맑은 고딕 11 pt의 줄이 갑자기 벌어지는 까닭
        return {W_LINE: str(round(rows * pitch * share * 20)), W_LINE_RULE: "exact"}
    return {W_LINE: str(round(SINGLE_LINE * factor * share)), W_LINE_RULE: "auto"}
