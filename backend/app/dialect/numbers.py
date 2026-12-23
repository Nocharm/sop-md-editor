"""번호 세기(S9 · S10) — 제목 단계와 번호 목록의 자리에서 조항 번호를 센다. 번호는 원문에 적지 않는다: 미리보기 · PDF · 검사 · 짝 보기 · 판 비교 · Word 들여오기가 모두 여기서 센 값을 쓴다.

번호가 이어지는 규칙은 이 파일 하나다. 제목은 맨 위의 것만 세고, 번호 목록은 바로 위 제목의 번호를 잇는다(5.3.1 아래 첫 단계가 5.3.1.1) — 글이나 표가 끼어도 이어 세고, 사람이 적은
목록 표시(1. · 1. · 3.)는 보지 않는다. 글머리 목록 · 인용 · 상자 안의 번호 목록은 잇지 않고 1, 2, 3이다. 번호 없음 표시(.no-number)가 달린 제목은 그 아래 제목까지 세지 않고, 앞뒤의 번호는
그 제목이 없는 듯 이어진다(WI의 "Instruction" · 부록) — 그 아래의 번호 목록은 이을 번호가 없어 1, 2, 3이다. 순수 — stdlib · app.dialect만.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from markdown_it.token import Token

from app.dialect.types import ParsedDocument

StepNumbers = Literal["clause", "plain"]  # 번호 목록이 조항 번호를 잇는지(clause) 1, 2, 3인지(plain) — 템플릿 규칙 numbering.steps
NumberKind = Literal["heading", "step"]
OTHER_LAYERS = ("bullet_list_", "blockquote_", "container_")  # 이 안의 번호 목록은 조항 번호를 잇지 않는다


@dataclass(frozen=True)
class NumberedLine:
    line: int
    label: str  # "5.3.1"
    depth: int  # 마디 수
    kind: NumberKind
    block_id: str | None  # 제목의 표지, 목록 항목은 그 안 첫 블록의 표지


def number_clauses(parsed: ParsedDocument, *, steps: StepNumbers = "clause") -> tuple[NumberedLine, ...]:
    """번호가 붙는 줄 모두 — 문서 차례."""
    return tuple(index_numbers(parsed.tokens, steps=steps).values())


def index_numbers(tokens: Sequence[Token], *, steps: StepNumbers) -> dict[int, NumberedLine]:
    """여는 토큰(heading_open · list_item_open)의 자리 → 그 번호, 문서 차례 — 나무가 토큰에서 노드를 만들 때 이것으로 찾는다(한 줄에 항목이 둘일 수 있어 줄로는 못 찾는다)."""
    found: dict[int, NumberedLine] = {}
    counters: list[int] = []
    section = 0  # 지금 든 절의 제목 단계 — 첫 제목 앞은 0
    lists = 0  # 열린 번호 목록의 겹
    others = 0  # 열린 글머리 목록 · 인용 · 상자의 겹
    muted = 0  # 지금 든 번호 없음 제목의 단계 — 같은 단계나 그 위의 제목이 나올 때까지. 0이면 번호가 있는 곳이다

    def count(index: int, depth: int, kind: NumberKind, block_id: str | None) -> None:
        del counters[depth:]
        counters.extend([1] * (depth - 1 - len(counters)))  # 건너뛴 단계는 1로 — 검사(heading_skip_level)가 알린다
        if len(counters) == depth:
            counters[-1] += 1
        else:
            counters.append(1)
        token = tokens[index]
        found[index] = NumberedLine(token.map[0] if token.map else 0, ".".join(map(str, counters)), depth, kind, block_id)

    for index, token in enumerate(tokens):
        kind = token.type
        if kind == "heading_open" and token.level == 0:
            level = int(token.tag[1:])
            if not 0 < muted < level:
                muted = level if token.meta.get("no_number") else 0
            if muted == 0:
                section = level
                count(index, level, "heading", _read_id(token))
        elif kind in ("ordered_list_open", "ordered_list_close"):
            lists += token.nesting
        elif token.nesting != 0 and kind.startswith(OTHER_LAYERS):
            others += token.nesting
        elif kind == "list_item_open" and steps == "clause" and others == 0 and muted == 0:
            count(index, section + lists, "step", _find_item_id(tokens, index))
    return found


def _read_id(token: Token) -> str | None:
    block_id = token.attrs.get("id")
    return None if block_id is None else str(block_id)


def _find_item_id(tokens: Sequence[Token], index: int) -> str | None:
    """항목 안 첫 블록의 표지. 번호 목록으로 바로 시작하는 항목("1. 1. 글")이면 그 글은 안쪽 항목의 것이라 None — 한 표지에 번호가 둘이면 링크가 어느 번호인지 모른다."""
    is_direct = True
    for at in range(index + 1, len(tokens)):
        token = tokens[at]
        if token.type == "ordered_list_open" and is_direct:
            return None
        if token.nesting != 1 or not token.type.startswith(("list_item_", "ordered_list_", *OTHER_LAYERS)):
            return _read_id(token)
        is_direct = is_direct and not token.type.startswith(OTHER_LAYERS)
    return None
