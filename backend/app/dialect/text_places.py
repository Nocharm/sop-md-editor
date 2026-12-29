"""미리보기의 글자와 원문의 글자를 잇는 표 — 화면이 누른 글자로 원문의 커서를 옮기고, 커서의 낱말을 미리보기에 표시할 때 쓴다. 자리는 모두 UTF-16.

글자의 자리를 아는 것은 positions.py trace_block 하나이고 여기서는 이어진 조각을 묶어 짧게 줄일 뿐이다. 자리를 모르는 블록(원문과 어긋남 · 흐름도 ·
방언 밖 글)은 싣지 않는다 — 화면은 그 줄의 머리로 간다."""

from dataclasses import dataclass

from app.dialect.offsets import Utf16Index
from app.dialect.positions import TracedText, trace_block
from app.dialect.tree import is_flowchart_fence
from app.dialect.types import ParsedDocument

_TEXT_TOKENS = frozenset({"heading_open", "paragraph_open", "table_open", "fence"})  # 글이 있는 블록을 여는 토큰

TextSpan = tuple[int, int, int, int]  # (블록 글의 자리, 그 길이, 원문의 처음, 끝) — 두 길이가 같으면 글자마다 맞고, 다르면 양 끝만 맞는다


@dataclass(frozen=True)
class TextPlace:
    line: int  # 블록의 첫 줄 — 미리보기 요소의 data-line
    length: int  # 블록 글의 길이 — 화면이 그린 글과 다르면(이름표의 번호가 바뀐 링크) 쓰지 않는다
    spans: tuple[TextSpan, ...]


def list_text_places(parsed: ParsedDocument) -> list[TextPlace]:
    """문서 차례의 블록마다 하나 — 목록 · 인용 · 상자 안의 것까지."""
    source = Utf16Index(parsed.source)
    places: list[TextPlace] = []
    for index, token in enumerate(parsed.tokens):
        if token.type not in _TEXT_TOKENS or token.map is None or is_flowchart_fence(token):
            continue
        traced = trace_block(parsed, index)
        if traced is not None:
            places.append(_build_place(token.map[0], traced, source))
    return places


def _build_place(line: int, traced: list[TracedText], source: Utf16Index) -> TextPlace:
    spans: list[TextSpan] = []
    at = 0
    for text in traced:
        at += len(text.lead)  # 탭 · 줄바꿈 — UTF-16에서도 한 자다
        for span in text.spans:
            start, end = source.to_utf16(span.start), source.to_utf16(span.end)
            size = end - start if span.is_verbatim else Utf16Index(span.text).to_utf16(len(span.text))
            if spans and _is_joined(spans[-1], (at, size, start, end)):
                head = spans.pop()
                spans.append((head[0], head[1] + size, head[2], end))
            else:
                spans.append((at, size, start, end))
            at += size
    return TextPlace(line, at, tuple(spans))


def _is_joined(left: TextSpan, right: TextSpan) -> bool:
    """글자마다 맞는 두 조각이 글에서도 원문에서도 이어진다."""
    return left[1] == left[3] - left[2] and right[1] == right[3] - right[2] and left[0] + left[1] == right[0] and left[3] == right[2]
