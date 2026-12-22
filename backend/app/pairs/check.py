"""짝 검사(D24) — 두 언어 원문을 같은 블록 표지로 짝지어 어긋남을 이쪽(mine) 원문의 줄 · 표지 · 고침으로 낸다.
미리보기 · 얼림 · 짝 보기가 이 판정 하나를 쓴다. 순수 — stdlib · 방언 · 조항 번호 읽기만(tests/pairs/test_check_pairs.py가 import를 본다)."""

import bisect
import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from functools import cached_property
from typing import Any

from app.dialect import BlockRef, DocTree, Issue, ParsedDocument, TextEdit, build_doc_tree, parse_document
from app.pairs.numbers import extract_numbers, find_unmatched_numbers
from app.templates.numbering import PARAGRAPH_CLAUSE_MIN_DEPTH, read_clause_number

PAIRED_FRONT_MATTER = ("doc_no", "type", "rev")  # 두 언어가 같아야 하는 머리 칸 — title · dept · lang은 언어마다 다르다
PRIMARY_LANG = "en"  # 차례 판정의 기준 — 두 쪽 검사가 같은 블록에 pair_order를 달게 늘 영어 차례로 본다
SHOWN_NUMBERS = 5  # pair_numbers 문구에 쪽마다 보이는 수 — 넘으면 "…"를 붙인다
EMPTY_VALUE = "—"  # 끼울 값이 없을 때(빈 머리 칸 · 아이콘 없음 · 번호 없음) — 문구가 "이쪽 , 다른 언어 4"처럼 비지 않게
_LEAF_KINDS = frozenset({"heading", "para", "figure", "table", "code", "flowchart"})  # 표지 블록(BlockRef)이 되는 나무 노드 — compare.py와 같다
_UNREAD_KINDS = frozenset({"code", "flowchart"})  # 글을 번역하지 않는 블록 — 수 · 같은 글을 보지 않는다
_FALLBACK_KINDS = {"heading": "heading", "paragraph": "para", "table": "table", "fence": "code"}  # 나무 노드를 못 찾은 블록의 종류
_WORD_RE = re.compile(r"[^\W\d_]{2,}")  # 글자 둘 이상 이어진 낱말 — "N/A" · 숫자 · 기호만인 블록은 두 언어가 같아도 된다
_QUOTE_HEAD_RE = re.compile(r"(?:[ \t]*>)*")  # 넣는 블록 첫 줄의 인용 머리 — 앞뒤 빈 줄도 그 인용 안의 빈 줄(">")이어야 인용이 끊기지 않는다

Node = dict[str, Any]


@dataclass(frozen=True)
class _TableShape:
    size: tuple[int, int, int]  # 행 · 열 · 머리 행
    spans: tuple[tuple[tuple[int, int], ...], ...]  # 줄마다 보이는 칸의 (colspan, rowspan) — 크기가 같으면 이것이 같을 때만 병합 모양이 같다


@dataclass(frozen=True)
class _Block:
    ref: BlockRef
    kind: str  # 나무 노드 종류 — heading · para · figure · table · code · flowchart
    level: int | None  # 제목 단계
    clause: tuple[int, ...] | None  # 제목 · 문단 맨 앞 조항 번호(마디)
    text: str  # 공백을 모은 블록 글(인라인 글 · 표는 모든 칸) — 코드 · 흐름도는 빈 글
    numbers: tuple[float, ...]  # 블록 글의 수 — 제목 · 7마디 번호 문단의 조항 번호는 pair_heading이 보므로 뺀다
    icons: tuple[str, ...]
    table: _TableShape | None


@dataclass(frozen=True)
class _Insert:
    pos: int  # 이쪽 원문 글자 위치(Python) — API로 낼 때 UTF-16으로
    line: int  # 얹은 뒤 그 블록이 시작하는 줄
    text: str


@dataclass(frozen=True)
class PairSide:
    """짝 검사의 한쪽 — 언어와 해석한 원문 · 나무. 블록 색인은 처음 물을 때 한 번 만든다 — 캐시에 둔 다른 언어 쪽(D30)은 미리보기마다 다시 만들지 않는다."""

    lang: str
    parsed: ParsedDocument
    tree: DocTree

    @cached_property
    def _blocks(self) -> dict[str, _Block]:
        """표지가 있는 블록을 원문 차례로 — 같은 표지가 둘이면 먼저 나온 것(D12 — 저장이 둘째를 새 표지로 바꾼다)."""
        nodes = _collect_leaf_nodes(self.tree)
        blocks: dict[str, _Block] = {}
        for ref in self.parsed.blocks:
            if ref.id is not None and ref.id not in blocks:
                blocks[ref.id] = _read_block(ref, nodes.get(ref.line_start))
        return blocks


def build_pair_side(lang: str, source: str) -> PairSide:
    parsed = parse_document(source)
    return PairSide(lang, parsed, build_doc_tree(parsed))


def check_pairs(mine: PairSide, other: PairSide) -> list[Issue]:
    """이쪽(mine) 원문의 짝 검사 — 줄 · block_id · 고침은 이쪽 글 기준. 짝 없음은 블록이 빠진 쪽에만, 나머지는 두 쪽이 같은 짝에
    함께 받는다. 표지가 없는 블록(저장 전 새 블록)은 짝을 짓지 않는다. 차례는 collect_checks와 같다(줄 → 막음 먼저 → 코드)."""
    ours, theirs = mine._blocks, other._blocks
    issues = _check_front_matter(mine.parsed, other.parsed)
    issues.extend(_check_missing(mine, other))
    out_of_order = _find_out_of_order(mine, other)
    for block_id, block in ours.items():
        partner = theirs.get(block_id)
        if partner is not None:
            issues.extend(_check_pair(block, partner, is_in_order=block_id not in out_of_order))
    return sorted(issues, key=lambda issue: (issue.line, issue.severity != "block", issue.code))


def find_insert_spot(mine: PairSide, other: PairSide, block_id: str) -> tuple[int, int]:
    """(글 위치, 줄) — other에만 있는 블록을 mine에 넣을 자리. 줄은 얹은 뒤 그 블록이 시작할 줄(글 끝을 넘을 수 있다)."""
    theirs = other._blocks
    if block_id not in theirs:
        raise ValueError(f"block {block_id} is not in the {other.lang} source")
    anchor = next(found for found_id, found in _iter_anchors(mine._blocks, theirs) if found_id == block_id)
    after = anchor.ref.line_end - 1 if anchor is not None else _find_top_spot(mine.parsed)
    insert = _build_insert(mine.parsed, after, read_block_text(other.parsed, theirs[block_id].ref))
    return insert.pos, insert.line


def read_block_text(parsed: ParsedDocument, block: BlockRef) -> str:
    """표지까지 포함한 블록 원문 — 표 · 울타리는 위 표지 줄부터, 목록 · 인용 안이면 그 줄의 머리("- " · "> ")까지, 끝 줄바꿈 없이."""
    return "\n".join(parsed.lines[_find_text_start(block) : block.line_end])


def _find_text_start(block: BlockRef) -> int:
    return block.line_start - 1 if block.kind in ("table", "fence") and block.marker is not None else block.line_start


def _check_front_matter(mine: ParsedDocument, other: ParsedDocument) -> list[Issue]:
    """못 읽는 머리가 한쪽에라도 있으면 보지 않는다 — 모든 칸이 다르다고 나오고, front_matter_invalid가 이미 막는다."""
    if not (_can_read_header(mine) and _can_read_header(other)):
        return []
    issues: list[Issue] = []
    for key in PAIRED_FRONT_MATTER:
        ours = mine.front_matter.get(key, "").strip()
        theirs = other.front_matter.get(key, "").strip()
        if ours != theirs:
            issues.append(Issue("pair_front_matter", "block", 0, {"field": key, "mine": ours or EMPTY_VALUE, "other": theirs or EMPTY_VALUE}))
    return issues


def _can_read_header(parsed: ParsedDocument) -> bool:
    return all(issue.code != "front_matter_invalid" for issue in parsed.issues)


def _check_missing(mine: PairSide, other: PairSide) -> list[Issue]:
    """other에만 있는 블록마다 넣을 자리의 고침 하나 — 같은 자리에 여럿이면 other 차례로 이어 얹힌다(고침마다 앞을 빈 줄로 가른다)."""
    ours, theirs = mine._blocks, other._blocks
    top = _find_top_spot(mine.parsed)
    issues: list[Issue] = []
    for block_id, anchor in _iter_anchors(ours, theirs):
        if block_id in ours:
            continue
        after = anchor.ref.line_end - 1 if anchor is not None else top
        insert = _build_insert(mine.parsed, after, read_block_text(other.parsed, theirs[block_id].ref))
        fix = (TextEdit(insert.pos, insert.pos, insert.text),)
        issues.append(Issue("pair_missing", "block", insert.line, {"lang": other.lang}, block_id, fix))
    return issues


def _iter_anchors(ours: Mapping[str, _Block], theirs: Mapping[str, _Block]) -> Iterator[tuple[str, _Block | None]]:
    """theirs 차례의 블록마다 (표지, 그 앞에서 ours에도 있는 가장 가까운 블록의 이쪽 블록) — 한 번 훑어 모든 빠진 블록의 자리를 찾는다."""
    anchor: _Block | None = None
    for block_id in theirs:
        yield block_id, anchor
        if block_id in ours:
            anchor = ours[block_id]


def _find_top_spot(parsed: ParsedDocument) -> int:
    """앞에 짝 블록이 없는 블록을 넣을 줄(이 줄 뒤에) — 이쪽 첫 블록 앞(머리 뒤), 블록이 없으면 마지막 글 줄 뒤, 글이 없으면 -1(맨 앞)."""
    if parsed.blocks:
        return _find_text_start(parsed.blocks[0]) - 1
    return next((n for n in range(len(parsed.lines) - 1, -1, -1) if parsed.lines[n].strip()), -1)


def _build_insert(parsed: ParsedDocument, after: int, text: str) -> _Insert:
    """after 줄 뒤(짝 블록의 끝 줄, 없으면 _find_top_spot)에 빈 줄로 갈라 넣는다 — 앞 글과 붙으면 한 문단이 되고, 뒤 글과
    붙으면 표의 행 · setext 제목이 된다."""
    head = _QUOTE_HEAD_RE.match(text)
    blank = head.group() if head else ""
    if after < 0:
        return _Insert(0, 0, text + "\n" + blank + "\n")
    lines = parsed.lines
    is_after_blank = _is_blank(lines[after], blank)
    has_text_next = after + 1 < len(lines) and not _is_blank(lines[after + 1], blank)
    lead = "\n" if is_after_blank else "\n" + blank + "\n"
    tail = "\n" + blank if has_text_next else ""
    pos = parsed.line_starts[after] + len(lines[after])
    return _Insert(pos, after + (1 if is_after_blank else 2), lead + text + tail)


def _is_blank(line: str, blank: str) -> bool:
    """가르는 빈 줄 — 넣는 블록과 같은 인용 안의 빈 줄(">")도. 이미 있으면 빈 줄을 하나 더 넣지 않는다."""
    return line.rstrip() in ("", blank)


def _find_out_of_order(mine: PairSide, other: PairSide) -> set[str]:
    """영어 차례에 놓은 다른 언어 자리의 가장 긴 증가 부분열 밖 — 두 쪽 검사가 같은 블록을 고르게 늘 영어(PRIMARY_LANG)를 기준으로."""
    primary, secondary = (other, mine) if other.lang == PRIMARY_LANG else (mine, other)
    positions = {block_id: index for index, block_id in enumerate(secondary._blocks)}
    paired = [block_id for block_id in primary._blocks if block_id in positions]
    kept = _find_in_order([positions[block_id] for block_id in paired])
    return {block_id for block_id in paired if positions[block_id] not in kept}


def _find_in_order(values: Sequence[int]) -> set[int]:
    """가장 긴 증가 부분열의 값들. O(n log n). compare.py와 같은 셈 — compare는 DB를 들여 이 순수 모듈이 부를 수 없다."""
    tail_values: list[int] = []
    tail_positions: list[int] = []
    previous = [-1] * len(values)
    for position, value in enumerate(values):
        index = bisect.bisect_left(tail_values, value)
        if index > 0:
            previous[position] = tail_positions[index - 1]
        if index == len(tail_values):
            tail_values.append(value)
            tail_positions.append(position)
        else:
            tail_values[index] = value
            tail_positions[index] = position
    kept: set[int] = set()
    position = tail_positions[-1] if tail_positions else -1
    while position != -1:
        kept.add(values[position])
        position = previous[position]
    return kept


def _check_pair(block: _Block, partner: _Block, *, is_in_order: bool) -> list[Issue]:
    """같은 표지의 두 블록 — 종류가 다르면 제목 · 표 모양은 견주지 않는다(종류가 먼저 맞아야 한다)."""
    line, block_id = block.ref.line_start, block.ref.id
    issues: list[Issue] = []
    if block.kind != partner.kind:
        issues.append(Issue("pair_kind", "block", line, {"mine": block.kind, "other": partner.kind}, block_id))
    elif _is_heading_different(block, partner):
        issues.append(Issue("pair_heading", "block", line, {"mine": _format_heading(block), "other": _format_heading(partner)}, block_id))
    elif block.table is not None and partner.table is not None:
        if block.table.size != partner.table.size:
            mine_size, other_size = _format_size(block.table, partner.table), _format_size(partner.table, block.table)
            issues.append(Issue("pair_table_size", "block", line, {"mine": mine_size, "other": other_size}, block_id))
        elif block.table.spans != partner.table.spans:
            issues.append(Issue("pair_table_merge", "block", line, block_id=block_id))
    if block.icons != partner.icons:
        issues.append(Issue("pair_icons", "block", line, {"mine": _join(block.icons), "other": _join(partner.icons)}, block_id))
    if not is_in_order:
        issues.append(Issue("pair_order", "block", line, block_id=block_id))
    if block.kind in _UNREAD_KINDS or partner.kind in _UNREAD_KINDS:
        return issues
    mine_left, other_left = find_unmatched_numbers(block.numbers, partner.numbers)
    if mine_left or other_left:
        issues.append(Issue("pair_numbers", "warn", line, {"mine": _format_numbers(mine_left), "other": _format_numbers(other_left)}, block_id))
    if block.text == partner.text and _WORD_RE.search(block.text):
        issues.append(Issue("pair_same_text", "warn", line, block_id=block_id))
    return issues


def _is_heading_different(block: _Block, partner: _Block) -> bool:
    """제목은 단계 · 조항 번호를, 문단은 한쪽이라도 7마디 이상 번호(조항 문단)일 때 번호를 견준다. 번호 끝 점 꼴은 보지 않는다."""
    if block.kind == "heading":
        return (block.level, block.clause) != (partner.level, partner.clause)
    if block.kind == "para" and (_is_clause_paragraph(block) or _is_clause_paragraph(partner)):
        return block.clause != partner.clause
    return False


def _is_clause_paragraph(block: _Block) -> bool:
    return block.clause is not None and len(block.clause) >= PARAGRAPH_CLAUSE_MIN_DEPTH


def _format_heading(block: _Block) -> str:
    number = ".".join(map(str, block.clause)) if block.clause else ""
    if block.level is not None:
        return ("#" * block.level + " " + number).rstrip()
    return number or EMPTY_VALUE


def _format_size(shape: _TableShape, against: _TableShape) -> str:
    rows, columns, header_rows = shape.size
    size = f"{rows}×{columns}"
    return size if header_rows == against.size[2] else f"{size} ({header_rows})"


def _format_numbers(values: Sequence[float]) -> str:
    shown = [_format_number(value) for value in values[:SHOWN_NUMBERS]]
    if len(values) > SHOWN_NUMBERS:
        shown.append("…")
    return _join(shown)


def _format_number(value: float) -> str:
    """적힌 꼴에 가깝게 — 30.0은 30, 0.00001은 1e-05가 아니라 0.00001."""
    return str(int(value)) if value.is_integer() else format(Decimal(repr(value)), "f")


def _join(values: Sequence[str]) -> str:
    return ", ".join(values) or EMPTY_VALUE


def _collect_leaf_nodes(tree: DocTree) -> dict[int, Node]:
    """표지 블록이 되는 나무 노드를 첫 줄로 — 목록 · 인용 · 상자 안까지(compare.py 블록 미리보기와 같은 짝짓기)."""
    nodes: dict[int, Node] = {}
    stack: list[Node] = list(reversed(tree["blocks"]))
    while stack:
        node = stack.pop()
        if node["t"] in _LEAF_KINDS:
            nodes.setdefault(node["line"], node)
        elif node["t"] == "list":
            stack.extend(child for item in reversed(node["items"]) for child in reversed(item["blocks"]))
        elif "blocks" in node:
            stack.extend(reversed(node["blocks"]))
    return nodes


def _read_block(ref: BlockRef, node: Node | None) -> _Block:
    """견줄 값을 한 번에 — 종류 · 제목 단계와 번호 · 글 · 수 · 아이콘 · 표 모양."""
    if node is None:  # 나무가 표지 블록마다 노드를 두므로 오지 않는다 — 와도 짝은 짓고 견줄 글이 없을 뿐
        return _Block(ref, _FALLBACK_KINDS[ref.kind], None, None, "", (), (), None)
    kind = node["t"]
    texts: list[str] = []
    icons: list[str] = []
    table = None
    if kind == "table":
        for row in node["rows"]:
            for cell in row["cells"]:
                _read_inlines(cell["c"], texts, icons)
                texts.append(" ")
        spans = tuple(tuple((cell["cs"], cell["rs"]) for cell in row["cells"]) for row in node["rows"])
        table = _TableShape((len(node["rows"]), len(node["aligns"]), node["header_rows"]), spans)
    elif kind not in _UNREAD_KINDS:
        _read_inlines(node["c"], texts, icons)
    text = "".join(texts).strip()
    clause = read_clause_number(text) if kind in ("heading", "para") else None
    counted = text
    if clause is not None and (kind == "heading" or len(clause[0]) >= PARAGRAPH_CLAUSE_MIN_DEPTH):
        counted = text[clause[2] :]
    return _Block(
        ref=ref,
        kind=kind,
        level=node.get("level"),
        clause=clause[0] if clause is not None else None,
        text=" ".join(text.split()),
        numbers=tuple(extract_numbers(counted)),
        icons=tuple(icons),
        table=table,
    )


def _read_inlines(nodes: Sequence[Node], texts: list[str], icons: list[str]) -> None:
    """인라인 글(text · code · raw의 v, soft · br은 공백)과 아이콘 키를 차례대로 — 그림 alt · 링크 주소는 글이 아니다."""
    for node in nodes:
        kind = node["t"]
        if kind in ("text", "code", "raw"):
            texts.append(node["v"])
        elif kind in ("soft", "br"):
            texts.append(" ")
        elif kind == "icon":
            icons.append(node["key"])
        if "c" in node:
            _read_inlines(node["c"], texts, icons)
