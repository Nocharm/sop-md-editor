"""조항 번호 검사 — 번호는 앱이 센다(app/dialect/numbers.py). 여기서는 단계를 건너뛴 제목과, 사람이 제목에 적어 둔 번호를 알리고 고침을 단다."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import islice

from markdown_it.token import Token

from app.dialect import Issue, ParsedDocument, RuleSeverity, TextEdit
from app.dialect.numbers import number_clauses
from app.word.clauses import is_unit

_PARTS = r"[1-9]\d{0,2}(?:\.\d{1,3})*"  # 마디마다 세 자리까지 — "2026 계획"의 해, "0.5 M"의 값은 번호가 아니다
_TYPED_NUMBER_RE = re.compile(rf"({_PARTS})\.?\s+")
# 제목 줄의 번호 — 앞 들여쓰기와 #, 붙여 넣은 글이면 번호를 싸거나("**5.3** 세척") 제목째 싼("**5.3 세척**") 강조까지
_TYPED_LINE_RE = re.compile(rf" {{0,3}}(?:#{{1,6}}[ \t]+)?(?P<mark>[*_]{{0,3}})(?P<number>{_PARTS})\.?(?P<close>(?P=mark))?[ \t]+")
_HASHES_RE = re.compile(r" {0,3}(#{1,6})")


@dataclass(frozen=True)
class _Heading:
    token: Token
    line: int
    level: int
    block_id: str | None


def split_typed_number(text: str, level: int) -> tuple[str, str]:
    """제목 글을 (사람이 적은 조항 번호, 나머지)로 — 없으면 ("", 글). 마디 수가 제목 단계와 같을 때만 번호다: 2단계 제목 "3 way valve"의 3은 글이고, "2.5 mL 시린지"처럼 단위가 붙은
    수는 값이다(Word에서 읽을 때와 같은 판정)."""
    found = _TYPED_NUMBER_RE.match(text)
    if found is None or not _is_number_of(found.group(1), text[found.end() :], level):
        return "", text
    return found.group(1), text[found.end() :]


def _is_number_of(number: str, rest: str, level: int) -> bool:
    return number.count(".") + 1 == level and not is_unit(rest)


def check_numbering(parsed: ParsedDocument, *, severity: RuleSeverity) -> list[Issue]:
    ids = {block.line_start: block.id for block in parsed.blocks}
    headings = [
        _Heading(token, token.map[0], int(token.tag[1:]), ids.get(token.map[0]))
        for token in parsed.tokens
        if token.type == "heading_open" and token.level == 0 and token.map  # 목록 · 인용 · 상자 안의 제목은 세지 않는다(numbers.py)
    ]
    counted = {number.line for number in number_clauses(parsed, steps="plain")}  # 번호 없음 제목과 그 아래에 적은 번호는 겹치는 것이 아니라 그 제목의 글이다(부록에서 1부터 다시 센 번호)
    return [*_check_typed_numbers(parsed, [heading for heading in headings if heading.line in counted], severity), *_check_levels(parsed, headings, severity)]


def _check_typed_numbers(parsed: ParsedDocument, headings: Sequence[_Heading], severity: RuleSeverity) -> list[Issue]:
    """문서 전체에 이슈 하나 — 화면에는 센 번호와 적은 번호가 함께 보인다. 고침이 모두를 한 번에 지운다."""
    typed = [(heading, *found) for heading in headings if (found := _find_typed_number(parsed, heading)) is not None]
    if not typed:
        return []
    first, number, _ = typed[0]
    return [Issue("typed_numbers", severity, first.line, {"count": len(typed), "first": number}, first.block_id, tuple(edit for _, _, edit in typed))]


def _find_typed_number(parsed: ParsedDocument, heading: _Heading) -> tuple[str, TextEdit] | None:
    line = parsed.lines[heading.line]
    found = _TYPED_LINE_RE.match(line)
    if found is None or not _is_number_of(found["number"], line[found.end() :], heading.level):
        return None
    is_marked_alone = bool(found["mark"]) and found["close"] is not None  # 번호만 싼 강조는 번호와 함께 지운다
    base = parsed.line_starts[heading.line]
    return found["number"], TextEdit(base + found.start("mark" if is_marked_alone else "number"), base + found.end(), "")


def _check_levels(parsed: ParsedDocument, headings: Sequence[_Heading], severity: RuleSeverity) -> list[Issue]:
    issues: list[Issue] = []
    before = 0
    for index, heading in enumerate(headings):
        if heading.level > before + 1:
            args = {"level": heading.level, "expected": before + 1}
            issues.append(Issue("heading_skip_level", severity, heading.line, args, heading.block_id, _build_lift_fix(parsed, headings, index, before)))
        before = heading.level
    return issues


def _build_lift_fix(parsed: ParsedDocument, headings: Sequence[_Heading], start: int, before: int) -> tuple[TextEdit, ...]:
    """이 제목과 같은 묶음(앞 제목의 단계나 그 위 제목이 나오기 전까지)을 모자란 단계만큼 올린다. 묶음 안에 더 얕은 제목이 나오면 거기부터는 그 제목이 앞 제목 바로 아래에
    서는 만큼만 — 똑같이 올리면 하위 조항이 새 장이 된다."""
    edits: list[TextEdit] = []
    shallowest = headings[start].level
    for heading in islice(headings, start, None):
        if heading.level <= before:
            break
        shallowest = min(shallowest, heading.level)
        missing = shallowest - before - 1
        if missing == 0:
            break
        edits.append(_build_lift_edit(parsed, heading, missing))
    return tuple(edits)


def _build_lift_edit(parsed: ParsedDocument, heading: _Heading, missing: int) -> TextEdit:
    if heading.token.markup.startswith("#"):
        hashes = _HASHES_RE.match(parsed.lines[heading.line])
        at = parsed.line_starts[heading.line] + (hashes.start(1) if hashes else 0)
        return TextEdit(at, at + missing, "")
    last = heading.token.map[1] - 1 if heading.token.map else heading.line  # 밑줄로 쓴 제목(---)은 2단계뿐이라 올리면 늘 1단계(===)다
    line = parsed.lines[last]
    return TextEdit(parsed.line_starts[last], parsed.line_starts[last] + len(line), line.replace("-", "="))
