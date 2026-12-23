"""짝 검사(D24) — 두 언어 원문을 같은 블록 표지로 짝지어 어긋남을 이쪽(mine) 원문의 줄 · 표지 · 고침으로 낸다(흐름도의 모양은 flowcharts.py).
미리보기 · 얼림 · 짝 보기가 이 판정 하나를 쓴다. 순수 — stdlib · 방언 · 적힌 번호 떼기만(tests/pairs/test_check_pairs.py가 import를 본다)."""

import bisect
import hashlib
import re
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from functools import cached_property
from typing import Any, Literal, TypeVar

from app.dialect import (
    BlockRef,
    DocTree,
    Issue,
    ParsedDocument,
    TextEdit,
    add_draft_mark,
    apply_edits,
    build_doc_tree,
    build_number_edit,
    parse_document,
    remove_draft_marks,
)
from app.dialect.flowchart.change import get_written_text
from app.dialect.flowchart.check import shorten_label, sketch_box
from app.dialect.flowchart.labels import list_labels
from app.dialect.flowchart.types import Flowchart
from app.dialect.link_labels import index_labels, iter_links, rewrite_label_numbers, show_numbers_only
from app.dialect.numbers import StepNumbers, number_clauses
from app.dialect.positions import read_visible_text
from app.pairs.flowcharts import check_flowchart_shape, format_flowchart_names, read_pair_chart
from app.pairs.links import Link, build_link_fix, find_missing_links, format_link_names
from app.pairs.numbers import extract_numbers, find_unmatched_numbers
from app.pairs.units import UnitGroups, compare_unit_groups, format_unit_values, read_unit_groups
from app.pairs.wrong_lang import has_untranslated_row, is_mostly_wrong_lang, is_wrong_lang_text
from app.templates.numbering import split_typed_number

PAIRED_FRONT_MATTER = ("doc_no", "type", "rev")  # 두 언어가 같아야 하는 머리 칸 — title · dept · lang은 언어마다 다르다
LANG_FRONT_MATTER = ("title", "dept")  # 그 언어로 써야 하는 머리 칸 — pair_wrong_lang이 본다
PRIMARY_LANG = "en"  # 차례 판정의 기준 — 두 쪽 검사가 같은 블록에 pair_order를 달게 늘 영어 차례로 본다
SHOWN_NUMBERS = 5  # pair_numbers 문구에 쪽마다 보이는 수 — 넘으면 "…"를 붙인다
SHOWN_TEXT_CHARS = 40  # pair_missing 문구에 보이는 블록 글의 길이 — 검사 판에서 한두 줄
EMPTY_VALUE = "—"  # 끼울 값이 없을 때(빈 머리 칸 · 아이콘 없음 · 번호 없음) — 문구가 "이쪽 , 다른 언어 4"처럼 비지 않게
TEXT_HASH_CHARS = 16  # 블록 글 해시의 길이(16진수 = 64비트) — 한 문서 안에서 글이 그대로인지만 가르면 되고, 1,700행 응답에 두 쪽씩 실린다
_LEAF_KINDS = frozenset({"heading", "para", "figure", "table", "code", "flowchart"})  # 표지 블록(BlockRef)이 되는 나무 노드 — compare.py와 같다
_FALLBACK_KINDS = {"heading": "heading", "paragraph": "para", "table": "table", "fence": "code"}  # 나무 노드를 못 찾은 블록의 종류
_SPACES_RE = re.compile(r"[^\S\t\n]+")  # 표의 블록 글에서 칸 사이 탭 · 줄 사이 줄바꿈만 남기고 모을 공백
_CELL_EDGE_RE = re.compile(r" ?([\t\n]) ?")  # 모은 뒤 칸 가장자리의 빈칸 — 글자로 안 남는 아이콘이 칸 앞에 있으면 생긴다
_WORD_RE = re.compile(r"[^\W\d_]{2,}|[가-힣]")  # 글자 둘 이상 이어진 낱말, 한글은 한 글자도("예" · "끝") — "N/A" · 숫자 · 기호만인 글은 두 언어가 같아도 된다
_LINE_HEAD_RE = re.compile(r"[ \t>]*")  # 줄 앞의 들여쓰기 · 인용 머리 — 감싸는 상자의 여닫는 줄이 같은 목록 항목 · 인용 안에 있게
_QUOTE_HEAD_RE = re.compile(r"(?:[ \t]*>)*")  # 넣는 블록 첫 줄의 인용 머리 — 앞뒤 빈 줄도 그 인용 안의 빈 줄(">")이어야 인용이 끊기지 않는다
_LAYER_TOKENS = frozenset({"bullet_list", "ordered_list", "list_item", "blockquote"})  # 블록을 둘러싸는 겹의 토큰(_open · _close 앞) — 상자 container_*와 함께
_LEAF_TOKENS = frozenset({"heading_open", "paragraph_open", "table_open", "fence"})  # 표지 블록(BlockRef)이 되는 토큰 — 방언 collect_blocks와 같다

Node = dict[str, Any]
Value = TypeVar("Value")
Untranslated = Literal["same_text", "wrong_lang"]


@dataclass(frozen=True)
class _TableShape:
    size: tuple[int, int, int]  # 행 · 열 · 머리 행
    spans: tuple[tuple[tuple[int, int], ...], ...]  # 줄마다 보이는 칸의 (colspan, rowspan) — 크기가 같으면 이것이 같을 때만 병합 모양이 같다


@dataclass(frozen=True)
class _Text:
    """두 언어를 견주는 글 하나 — 블록 글 전체, 흐름도는 상자 · 화살표 글마다. 상자 하나가 문단 하나 몫이라 모아서 견주면 두 상자의 값이 서로
    바뀐 것을 놓친다."""

    text: str  # 공백을 모은 글(인라인 글 · 표는 모든 칸)
    counted: str  # 수 · 단위를 읽는 글 — 공백은 그대로. 조항 번호는 앱이 세는 것이라 글에 없고, 제목에 적어 둔 것과 링크 이름표의 번호는 뺀다
    line: int
    rows: tuple[str, ...] = ()  # 표의 줄마다 글 — 번역 안 된 줄이 있는지(pair_wrong_lang)
    name: str = ""  # 흐름도 글의 이름 — 문구에 보인다([격리] · "아니오")
    is_arrow: bool = False
    is_written: bool = True  # 거짓이면 글이 빈 흐름도 상자(get_written_text — 자리 표시 id만 보이는 것도) — 적은 쪽과는 견줄 글이 없다(모양 검사가 빠진 글로 알린다)

    @cached_property
    def numbers(self) -> tuple[float, ...]:
        """글의 수 — 단위와 함께 처음 물을 때 한 번. 캐시에 둔 다른 언어 쪽(D30)은 미리보기마다 다시 읽지 않는다."""
        return tuple(extract_numbers(self.counted))

    @cached_property
    def units(self) -> UnitGroups:
        return read_unit_groups(self.counted)


@dataclass(frozen=True)
class PairBlock:
    ref: BlockRef
    kind: str  # 나무 노드 종류 — heading · para · figure · table · code · flowchart
    level: int | None = None  # 제목 단계
    number: str = ""  # 제목의 조항 번호("5.3") — 앱이 센 것. 두 언어의 짜임이 같으면 번호도 같아 있는지만 견주고, AI에 어느 조항인지 알릴 때 쓴다. 번호 없음 제목과 그 아래는 빈 글
    typed: str = ""  # 사람이 제목에 적어 둔 번호 — 검사 typed_numbers가 지우라고 알린다
    texts: Mapping[str, _Text] = field(default_factory=dict)  # 짝 열쇠 → 글 — 열쇠는 흐름도만 상자 · 화살표 이름(list_labels), 그 밖은 빈 글 하나. 코드 · 읽지 못한 흐름도는 견줄 글이 없다
    icons: tuple[str, ...] = ()
    links: tuple[str | None, ...] = ()  # 링크로 읽힌 주소의 차례(문서 안 링크는 #표지) — 정의가 없는 참조식 링크는 글자라 여기 없다
    link_names: tuple[str, ...] = ()  # links와 같은 차례의 이름표 — 보이는 그대로
    table: _TableShape | None = None
    chart: Flowchart | None = None  # 읽은 흐름도 — 모양을 견준다
    plain: str = ""  # 화면에 보이는 글에서 적어 둔 조항 번호를 뺀 것 — 표는 칸 사이 탭 · 줄 사이 줄바꿈, 흐름도는 글마다 한 줄, 코드와 못 그린 흐름도는 원문 글
    addressed: str | None = None  # 링크 이름표의 번호 자리에 가리킨 표지를 둔 plain — 그런 이름표가 없으면 None(plain과 같다)
    asked: str | None = None  # AI가 번역을 점검할 때 보일 plain — 링크는 이름표가 아니라 가리킨 조항의 번호로. 그런 링크가 없으면 None

    @property
    def steady(self) -> str:
        """앱이 센 번호가 하나도 들지 않은 블록 글 — 위에 조항이 늘어 링크 이름표의 번호만 밀린 것은 글이 바뀐 것이 아니고, 두 언어의 번호가 잠시 어긋나 있어도 같은 글은 같다."""
        return self.plain if self.addressed is None else self.addressed

    @cached_property
    def text_hash(self) -> str:
        """블록 글의 해시 — 초안 확인 · 버리기가 "화면에서 본 그 글인지"를, 번역 확인(A6)이 "그 뒤로 바뀌지 않았는지"를 이것으로 본다. 조항 번호가 들지
        않아 위에 조항이 늘거나 적어 둔 번호를 지워도 그대로다."""
        return hashlib.sha256(self.steady.encode()).hexdigest()[:TEXT_HASH_CHARS]


@dataclass(frozen=True)
class PairInsert:
    pos: int  # 이쪽 원문 글자 위치(Python) — API로 낼 때 UTF-16으로
    line: int  # 얹은 뒤 그 블록(여럿이면 첫 블록)이 시작하는 줄
    text: str


@dataclass(frozen=True)
class MissingBlock:
    """이쪽에 넣을 블록 하나 — 다른 언어에만 있다. 글은 표지 · 머리째이고 초안 표시까지 정해져 있다(build_missing_block)."""

    block_id: str
    anchor_id: str | None  # 다른 언어 차례에서 바로 앞의 짝 블록(list_insert_anchors)
    text: str


@dataclass(frozen=True)
class _Layer:
    """표지 블록을 둘러싼 한 겹 — 상자(:::) · 목록 · 목록 항목 · 인용. 짝 없음 고침이 다른 언어와 같은 겹에 들어가게 쓴다."""

    kind: str  # 여는 토큰 종류(container_why_open · ordered_list_open · list_item_open · blockquote_open …) — 두 언어의 같은 깊이 겹이 같은 겹인지 본다
    first: int  # 여는 줄 — 이 겹 밖 앞에 넣으면 이 줄 앞에
    last: int  # 끝 줄(상자는 닫는 ":::" 줄) — 이 겹 밖 뒤에 넣으면 이 줄 뒤에

    @property
    def box(self) -> str | None:
        """상자의 이름(why · note · warning) — 목록 · 인용이면 None."""
        return self.kind.removeprefix("container_").removesuffix("_open") if self.kind.startswith("container_") else None


@dataclass(frozen=True)
class PairSide:
    """짝 검사의 한쪽 — 언어와 해석한 원문 · 나무. 블록 색인은 처음 물을 때 한 번 만든다 — 캐시에 둔 다른 언어 쪽(D30)은 미리보기마다 다시 만들지 않는다."""

    lang: str
    parsed: ParsedDocument
    tree: DocTree

    @cached_property
    def blocks(self) -> dict[str, PairBlock]:
        """표지가 있는 블록을 원문 차례로 — 같은 표지가 둘이면 먼저 나온 것(D12 — 저장이 둘째를 새 표지로 바꾼다)."""
        blocks: dict[str, PairBlock] = {}
        for ref in self.parsed.blocks:
            if ref.id is not None and ref.id not in blocks:
                blocks[ref.id] = _read_block(ref, self.nodes.get(ref.line_start))
        return blocks

    @cached_property
    def numbers(self) -> dict[str, str]:
        """표지 → 앱이 센 번호 — 문서 안 링크가 가리킨 조항의 번호를 물을 때."""
        return index_labels(number_clauses(self.parsed, steps=self.tree["steps"]))

    @cached_property
    def nodes(self) -> dict[int, Node]:
        """표지 블록의 첫 줄 → 나무 노드 — 표의 칸마다 보이는 글을 물을 때."""
        return _collect_leaf_nodes(self.tree)

    @cached_property
    def outline(self) -> dict[str, tuple[Any, ...]]:
        """표지 → 그 블록에서 보이는 것과 둘러싼 겹의 종류 — 원문 한 곳을 고친 뒤 다른 블록이 그대로인지 견준다. 줄 번호는 넣지 않는다(위에서 글이 늘면 밀린다)."""
        return {
            block_id: (
                block.kind, block.level, block.ref.is_unnumbered, block.typed, block.steady, block.icons, block.table, block.ref.is_draft, block.links,
                tuple(layer.kind for layer in self._layers.get(block.ref.line_start, ())),
            )
            for block_id, block in self.blocks.items()
        }

    def reparse(self, source: str) -> "PairSide":
        """고친 원문을 같은 언어 · 같은 번호 세는 법으로 다시 해석한다."""
        return build_pair_side(self.lang, source, steps=self.tree["steps"])

    def list_boxes(self, block_id: str) -> tuple[str, ...]:
        """그 블록이 든 상자의 이름, 바깥부터 — 상자의 여닫는 줄은 블록 밖이라 블록 글에는 없다."""
        return tuple(layer.box for layer in self._layers.get(self.blocks[block_id].ref.line_start, ()) if layer.box is not None)

    def find_token(self, block_id: str) -> int | None:
        """그 블록을 여는 토큰의 자리(parsed.tokens) — 글 조각의 원문 자리를 물을 때."""
        return self._token_indexes.get(block_id)

    @cached_property
    def _token_indexes(self) -> dict[str, int]:
        found: dict[str, int] = {}
        for index, token in enumerate(self.parsed.tokens):
            if token.type in _LEAF_TOKENS and "id" in token.attrs:
                found.setdefault(str(token.attrs["id"]), index)
        return found

    @cached_property
    def _layers(self) -> dict[int, tuple[_Layer, ...]]:
        """표지 블록 첫 줄 → 둘러싼 겹(바깥부터). 짝 없음 고침의 자리를 찾을 때만 처음 만든다."""
        return _read_layers(self.parsed)


def build_pair_side(lang: str, source: str, *, steps: StepNumbers) -> PairSide:
    """steps는 그 판의 규칙(RuleSet.numbering_steps) — 짝 보기의 행과 AI에 알리는 조항 번호가 이것으로 센 것이다."""
    parsed = parse_document(source)
    return PairSide(lang, parsed, build_doc_tree(parsed, steps=steps))


def check_pairs(mine: PairSide, other: PairSide) -> list[Issue]:
    """이쪽(mine) 원문의 짝 검사 — 줄 · block_id · 고침은 이쪽 글 기준. 짝 없음은 블록이 빠진 쪽에만, 나머지는 두 쪽이 같은 짝에
    함께 받는다. 표지가 없는 블록(저장 전 새 블록)은 짝을 짓지 않는다. 차례는 collect_checks와 같다(줄 → 막음 먼저 → 코드)."""
    ours, theirs = mine.blocks, other.blocks
    issues = _check_front_matter(mine.parsed, other.parsed)
    issues.extend(_check_front_matter_lang(mine, other))
    issues.extend(_check_missing(mine, other))
    out_of_order = _find_out_of_order(mine, other)
    for block_id, block in ours.items():
        partner = theirs.get(block_id)
        if partner is not None:
            issues.extend(_check_pair(block, partner, mine, other, is_in_order=block_id not in out_of_order))
    issues.extend(_check_boxes(mine, other))
    return sorted(issues, key=lambda issue: (issue.line, issue.severity != "block", issue.code))


def find_insert_spot(mine: PairSide, other: PairSide, block_id: str) -> tuple[int, int]:
    """(글 위치, 줄) — other에만 있는 블록을 mine에 넣을 자리. 줄은 얹은 뒤 그 블록이 시작할 줄(글 끝을 넘을 수 있다)."""
    insert = build_missing_insert(mine, other, block_id)
    return insert.pos, insert.line


def find_untranslated(mine: PairSide, other: PairSide, block_id: str) -> Untranslated | None:
    """두 쪽에 다 있는 블록의 이쪽 글이 번역되지 않은 채인지 — pair_same_text · pair_wrong_lang과 같은 판정이다. wrong_lang은 글자의 절반 넘게 다른 언어일 때만:
    반쯤 옮긴 글은 사람이 쓰던 것이라 AI 초안이 건드리지 않는다(D78)."""
    block, partner = mine.blocks[block_id], other.blocks[block_id]
    pairs = _pair_texts(block, partner)
    if _is_same_text(block, partner, pairs):
        return "same_text"
    if _find_left_text(pairs, mine.lang) is None:
        return None
    return "wrong_lang" if is_mostly_wrong_lang(" ".join(text.text for text in block.texts.values()), mine.lang) else None


def list_insert_anchors(mine: PairSide, other: PairSide) -> dict[str, str | None]:
    """other의 블록마다 build_missing_insert에 줄 anchor_id — 그 앞에서 mine에도 있는 가장 가까운 블록의 표지."""
    return dict(_iter_anchors(mine.blocks, other.blocks))


def read_block_text(parsed: ParsedDocument, block: BlockRef) -> str:
    """표지까지 포함한 블록 원문 — 표 · 울타리는 위 표지 줄부터, 목록 · 인용 안이면 그 줄의 머리("- " · "> ")까지, 끝 줄바꿈 없이."""
    return "\n".join(parsed.lines[_find_text_start(block) : block.line_end])


def find_block_range(parsed: ParsedDocument, block: BlockRef) -> tuple[int, int]:
    """read_block_text의 글이 원문에서 차지하는 자리(끝 줄바꿈 앞까지)."""
    last = block.line_end - 1
    return parsed.line_starts[_find_text_start(block)], parsed.line_starts[last] + len(parsed.lines[last])


def rewrite_block_text(parsed: ParsedDocument, block: BlockRef, edits: Sequence[TextEdit]) -> str:
    """read_block_text의 글에 그 블록 안의 고침(원문 위치)을 얹은 것 — 글 조각만 바꾼 사본을 다른 언어에 넣을 때."""
    base = parsed.line_starts[_find_text_start(block)]
    return apply_edits(read_block_text(parsed, block), [TextEdit(edit.start - base, edit.end - base, edit.text) for edit in edits])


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


def _check_front_matter_lang(mine: PairSide, other: PairSide) -> list[Issue]:
    """머리 title · dept에 다른 언어의 글이 남았는지 — 이쪽 칸만. 두 칸이 같아도 낸다(사본 직후 영어 머리말에 한국어 제목이 찍힌다 — 블록과 달리 머리에는 pair_same_text가 없다)."""
    if not (_can_read_header(mine.parsed) and _can_read_header(other.parsed)):
        return []
    issues: list[Issue] = []
    for key in LANG_FRONT_MATTER:
        ours = mine.parsed.front_matter.get(key, "").strip()
        if is_wrong_lang_text(ours, mine.lang):
            issues.append(Issue("pair_header_lang", "warn", 0, {"field": key}))
    return issues


def _can_read_header(parsed: ParsedDocument) -> bool:
    return all(issue.code != "front_matter_invalid" for issue in parsed.issues)


def _check_missing(mine: PairSide, other: PairSide) -> list[Issue]:
    """other에만 있는 블록마다 이슈 하나, 넣을 자리의 고침 하나 — 같은 자리에 여럿이면 other 차례로 이어 얹힌다(고침마다 앞을 빈 줄로 가른다). 이쪽에 없는 상자에
    든 블록들은 고침 하나가 상자째 넣으므로 첫 블록에만 고침이 있다 — 블록마다 있으면 누를 때마다 상자가 하나씩 생긴다."""
    ours = mine.blocks
    missing = [build_missing_block(other, block_id, anchor) for block_id, anchor in _iter_anchors(ours, other.blocks) if block_id not in ours]
    issues: list[Issue] = []
    for group, insert in _build_inserts(mine, other, missing):
        for block in group:
            fix = (TextEdit(insert.pos, insert.pos, insert.text),) if block is group[0] else ()
            args = {"lang": other.lang, "text": _shorten_text(other.blocks[block.block_id].plain) or EMPTY_VALUE}
            issues.append(Issue("pair_missing", "block", insert.line, args, block.block_id, fix))
    return issues


def _shorten_text(plain: str) -> str:
    """검사 줄에 보일 블록 글의 앞머리 — 빠진 문단이 여럿이면 자리(줄)가 모두 같아 글이 있어야 가른다."""
    text = " ".join(plain.split())
    return text if len(text) <= SHOWN_TEXT_CHARS else text[:SHOWN_TEXT_CHARS].rstrip() + "…"


def _check_boxes(mine: PairSide, other: PairSide) -> list[Issue]:
    """짝인 두 블록이 든 상자(Why · 참고 · 주의)가 다르다 — 글과 종류가 같아 다른 검사는 모르는데 인쇄에서는 상자가 사라진다. 고침(다른 언어의 상자로 감싸기)은 상자가
    없는 쪽에만 있고, 상자에 문단이 여럿이면 첫 문단의 고침이 모두를 감싼다. 상자를 벗기는 고침은 내지 않는다 — 어느 쪽이 맞는지는 사람만 안다."""
    if ":::" not in mine.parsed.source and ":::" not in other.parsed.source:
        return []
    issues: list[Issue] = []
    wrapped: set[str] = set()
    for block_id, block in mine.blocks.items():
        if block_id not in other.blocks:
            continue
        ours, theirs = mine.list_boxes(block_id), other.list_boxes(block_id)
        if ours == theirs:
            continue
        fix: tuple[TextEdit, ...] = ()
        if block_id not in wrapped:
            members, fix = _build_box_fix(mine, other, block_id)
            wrapped.update(members)
        issues.append(Issue("pair_box", "block", block.ref.line_start, {"mine": _join(ours), "other": _join(theirs)}, block_id, fix))
    return issues


def _build_box_fix(mine: PairSide, other: PairSide, block_id: str) -> tuple[list[str], tuple[TextEdit, ...]]:
    """(감싼 블록들, 고침) — 다른 언어에서 이 블록이 든 상자의 블록들이 이쪽에서도 한 겹에 이어져 있고 상자만 없을 때. 아니면 빈 것(문구만 낸다)."""
    ours = mine._layers.get(mine.blocks[block_id].ref.line_start, ())
    theirs = other._layers.get(other.blocks[block_id].ref.line_start, ())
    kinds = [layer.kind for layer in ours]
    depth = next((n for n, layer in enumerate(theirs) if layer.box is not None and [one.kind for one in (*theirs[:n], *theirs[n + 1 :])] == kinds), None)
    if depth is None:
        return [], ()
    box, name = theirs[depth], theirs[depth].box
    members = [found_id for found_id, block in other.blocks.items() if box in other._layers.get(block.ref.line_start, ())]
    refs = [mine.blocks[member].ref for member in members if member in mine.blocks]
    every = mine.parsed.blocks
    at = next((n for n, ref in enumerate(every) if ref is refs[0]), -1) if len(refs) == len(members) else -1
    if at < 0 or [ref.line_start for ref in every[at : at + len(refs)]] != [ref.line_start for ref in refs]:
        return [], ()  # 이쪽에 없는 블록이 있거나 사이에 딴 블록이 있다
    layers = [mine._layers.get(ref.line_start, ()) for ref in refs]
    around = [mine._layers.get(ref.line_start, ()) for ref in (*every[max(at - 1, 0) : at], *every[at + len(refs) : at + len(refs) + 1])]
    if any(chain[:depth] != ours[:depth] for chain in layers) or any(len(ours) > depth and chain[: depth + 1] in [layer[: depth + 1] for layer in layers] for chain in around):
        return [], ()  # 다른 목록 항목으로 흩어졌거나, 감쌀 목록에 상자 밖의 항목이 있다
    first = layers[0][depth].first if len(layers[0]) > depth else _find_text_start(refs[0])
    last = layers[-1][depth].last if len(layers[-1]) > depth else refs[-1].line_end - 1
    if any(layer.kind == "list_item_open" and layer.first == first for layer in ours[:depth]):
        return [], ()  # 목록 머리("1. ")가 있는 줄에는 여는 줄을 둘 수 없다
    lines, starts = mine.parsed.lines, mine.parsed.line_starts
    head = _LINE_HEAD_RE.match(lines[first])
    prefix = head.group() if head else ""
    end = starts[last] + len(lines[last])
    return members, (TextEdit(starts[first], starts[first], f"{prefix}::: {name}\n"), TextEdit(end, end, f"\n{prefix}:::"))


def _iter_anchors(ours: Mapping[str, PairBlock], theirs: Mapping[str, PairBlock]) -> Iterator[tuple[str, str | None]]:
    """theirs 차례의 블록마다 (표지, 그 앞에서 ours에도 있는 가장 가까운 블록의 표지) — 한 번 훑어 모든 빠진 블록의 자리를 찾는다."""
    anchor: str | None = None
    for block_id in theirs:
        yield block_id, anchor
        if block_id in ours:
            anchor = block_id


def build_missing_insert(
    mine: PairSide, other: PairSide, block_id: str, anchor_id: str | None = None, *, text: str | None = None, is_draft: bool = False
) -> PairInsert:
    """other에만 있는 블록을 mine에 넣는 고침 — 자리는 _find_insert_line, 글은 그 블록 원문(표지 · 목록 머리 · 들여쓰기째).
    짝 없음 고침(기본)은 다른 언어로 베끼는 것이라 초안 표시를 뗀다(D74). AI 초안(A4)은 text에 옮긴 블록 글(표지 · 머리째, 쓰는 글은 other의 블록 글과 같은 꼴)을
    주고 is_draft로 표시를 단다 — 자리 · 빈 줄 · 겹 안에 드는 것은 같은 길이다. anchor_id(other 차례에서 바로 앞의 짝 블록)는 이미 아는 부르는 쪽만 준다 — 없으면
    여기서 찾고, 앞에 짝이 정말 없으면 mine의 맨 앞이다."""
    if block_id not in other.blocks:
        raise ValueError(f"block {block_id} is not in the {other.lang} source")
    if anchor_id is None:
        anchor_id = next(found for found_id, found in _iter_anchors(mine.blocks, other.blocks) if found_id == block_id)
    [insert] = build_missing_inserts(mine, other, [build_missing_block(other, block_id, anchor_id, text=text, is_draft=is_draft)])
    return insert


def build_missing_block(other: PairSide, block_id: str, anchor_id: str | None, *, text: str | None = None, is_draft: bool = False) -> MissingBlock:
    """넣을 글을 정한다 — text가 없으면 다른 언어의 사본. 초안 표시는 부르는 쪽이 달라고 할 때만 있다."""
    ref = other.blocks[block_id].ref
    body = remove_draft_marks(read_block_text(other.parsed, ref) if text is None else text)
    return MissingBlock(block_id, anchor_id, add_draft_mark(body, ref.kind) if is_draft else body)


def build_missing_inserts(mine: PairSide, other: PairSide, blocks: Sequence[MissingBlock]) -> list[PairInsert]:
    """여러 블록을 함께 넣는 고침 — other 차례로 준다. 이쪽에 없는 상자에 함께 드는 블록들은 고침 하나가 된다: 상자의 여닫는 줄은 블록 밖이라, 블록만 옮기면 Why가 보통
    문단이 되고 블록마다 상자를 두르면 상자가 둘로 갈린다."""
    return [insert for _, insert in _build_inserts(mine, other, blocks)]


def _build_inserts(mine: PairSide, other: PairSide, blocks: Sequence[MissingBlock]) -> list[tuple[list[MissingBlock], PairInsert]]:
    groups: list[tuple[int, _Layer | None, list[MissingBlock]]] = []
    for block in blocks:
        after, box = _find_insert_line(mine, other, block.block_id, block.anchor_id)
        if box is not None and groups and groups[-1][0] == after and groups[-1][1] is box:
            groups[-1][2].append(block)
        else:
            groups.append((after, box, [block]))
    inserts: list[tuple[list[MissingBlock], PairInsert]] = []
    for after, box, group in groups:
        text, lead = (group[0].text, 0) if box is None else _copy_box(other.parsed, box, {block.block_id: block.text for block in group})
        insert = _build_insert(mine.parsed, after, text)
        inserts.append((group, PairInsert(insert.pos, insert.line + lead, insert.text)))
    return inserts


def _copy_box(parsed: ParsedDocument, box: _Layer, texts: Mapping[str, str]) -> tuple[str, int]:
    """(다른 언어의 상자를 여닫는 줄째 베낀 글, 그 안에서 첫 블록이 시작하는 줄) — 넣을 블록은 준 글로 바꾸고, 이쪽에 이미 있거나 넣지 않는 블록은 뺀다."""
    copied: list[str] = []
    lead = 0
    at = box.first
    for ref in parsed.blocks:
        start = _find_text_start(ref)
        if not box.first < start <= box.last:
            continue
        between = parsed.lines[at:start]
        if copied and not copied[-1].strip(" \t>") and between and not between[0].strip(" \t>"):
            between = between[1:]  # 앞 블록을 뺀 자리 — 빈 줄이 겹치지 않게
        copied.extend(between)
        text = texts.get(ref.id or "")
        if text is not None:
            lead = lead or len(copied) + (ref.line_start - start)
            copied.extend(text.split("\n"))
        at = ref.line_end
    copied.extend(parsed.lines[at : box.last + 1])
    return "\n".join(copied), lead


def _find_insert_line(mine: PairSide, other: PairSide, block_id: str, anchor_id: str | None) -> tuple[int, _Layer | None]:
    """(넣을 줄 — 이 줄 뒤에, 빠진 블록과 함께 넣어야 할 다른 언어의 상자 — 이쪽에 이미 있거나 상자 안이 아니면 None). 줄 규칙(앞 짝 블록의 끝 줄 뒤, 없으면 이쪽 첫 블록 앞)은 other에서 빠진 블록도 든 겹 안에서만 —
    기준 블록(앞 짝 블록, 없으면 이쪽 첫 블록)을 둘러싼 겹 가운데 빠진 블록이 들지 않은 바깥 겹이 있으면 그 겹의 끝 줄 뒤
    (앞에 짝이 없으면 여는 줄 앞)에 넣는다. 상자는 여닫는 ":::" 줄이 있어 그 안 블록 끝 줄에 붙이면 사본이 상자에 들고,
    목록 항목 안 Why 상자면 다음 항목이 상자를 닫아 남은 ":::"가 문단이 된다."""
    missing = other._layers.get(other.blocks[block_id].ref.line_start, ())
    if anchor_id is not None:
        anchor = mine.blocks[anchor_id].ref
        layers = mine._layers.get(anchor.line_start, ())
        kept = _count_shared_layers(layers, other._layers.get(other.blocks[anchor_id].ref.line_start, ()), missing)
        return anchor.line_end - 1 if kept == len(layers) else layers[kept].last, _find_new_box(missing, kept)
    if not mine.parsed.blocks:
        return _find_top_spot(mine.parsed), _find_new_box(missing, 0)
    first = mine.parsed.blocks[0]
    layers = mine._layers.get(first.line_start, ())
    partner = other.blocks.get(first.id) if first.id is not None else None
    partner_layers = other._layers.get(partner.ref.line_start, ()) if partner is not None else missing  # 짝 없는 첫 블록은 종류만 견준다
    kept = _count_shared_layers(layers, partner_layers, missing)
    return _find_top_spot(mine.parsed) if kept == len(layers) else layers[kept].first - 1, _find_new_box(missing, kept)


def _find_new_box(missing: Sequence[_Layer], kept: int) -> _Layer | None:
    """빠진 블록이 든 겹 가운데 이쪽에 없는 가장 바깥 상자."""
    return next((layer for layer in missing[kept:] if layer.box is not None), None)


def _count_shared_layers(layers: Sequence[_Layer], partner_layers: Sequence[_Layer], missing: Sequence[_Layer]) -> int:
    """기준 블록의 이쪽 겹 가운데 바깥부터 몇 겹이 빠진 블록도 품는지 — other에서 기준 블록과 빠진 블록이 함께 든 겹까지,
    두 언어의 그 깊이 겹 종류가 같을 동안만(번역자가 짜임을 바꿨으면 그 겹부터 밖으로 나간다)."""
    count = 0
    for layer, partner_layer, missing_layer in zip(layers, partner_layers, missing, strict=False):
        if partner_layer is not missing_layer or layer.kind != partner_layer.kind:
            break
        count += 1
    return count


def _read_layers(parsed: ParsedDocument) -> dict[int, tuple[_Layer, ...]]:
    """토큰을 한 번 훑어 표지 블록 첫 줄마다 둘러싼 겹을 바깥부터 — 같은 겹은 같은 _Layer 하나라 is로 견준다."""
    tokens = parsed.tokens
    opened: list[int] = []  # 열려 있는 겹의 여는 토큰 자리 — 바깥부터
    parents: dict[int, int | None] = {}
    closes: dict[int, int] = {}
    chains: dict[int, tuple[int, ...]] = {}
    for index, token in enumerate(tokens):
        name = token.type.rsplit("_", 1)[0]
        if token.nesting != 0 and (name in _LAYER_TOKENS or name.startswith("container_")):
            if token.nesting == 1:
                parents[index] = opened[-1] if opened else None
                opened.append(index)
            else:
                closes[opened.pop()] = index
        elif token.type in _LEAF_TOKENS and token.map:
            chains.setdefault(token.map[0], tuple(opened))
    layers = {start: _build_layer(parsed, start, closes[start], parents[start]) for start in closes}
    return {line: tuple(layers[start] for start in chain) for line, chain in chains.items()}


def _build_layer(parsed: ParsedDocument, start: int, close: int, parent: int | None) -> _Layer:
    """끝 줄 = 다음 형제 블록(없으면 부모 끝) 앞에서 빈 줄을 뺀 줄. 상자의 여는 토큰 map은 닫는 ":::" 줄을 빼고 목록 항목 map은
    뒤의 빈 줄까지 들어 map 끝으로는 못 정한다. 다음 형제가 표지 줄을 단 표 · 울타리면 그 표지 줄부터가 형제다."""
    tokens, lines = parsed.tokens, parsed.lines
    first = tokens[start].map[0] if tokens[start].map else 0
    following = tokens[close + 1] if close + 1 < len(tokens) else None
    if following is not None and following.nesting != -1 and following.map:
        is_marked = following.type in ("table_open", "fence") and "id" in following.attrs
        bound = following.map[0] - 1 if is_marked else following.map[0]
    elif parent is not None and tokens[parent].map:
        bound = tokens[parent].map[1]
    else:
        bound = len(lines)
    last = bound - 1
    while last > first and not lines[last].strip():
        last -= 1
    return _Layer(tokens[start].type, first, last)


def _find_top_spot(parsed: ParsedDocument) -> int:
    """앞에 짝 블록이 없는 블록을 넣을 줄(이 줄 뒤에) — 이쪽 첫 블록 앞(머리 뒤), 블록이 없으면 마지막 글 줄 뒤, 글이 없으면 -1(맨 앞)."""
    if parsed.blocks:
        return _find_text_start(parsed.blocks[0]) - 1
    return next((n for n in range(len(parsed.lines) - 1, -1, -1) if parsed.lines[n].strip()), -1)


def _build_insert(parsed: ParsedDocument, after: int, text: str) -> PairInsert:
    """after 줄 뒤(_find_insert_line)에 빈 줄로 갈라 넣는다 — 앞 글과 붙으면 한 문단이 되고, 뒤 글과 붙으면 표의 행 ·
    setext 제목이 된다."""
    head = _QUOTE_HEAD_RE.match(text)
    blank = head.group() if head else ""
    if after < 0:
        return PairInsert(0, 0, text + "\n" + blank + "\n")
    lines = parsed.lines
    is_after_blank = _is_blank(lines[after], blank)
    has_text_next = after + 1 < len(lines) and not _is_blank(lines[after + 1], blank)
    lead = "\n" if is_after_blank else "\n" + blank + "\n"
    tail = "\n" + blank if has_text_next else ""
    pos = parsed.line_starts[after] + len(lines[after])
    return PairInsert(pos, after + (1 if is_after_blank else 2), lead + text + tail)


def _is_blank(line: str, blank: str) -> bool:
    """가르는 빈 줄 — 넣는 블록과 같은 인용 안의 빈 줄(">")도. 이미 있으면 빈 줄을 하나 더 넣지 않는다."""
    return line.rstrip() in ("", blank)


def _find_out_of_order(mine: PairSide, other: PairSide) -> set[str]:
    """영어 차례에 놓은 다른 언어 자리의 가장 긴 증가 부분열 밖 — 두 쪽 검사가 같은 블록을 고르게 늘 영어(PRIMARY_LANG)를 기준으로."""
    primary, secondary = (other, mine) if other.lang == PRIMARY_LANG else (mine, other)
    positions = {block_id: index for index, block_id in enumerate(secondary.blocks)}
    paired = [block_id for block_id in primary.blocks if block_id in positions]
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


def _check_pair(block: PairBlock, partner: PairBlock, mine: PairSide, other: PairSide, *, is_in_order: bool) -> list[Issue]:
    """같은 표지의 두 블록 — 종류가 다르면 제목 · 표 · 흐름도의 모양은 견주지 않는다(종류가 먼저 맞아야 한다)."""
    line, block_id = block.ref.line_start, block.ref.id
    issues: list[Issue] = []
    if block.kind != partner.kind:
        issues.append(Issue("pair_kind", "block", line, {"mine": block.kind, "other": partner.kind}, block_id))
    elif block.level is not None and partner.level is not None and block.level != partner.level:  # 번호는 견주지 않는다 — 단계와 차례에서 나온다
        issues.append(Issue("pair_heading", "block", line, {"mine": block.level, "other": partner.level}, block_id))
    elif block.table is not None and partner.table is not None:
        if block.table.size != partner.table.size:
            mine_size, other_size = _format_size(block.table, partner.table), _format_size(partner.table, block.table)
            issues.append(Issue("pair_table_size", "block", line, {"mine": mine_size, "other": other_size}, block_id))
        elif block.table.spans != partner.table.spans:
            issues.append(Issue("pair_table_merge", "block", line, block_id=block_id))
    elif block.chart is not None and partner.chart is not None:
        shape = check_flowchart_shape(mine.parsed, block.ref, block.chart, partner.chart)
        if shape is not None:
            issues.append(shape)
    # 한쪽만 번호가 있는 제목 — 그 뒤의 번호가 두 언어에서 어긋난다. 위 제목 탓에 번호가 없는 것은 그 제목에서 알린다
    if bool(block.number) != bool(partner.number) and block.ref.is_unnumbered != partner.ref.is_unnumbered:
        args = {"mine": _name_numbering(block), "other": _name_numbering(partner)}
        issues.append(Issue("pair_heading_number", "block", line, args, block_id, (build_number_edit(mine.parsed, block.ref, is_unnumbered=partner.ref.is_unnumbered),)))
    if block.icons != partner.icons:
        issues.append(Issue("pair_icons", "block", line, {"mine": _join(block.icons), "other": _join(partner.icons)}, block_id))
    missing, fix = _find_link_fix(mine, block, partner)
    if missing:
        issues.append(Issue("pair_links", "warn", line, {"links": format_link_names(missing)}, block_id, fix))
    if not is_in_order:
        issues.append(Issue("pair_order", "block", line, block_id=block_id))
    unlinked = _read_clause_numbers(mine, fix), _read_clause_numbers(other, _find_link_fix(other, partner, block)[1])
    issues.extend(_check_texts(block, partner, mine.lang, unlinked))
    return issues


def _find_link_fix(side: PairSide, block: PairBlock, partner: PairBlock) -> tuple[list[Link], tuple[TextEdit, ...]]:
    """이쪽 블록에 없는 링크와, 걸 자리를 찾은 것의 고침."""
    missing = find_missing_links(block.links, partner.links, partner.link_names)
    if not missing:
        return [], ()
    start, end = find_block_range(side.parsed, block.ref)
    return missing, build_link_fix(side.parsed.source[start:end], start, missing, side.numbers)


def _read_clause_numbers(side: PairSide, fix: Sequence[TextEdit]) -> list[float]:
    """링크가 될 자리에 글로 적힌 조항 번호의 수 — 다른 언어에서는 링크의 이름표라 세지 않는다. 여기서도 빼야 빠진 링크 하나를 다른 수(pair_numbers)로 또 알리지 않는다."""
    texts = (side.parsed.source[edit.start : edit.end] for edit in fix)
    return [number for text in texts if text in side.numbers.values() for number in extract_numbers(text)]


def _name_numbering(block: PairBlock) -> str:
    """화면이 check-value.<이름> 문구로 바꾸는 이름."""
    return "unnumbered" if block.ref.is_unnumbered else "numbered"


def _check_texts(block: PairBlock, partner: PairBlock, lang: str, unlinked: tuple[Sequence[float], Sequence[float]]) -> list[Issue]:
    """글 검사(모두 경고) — 짝인 글끼리 견주고, 걸린 것은 코드마다 이슈 하나로 모은다(줄은 걸린 첫 글). 짝이 없는 흐름도 글은 모양 검사가 이미 알린다.
    unlinked는 두 쪽에서 링크가 빠져 글로 남은 조항 번호의 수 — 어긋난 수로 치지 않는다."""
    block_id = block.ref.id
    issues: list[Issue] = []
    pairs = _pair_texts(block, partner)
    same = [ours for ours, theirs in pairs if ours.text == theirs.text]
    differing = [(ours, theirs) for ours, theirs in pairs if ours.text != theirs.text]
    numbers = _gather_gaps((ours.line, *find_unmatched_numbers(ours.numbers, theirs.numbers)) for ours, theirs in differing)
    if numbers is not None:
        line, *left = numbers
        mine_left, other_left = (_subtract(values, known) for values, known in zip(left, unlinked, strict=True))
        if mine_left or other_left:
            issues.append(Issue("pair_numbers", "warn", line, {"mine": _format_numbers(mine_left), "other": _format_numbers(other_left)}, block_id))
    # 안 맞는 수가 따로 있어도 단위를 본다 — "1일 1회 30분" ↔ "once a day for 30 hours"
    units = _gather_gaps((ours.line, *compare_unit_groups(ours.units, theirs.units)) for ours, theirs in differing if ours.numbers and theirs.numbers)
    if units is not None:
        line, mine_units, other_units = units
        issues.append(Issue("pair_units", "warn", line, {"mine": format_unit_values(mine_units), "other": format_unit_values(other_units)}, block_id))
    if _is_same_text(block, partner, pairs):
        if any(_WORD_RE.search(text.text) for text in same):
            issues.append(Issue("pair_same_text", "warn", block.ref.line_start, block_id=block_id))
    elif untranslated := [text for text in same if _should_translate(text)]:  # 흐름도의 몇 상자만 같다 — 모양 고침이 들여온 다른 언어 글도 여기서 드러난다
        names = format_flowchart_names([text.name for text in untranslated])
        issues.append(Issue("pair_flowchart_text", "warn", untranslated[0].line, {"boxes": names}, block_id))
    left = _find_left_text(pairs, lang)
    if left is not None:
        issues.append(Issue("pair_wrong_lang", "warn", left.line, block_id=block_id))
    return issues


def _pair_texts(block: PairBlock, partner: PairBlock) -> list[tuple[_Text, _Text]]:
    return [(text, partner.texts[key]) for key, text in block.texts.items() if key in partner.texts and text.is_written == partner.texts[key].is_written]


def _is_same_text(block: PairBlock, partner: PairBlock, pairs: Sequence[tuple[_Text, _Text]]) -> bool:
    """글이 통째로 같다 — 사본 그대로다(D23). 견줄 글이 없는 블록(코드)은 아니다."""
    same = sum(ours.text == theirs.text for ours, theirs in pairs)
    return same > 0 and same == len(block.texts) == len(partner.texts)


def _find_left_text(pairs: Sequence[tuple[_Text, _Text]], lang: str) -> _Text | None:
    """짝과 다르면서 그 언어로 쓰이지 않은 첫 글 — 이쪽 글만 본다(남은 글이 있는 쪽에 낸다)."""
    return next((ours for ours, theirs in pairs if ours.text != theirs.text and _is_left_untranslated(ours, lang)), None)


def _gather_gaps(gaps: Iterable[tuple[int, Sequence[Value], Sequence[Value]]]) -> tuple[int, list[Value], list[Value]] | None:
    """글마다의 (줄, 이쪽에 남은 것, 다른 언어에 남은 것)을 하나로 — 줄은 처음 어긋난 글의 것, 어긋난 글이 없으면 None."""
    found = [gap for gap in gaps if gap[1] or gap[2]]
    if not found:
        return None
    return found[0][0], [value for _, mine, _ in found for value in mine], [value for _, _, other in found for value in other]


def _subtract(values: Sequence[float], known: Sequence[float]) -> list[float]:
    """values에서 known을 하나씩 뺀 것 — 남은 것의 차례는 그대로."""
    left, kept = Counter(known), []
    for value in values:
        if left[value] > 0:
            left[value] -= 1
        else:
            kept.append(value)
    return kept


def _should_translate(text: _Text) -> bool:
    """두 언어에 똑같이 든 흐름도 글이 번역하지 않은 것인지. 화살표의 Yes · No · OK는 한국어 문서도 그대로 쓰는 답이라, 화살표는 한쪽 언어로 보아
    분명히 다른 말일 때만(영어 쪽의 "아니오")."""
    if text.is_arrow:
        return is_wrong_lang_text(text.text, "en") or is_wrong_lang_text(text.text, "ko")
    return _WORD_RE.search(text.text) is not None


def _is_left_untranslated(text: _Text, lang: str) -> bool:
    """표만 줄마다 본다 — 두 언어를 함께 적은 표(용어 | Term)가 있어서다. 흐름도는 상자가 문장이라 문단처럼 보되 상자마다 본다: 줄 규칙(영어 낱말이 하나도
    없는 줄)을 쓰면 반만 옮긴 상자("Check 온도")를 놓치고, 모아서 보면 한국어 상자들 사이의 영어 상자 하나를 놓친다."""
    if lang == "en" and text.rows:
        return has_untranslated_row(text.rows)
    return is_wrong_lang_text(text.text, lang)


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


def _read_block(ref: BlockRef, node: Node | None) -> PairBlock:
    """견줄 값을 한 번에 — 종류 · 제목 단계 · 글 · 아이콘 · 표와 흐름도의 모양."""
    if node is None:  # 나무가 표지 블록마다 노드를 두므로 오지 않는다 — 와도 짝은 짓고 견줄 글이 없을 뿐
        return PairBlock(ref, _FALLBACK_KINDS[ref.kind])
    kind = node["t"]
    if kind == "code":
        return PairBlock(ref, kind, plain=node["v"])
    if kind == "flowchart":
        return _read_flowchart(ref, node)
    has_links = next(iter_links([node]), None) is not None
    compared = rewrite_label_numbers(node, lambda *_: "") if has_links else node  # 두 언어의 이름표는 같은 곳의 번호를 따라간다 — 견줄 것은 나머지 글이다
    texts: list[str] = []
    icons: list[str] = []
    links: list[str | None] = []
    table = None
    rows: list[str] = []
    if kind == "table":
        for row in compared["rows"]:
            first = len(texts)
            for cell in row["cells"]:
                _read_inlines(cell["c"], texts, icons, links)
                texts.append(" ")
            rows.append("".join(texts[first:]))
        spans = tuple(tuple((cell["cs"], cell["rs"]) for cell in row["cells"]) for row in node["rows"])
        table = _TableShape((len(node["rows"]), len(node["aligns"]), node["header_rows"]), spans)
    else:
        _read_inlines(compared["c"], texts, icons, links)
    text = "".join(texts).strip()
    typed, text = split_typed_number(text, node["level"]) if node.get("number") else ("", text)  # 앱이 번호를 세지 않는 제목에 적은 번호는 글이다 — 두 언어가 다르면 pair_numbers가 알린다
    is_same_plain = kind != "table" and not has_links
    return PairBlock(
        ref=ref,
        kind=kind,
        level=node.get("level"),
        number=node.get("number", ""),
        typed=typed,
        texts={"": _Text(" ".join(text.split()), text, ref.line_start, tuple(rows))},
        icons=tuple(icons),
        links=tuple(links),
        link_names=tuple(_iter_link_names([cell for row in node["rows"] for cell in row["cells"]] if kind == "table" else node["c"])) if links else (),
        table=table,
        plain=" ".join(text.split()) if is_same_plain else _read_plain(node, typed),
        addressed=_read_plain(rewrite_label_numbers(node, lambda _, target: f"#{target}"), typed) if has_links else None,
        asked=_read_plain(show_numbers_only(node), typed) if has_links else None,
    )


def _iter_link_names(nodes: Sequence[Node]) -> Iterator[str]:
    """링크의 이름표를 _read_inlines가 주소를 읽는 차례로."""
    for node in nodes:
        if node.get("t") == "link":
            yield " ".join(read_visible_text({"t": "para", "c": node["c"]}).split())
        if "c" in node:
            yield from _iter_link_names(node["c"])


def _read_plain(node: Node, typed: str) -> str:
    """화면에 보이는 글 — 제목에 적어 둔 번호(typed)는 뺀다."""
    if node["t"] == "table":
        return _CELL_EDGE_RE.sub(r"\1", _SPACES_RE.sub(" ", read_visible_text(node))).strip(" ")
    texts: list[str] = []
    _read_inlines(node["c"], texts, [], [])
    text = "".join(texts).strip()
    return " ".join((split_typed_number(text, node["level"])[1] if typed else text).split())


def _read_flowchart(ref: BlockRef, node: Node) -> PairBlock:
    """흐름도의 글은 검토의 블록 글과 같은 것(list_labels — 상자 글 다음에 화살표 글)을 하나씩 — 이름이 두 언어의 짝 열쇠다."""
    chart, plain = read_pair_chart(node), read_visible_text(node)
    if chart is None:
        return PairBlock(ref, node["t"], plain=plain)
    boxes = {box.id: box for box in chart.boxes}
    texts: dict[str, _Text] = {}
    for label in list_labels(chart):
        name = f'"{shorten_label(label.text)}"' if label.is_arrow else sketch_box(boxes[label.name])
        text, line = " ".join(label.text.split()), ref.line_start + 1 + label.line
        is_written = bool(text) if label.is_arrow else bool(get_written_text(boxes[label.name]))
        texts[label.name] = _Text(text, label.text, line, name=name, is_arrow=label.is_arrow, is_written=is_written)
    return PairBlock(ref, node["t"], texts=texts, chart=chart, plain=plain)


def _read_inlines(nodes: Sequence[Node], texts: list[str], icons: list[str], links: list[str | None]) -> None:
    """인라인 글(text · code · raw의 v, soft · br은 공백)과 아이콘 키 · 링크 주소를 차례대로 — 그림 alt · 링크 주소는 글이 아니다."""
    for node in nodes:
        kind = node["t"]
        if kind in ("text", "code", "raw"):
            texts.append(node["v"])
        elif kind in ("soft", "br"):
            texts.append(" ")
        elif kind == "icon":
            icons.append(node["key"])
        elif kind == "link":
            links.append(f"#{node['ref']}" if "ref" in node else node["href"])
        if "c" in node:
            _read_inlines(node["c"], texts, icons, links)
