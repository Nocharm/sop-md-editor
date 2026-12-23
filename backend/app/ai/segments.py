r"""블록의 글 조각 — 모델과는 이것만 오간다(D76). 표는 칸 글, 흐름도는 상자 · 화살표 글, 문단 · 제목 · 캡션은 인라인 마크다운 한 줄이다. 조항 번호 · 목록 머리 ·
상자(:::) · 병합 표시 · 표지 · 상자 id는 조각에 들지 않으니 모델이 무엇을 답해도 그대로다. 문서 안 링크는 아이콘처럼 통째로 한 조각이다 — 옮길 때는 이름표를 가리킨 조항의 번호로 바꿔 보내고
([세척 단계](#b-…) → [5.3.2](#b-…)), 답은 그것을 그대로 돌려줘야 한다. 조각마다 원문 자리가 있어 그 글만 바꿔 쓴다(insert.py).
순수 — stdlib · app.dialect · 순수한 app.pairs · app.templates.numbering만(tests/ai/test_structure.py가 import를 본다)."""

import html
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

from app.dialect.flowchart.change import get_written_text
from app.dialect.flowchart.labels import FlowLabel, list_labels
from app.dialect.link_labels import find_label_number
from app.dialect.positions import TracedText, trace_block
from app.dialect.types import BLOCK_ID_PATTERN
from app.pairs.check import PairBlock, PairSide
from app.pairs.wrong_lang import has_letters, has_translatable_text
from app.templates.numbering import split_typed_number

SegmentKind = Literal["heading", "text", "cell", "caption", "label"]  # 프롬프트 translate.md의 kind와 같은 낱말
_LINE_KINDS: dict[str, SegmentKind] = {"heading": "heading", "para": "text", "figure": "caption"}
# 번호가 이름표인 문서 안 링크 — 두 언어가 똑같아야 한다
NUMBER_LINK_RE = re.compile(r"\[[\d.]+\]\(#[^()\[\]\s]*\)")
# 옮기지 않는 조각 — 아이콘 · 코드 글 · 번호가 이름표인 링크 · 링크 주소 · <br>과 <주소> · 맨 주소. 여는 글자에서 멈추게 해 길이에 비례한다
_OPAQUE_RE = re.compile(r":icon\[[^\[\]]*\]|`[^`]*`|" + NUMBER_LINK_RE.pattern + r"|\]\([^()\[\]]*\)|<[^<>\s]+>|https?://\S+")
_DOC_LINK_RE = re.compile(r"`[^`]*`|(?<!\\)\[(?P<label>[^\[\]]*)\]\(<?#(?P<target>" + BLOCK_ID_PATTERN + r")>?\)")  # 코드 글 안의 것은 글자다
# 마크다운이 글자로 푸는 참조 — 파서의 entity 규칙과 같은 꼴(세미콜론이 있고 자릿수가 정해져 있다 — 끝없는 숫자를 int로 읽지 않는다)
_REFERENCE_RE = re.compile(r"&(?:#(?:[xX][0-9A-Fa-f]{1,6}|[0-9]{1,7})|[A-Za-z][A-Za-z0-9]{1,31});")


@dataclass(frozen=True)
class Segment:
    kind: SegmentKind
    text: str  # 모델이 보는 글 — 한 줄. 문단 안 줄바꿈은 빈칸, 칸의 "\|"는 "|", 상자 글은 이스케이프를 푼 글이고 줄바꿈은 <br>
    raw: str  # 원문에 적힌 글(여러 줄 문단은 한 줄로 이은 것)
    start: int  # 그 원문에서 바꿔 쓸 자리 — 빈 칸이면 칸의 빈칸 전체
    end: int
    name: str = ""  # 한 블록 안에서 짝을 짓는 이름 — 칸은 보이는 칸의 차례, 흐름도 글은 상자 id나 그 글을 쓰는 화살표 모두
    lead: str = ""  # 흐름도 글 — 같은 줄에서 앞에 적힌 상자 id(이스케이프가 이것에 달린다)
    number: str = ""  # 제목의 조항 번호(앱이 센 것) — 글에는 없고, 모델이 앞에 붙여 돌려주면 알아본다
    references: Mapping[str, str] = field(default_factory=dict, compare=False, repr=False)  # 그 문서의 참조식 링크 정의(ParsedDocument.references) — 답이 [std]를 지켰는지 본다
    is_line_start: bool = False  # 원문의 줄 머리(목록 · 인용 머리 바로 뒤)에 놓이는 글 — "- " · "1. " · ">"로 시작하면 문단이 아니게 된다
    copy: str = ""  # 옮기지 않는 조각이 이대로 베낄 글 — raw에서 문서 안 링크의 이름표만 번호로


def read_segments(side: PairSide, block_id: str, *, keeps_labels: bool = False) -> tuple[Segment, ...] | None:
    """그 블록의 글 조각을 원문 차례로(글이 빈 칸도 든다 — 두 언어의 짝이 맞게). 코드 · 읽지 못한 흐름도 · 굳은 줄바꿈이 든 문단처럼 조각으로 뗄 수 없으면 None. 옮기는 것이 아니라 그 언어의
    글을 고칠 때는 keeps_labels — 문서 안 링크의 이름표가 적힌 그대로 온다. 번호로 바꿔 보내면 다른 낱말을 고친 저장이 사람이 쓴 이름표를 지운다."""
    index, block = side.find_token(block_id), side.blocks.get(block_id)
    if index is None or block is None or block.kind == "code" or (block.kind == "flowchart" and block.chart is None):
        return None
    traced = trace_block(side.parsed, index)
    if traced is None:
        return None
    if block.kind == "flowchart":
        return tuple(_number_links(label, side) for label in _read_labels(side.parsed.source, block, traced))
    if block.kind == "table":
        segments = [_read_cell(side.parsed.source, number, cell) for number, cell in enumerate(traced)]
    else:
        line = _read_line(side, index, block, traced[0])
        if line is None:
            return None
        segments = [line]
    segments = [replace(segment, references=side.parsed.references) for segment in segments]
    return tuple(segments if keeps_labels else [_number_links(segment, side) for segment in segments])


def _number_links(segment: Segment, side: PairSide) -> Segment:
    """이름표를 가리킨 조항의 번호로 — 번호가 없는 곳(표 · 그림)의 이름표는 옮길 글이라 그대로 둔다."""
    if "](" not in segment.raw or segment.kind == "label":
        return replace(segment, copy=segment.raw)

    def write(found: re.Match[str]) -> str:
        number = side.numbers.get(found["target"] or "")
        return f"[{number}](#{found['target']})" if number is not None else found.group()

    return replace(segment, text=_DOC_LINK_RE.sub(write, segment.text), copy=_DOC_LINK_RE.sub(write, segment.raw))


def needs_translation(text: str, to_lang: str) -> bool:
    """모델에 보낼 조각인가 — "10" · "mg" · "N/A" · 아이콘뿐인 칸, 이미 그 언어로 쓴 칸은 보내지 않고 그대로 베낀다."""
    return has_translatable_text(strip_opaque(text), to_lang)


def can_replace(ours: Segment, theirs: Segment, lang: str) -> bool:
    """표 · 흐름도에서 이쪽(lang)의 이 글을 바꿔 써도 되는가 — 셋뿐이다: 빈 글, 다른 언어와 똑같은 글, 이쪽 언어의 글자는 하나도 없이 다른 언어로만 적힌 글(옛 사본). 그 밖은 모두 사람이
    쓴 것이다: "N/A" · "5 L"처럼 낱말이 아닌 글도, 수만 다른 글도(고친 값일 수 있고, 다르면 pair_numbers가 그 행에 알린다)."""
    if not ours.text or (ours.text == theirs.text and (ours.raw == theirs.raw or ours.raw == ours.copy)):  # 보낼 글이 같아도 이름표를 사람이 고쳐 썼을 수 있다
        return True
    shown = strip_opaque(ours.text)
    return has_translatable_text(shown, lang) and not has_letters(shown, lang)


def strip_opaque(text: str) -> str:
    """두 언어가 똑같아야 하는 부분(아이콘 · 코드 · 번호 링크 · 주소)을 뺀 글 — 그 안의 글자로 언어를 가리지 않게."""
    return read_shown(_OPAQUE_RE.sub(" ", text))


def blank_opaque(text: str, numbers: Mapping[str, str]) -> str:
    """strip_opaque가 빼는 부분과 글자 참조, 링크 이름표가 따라가는 조항 번호("5.3.2 세척")를 같은 길이의 빈칸으로 — 남은 글자의 자리가 원래 글과 같다(수를 칠할 때). numbers는 그 문서의
    표지 → 번호(PairSide.numbers)."""

    def blank_number(found: re.Match[str]) -> str:
        spot = find_label_number(found["label"] or "", numbers.get(found["target"] or ""))
        if spot is None:
            return found.group()
        start, end = (found.start("label") - found.start() + at for at in spot)
        return found.group()[:start] + " " * (end - start) + found.group()[end:]

    return _REFERENCE_RE.sub(_blank, _OPAQUE_RE.sub(_blank, _DOC_LINK_RE.sub(blank_number, text)))


def _blank(found: re.Match[str]) -> str:
    return " " * len(found.group())


def read_shown(text: str) -> str:
    """글자 참조(&deg; · &#x202E;)를 푼 글 — 원문에 적힌 글자가 아니라 화면에 보일 글자로 가리게."""
    return _REFERENCE_RE.sub(lambda found: html.unescape(found.group()), text)


def is_same_shape(ours: Sequence[Segment], theirs: Sequence[Segment]) -> bool:
    """두 언어의 조각이 하나씩 맞는가 — 흐름도는 적은 차례가 달라도 된다(match_segments가 이름으로 맞춘다)."""
    return sorted((segment.kind, segment.name) for segment in ours) == sorted((segment.kind, segment.name) for segment in theirs)


def match_segments(ours: Sequence[Segment], theirs: Sequence[Segment]) -> tuple[Segment, ...]:
    """theirs의 차례로 놓은 ours — is_same_shape일 때만 부른다."""
    named = {segment.name: segment for segment in ours}
    return tuple(named[segment.name] for segment in theirs)


def _read_line(side: PairSide, index: int, block: PairBlock, traced: TracedText) -> Segment | None:
    """제목 · 문단 · 캡션 하나 — 제목에 사람이 적어 둔 번호는 옮길 글이 아니라 그 자리에 남긴다(지우는 것은 검사 typed_numbers의 고침)."""
    kind = _LINE_KINDS[block.kind]
    source, start = side.parsed.source, traced.start
    raw = source[start : traced.end]
    typed = 0
    if block.level is not None:
        rest = split_typed_number(raw, block.level)[1]
        typed = len(raw) - len(rest)
        if "\n" in raw[:typed]:  # 번호만 있는 첫 줄 — 둘째 줄의 머리(들여쓰기 · ">")가 글에 섞인다
            return None
        start, raw = start + typed, rest
    if "\n" in raw:
        lines = _read_soft_lines(side, index) if kind != "caption" else None
        if lines is None:
            return None
        raw = " ".join(lines)[typed:]
    return Segment(kind, raw, raw, start, traced.end, number=block.number, is_line_start=kind == "text")


def _read_soft_lines(side: PairSide, index: int) -> list[str] | None:
    """여러 줄 문단의 줄들 — 줄 머리를 뗀 글은 파서가 안다. 부드러운 줄바꿈은 화면에서 빈칸이라 한 줄로 이어도 같은 글이고, 굳은 줄바꿈은 이으면 사라지니 None."""
    inline = side.parsed.tokens[index + 1]
    if any(child.type == "hardbreak" for child in inline.children or []):
        return None
    return [line.strip() for line in inline.content.split("\n")]


def _read_cell(source: str, number: int, traced: TracedText) -> Segment:
    raw = source[traced.start : traced.end]
    text = raw.replace("\\|", "|")
    return Segment("cell", text if text.strip() else "", raw, traced.start, traced.end, name=str(number))


def _read_labels(source: str, block: PairBlock, traced: Sequence[TracedText]) -> tuple[Segment, ...]:
    """상자 · 화살표 글 — 글을 적지 않아 id가 곧 글인 상자는 뺀다(바꿀 자리가 id뿐이다). 원문에 글이 하나인데 화살표 여럿이 나눠 쓰면(n1 & n2 -->|"예"| n3) 한 조각이다 — 저마다
    한 조각으로 떼면 같은 자리를 두 번 고친다. 이름은 그 화살표를 모두 이은 것이라, 두 언어가 달리 묶었으면 짝이 맞지 않는다."""
    assert block.chart is not None  # 부르는 쪽이 본다 — 타입 좁히기
    places: dict[tuple[int, int], list[FlowLabel]] = {}
    for label, place in zip(list_labels(block.chart), traced, strict=True):
        if label.is_written:
            places.setdefault((place.start, place.end), []).append(label)
    blank = {box.id for box in block.chart.boxes if not get_written_text(box)}
    segments: list[Segment] = []
    for (start, end), labels in places.items():
        text = "" if labels[0].name in blank else labels[0].text.replace("\n", "<br>")
        lead = " & ".join(dict.fromkeys(label.source if label.source is not None else label.name for label in labels))
        name = "&".join(sorted(label.name for label in labels))
        segments.append(Segment("label", text if text.strip() else "", source[start:end], start, end, name=name, lead=lead))
    return tuple(segments)
