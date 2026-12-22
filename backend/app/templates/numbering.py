"""조항 번호 — 읽기 · 검사 · 다시 매기기. 제목(1–6단계)과 7마디 이상 번호 문단이 한 줄로 이어 센다."""

import re
from dataclasses import dataclass

from app.dialect import Issue, ParsedDocument, RuleSeverity, TextEdit

CLAUSE_NUMBER_RE = re.compile(r"^(\d+(?:\.\d+)*)(\.?)(?=\s)")
PARAGRAPH_CLAUSE_MIN_DEPTH = 7  # 이 마디부터는 제목이 아니라 문단이 조항을 이룬다(제목은 6단계까지)
_LINE_PREFIX_RE = re.compile(r"^ {0,3}(?:#{1,6}[ \t]+)?")  # 번호 앞 들여쓰기 · ATX 제목 표시


@dataclass(frozen=True)
class _NumberedItem:
    line: int
    level: int | None  # 제목이면 1–6, 문단이면 None
    parts: tuple[int, ...]
    has_dot: bool
    start: int  # 원문 글자 위치
    length: int


def read_clause_number(text: str) -> tuple[tuple[int, ...], bool, int] | None:
    """글 맨 앞 조항 번호 — (마디, 끝 점 여부, 번호 글 길이(끝 점 포함)). 뒤에 공백이 없으면 번호가 아니다."""
    found = CLAUSE_NUMBER_RE.match(text)
    if found is None:
        return None
    return tuple(int(part) for part in found.group(1).split(".")), found.group(2) == ".", found.end()


def check_numbering(parsed: ParsedDocument, *, severity: RuleSeverity) -> list[Issue]:
    ids = {block.line_start: block.id for block in parsed.blocks}
    issues: list[Issue] = []
    previous: tuple[int, ...] = ()
    seen: set[tuple[int, ...]] = set()
    for item in _collect_items(parsed):
        depth = len(item.parts)
        found = ".".join(map(str, item.parts))
        block_id = ids.get(item.line)
        if item.level is not None and depth != item.level:
            issues.append(Issue("number_level_mismatch", "warn", item.line, {"level": item.level, "depth": depth}, block_id))
        if depth > len(previous) + 1:
            issues.append(Issue("number_skip_level", severity, item.line, {"found": found}, block_id))
        else:
            last = previous[depth - 1] + 1 if len(previous) >= depth else 1
            expected = (*previous[: depth - 1], last)
            if item.parts in seen:
                issues.append(Issue("number_duplicate", severity, item.line, {"found": found}, block_id))
            elif item.parts != expected:
                issues.append(
                    Issue("number_out_of_order", severity, item.line, {"expected": ".".join(map(str, expected)), "found": found}, block_id)
                )
        seen.add(item.parts)
        previous = item.parts  # 틀린 번호에서 이어 센다 — 오류 하나가 줄줄이 번지지 않게
    return issues


def renumber_clauses(parsed: ParsedDocument) -> list[TextEdit]:
    """번호 글만 고친다 — 끝 점 꼴은 그대로, 표지 · 제목 글은 건드리지 않는다. 앞 마디가 모자라 건너뛴 번호 문단은 그대로 두고 세지 않는다(number_skip_level로 남는다)."""
    edits: list[TextEdit] = []
    counters: list[int] = []
    for item in _collect_items(parsed):
        if item.level is None and len(item.parts) > len(counters) + 1:
            continue  # 문단은 적힌 마디를 줄이지 않는다 — 줄이면 조항이 아니게 되어 다음 번호와 겹친다. 건너뜀은 사람이 고친다
        depth = min(item.level if item.level is not None else len(item.parts), len(counters) + 1)
        del counters[depth:]
        if len(counters) == depth:
            counters[-1] += 1
        else:
            counters.append(1)
        text = ".".join(map(str, counters)) + ("." if item.has_dot else "")
        if parsed.source[item.start : item.start + item.length] != text:
            edits.append(TextEdit(item.start, item.start + item.length, text))
    return edits


def _collect_items(parsed: ParsedDocument) -> list[_NumberedItem]:
    items: list[_NumberedItem] = []
    list_depth = 0
    for token in parsed.tokens:
        if token.type == "list_item_open":
            list_depth += 1
        elif token.type == "list_item_close":
            list_depth -= 1
        elif token.type in ("heading_open", "paragraph_open") and token.map and not (token.type == "paragraph_open" and list_depth):
            line = token.map[0]
            text = parsed.lines[line]
            offset = _LINE_PREFIX_RE.match(text).end()  # type: ignore[union-attr]  # 모든 것을 선택으로 두어 늘 맞는다
            read = read_clause_number(text[offset:])
            if read is None:
                continue
            parts, has_dot, length = read
            is_heading = token.type == "heading_open"
            if not is_heading and len(parts) < PARAGRAPH_CLAUSE_MIN_DEPTH:
                continue
            level = int(token.tag[1:]) if is_heading else None
            items.append(_NumberedItem(line, level, parts, has_dot, parsed.line_starts[line] + offset, length))
    return items
