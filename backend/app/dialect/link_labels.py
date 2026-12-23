"""문서 안 링크의 이름표(S13) — [5.3.2](#b-xxxx) · [5.3.2 세척](#b-xxxx)처럼 조항 번호로 시작하는 이름표는 가리킨 곳의 번호를 따라간다.

보일 번호를 정하는 곳은 이 파일 하나다. 나무를 만들 때 이것으로 바꿔 미리보기 · PDF · 나란히 보기 · 비교가 저장하기 전에도 낡은 번호를 보이지 않고, 저장은 같은 답을 원문에 적는다
(links.py). 번호로 시작하지 않는 이름표("세척 단계")와 번호가 없는 곳을 가리킨 이름표("표 2")는 사람이 쓴 글이라 건드리지 않는다. 순수 — stdlib · app.dialect만.
"""

import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import Any, NamedTuple

from app.dialect.numbers import NumberedLine
from app.dialect.types import BLOCK_ID_PATTERN
from app.dialect.units import UNIT_RE, WEAK_UNIT_RE

Node = dict[str, Any]

_ADDRESS_RE = re.compile(r"#(" + BLOCK_ID_PATTERN + r")")
# 앱이 세는 번호의 꼴 — 마디가 0이거나 0으로 시작하지 않는다("0.5 M" · "7.0"은 값이다). 뒤에 숫자가 이어지면 더 긴 수의 앞부분이다("2026" · "10,000")
_NUMBER_RE = re.compile(r"\s*([1-9]\d{0,2}(?:\.[1-9]\d{0,2}){0,19})(?!\d|\.\d|,\d{3}(?!\d))")
_NUMBER_END_RE = re.compile(r"\s*$|\.(?:\s|$)")  # 번호뿐이거나 "5. 절차"처럼 점으로 닫은 번호
_HANGUL_RE = re.compile(r"[가-힣]")
_CLAUSE_NOUNS = "항절장조"  # 번호에 붙여 쓰는 말 — "5.3항" · "5장"


def read_link_target(address: object) -> str | None:
    """링크 주소가 문서 안의 표지(#b-xxxx)면 그 표지."""
    found = _ADDRESS_RE.fullmatch(address) if isinstance(address, str) else None
    return found.group(1) if found else None


def follow_number(label: str, number: str) -> str:
    """보일 이름표 — 맨 앞의 조항 번호만 가리킨 곳의 번호(number)로, 나머지 글은 그대로."""
    spot = find_label_number(label, number)
    return label if spot is None else label[: spot[0]] + number + label[spot[1] :]


def find_label_number(label: str, number: str | None) -> tuple[int, int] | None:
    """이름표 맨 앞의 조항 번호가 있는 자리. number는 가리킨 곳의 번호 — 가리킨 곳이 없어 모르면 None."""
    found = _NUMBER_RE.match(label)
    if found is None or not _is_clause_number(found.group(1), label[found.end() :], number):
        return None
    return found.span(1)


def _is_clause_number(typed: str, rest: str, number: str | None) -> bool:
    """이름표 앞의 수가 조항 번호인가 — "2.5 mL 주입" · "30분 세척" · "3 way valve"의 수는 값이나 글이다. 값을 번호로 바꾸면 절차가 소리 없이 달라지니 애매하면 번호로 보지 않는다."""
    if _NUMBER_END_RE.match(rest):
        return True
    is_attached = _HANGUL_RE.match(rest) is not None
    if rest[0].isalnum() and not is_attached:  # "5.3.2a" · "3D"
        return False
    depth = typed.count(".") + 1
    if depth > 2:
        return True
    text = rest.lstrip()
    if UNIT_RE.match(text) or WEAK_UNIT_RE.match(text):
        return False
    is_clear = not is_attached or rest[0] in _CLAUSE_NOUNS
    is_like_target = number is not None and number.count(".") + 1 == depth
    return is_clear or is_like_target if depth == 2 else is_clear and is_like_target


def index_labels(numbers: Iterable[NumberedLine]) -> dict[str, str]:
    """표지 → 번호. 같은 표지가 둘이면 먼저 나온 것 — 저장이 둘째를 새 표지로 바꾼다."""
    labels: dict[str, str] = {}
    for number in numbers:
        if number.block_id is not None:
            labels.setdefault(number.block_id, number.label)
    return labels


class NumberSpot(NamedTuple):
    """이름표의 조항 번호가 든 글 노드."""

    nodes: list[Node]
    at: int
    start: int  # 그 글 노드 안의 자리
    end: int
    offset: int  # 이름표에서 그 글 노드가 시작하는 자리


def find_number_spot(label: list[Node], number: str | None) -> NumberSpot | None:
    """이름표 노드들에서 조항 번호 — 글 노드 하나에 다 들어 있을 때만("**5**.3.2"처럼 서식이 가른 번호는 바꿔 쓸 자리가 없다)."""
    leaves = list(_iter_leaves(label))
    found = find_label_number("".join(text for *_, text in leaves), number)
    offset = 0
    for nodes, at, text in leaves:
        if found is not None and offset <= found[0] and found[1] <= offset + len(text):
            return NumberSpot(nodes, at, found[0] - offset, found[1] - offset, offset) if nodes[at]["t"] == "text" else None
        offset += len(text)
    return None


def _iter_leaves(nodes: list[Node]) -> Iterator[tuple[list[Node], int, str]]:
    """화면에 글로 보이는 조각마다 (든 목록, 자리, 글) — 글의 규칙은 positions.read_visible_text와 같다."""
    for at, node in enumerate(nodes):
        if node["t"] in ("text", "code"):
            yield nodes, at, node["v"]
        elif node["t"] in ("soft", "br"):
            yield nodes, at, " "
        elif "c" in node:
            yield from _iter_leaves(node["c"])


@dataclass(frozen=True)
class LinkTargets:
    """문서 안 링크가 가리킬 수 있는 것."""

    ids: AbstractSet[str]
    numbers: Mapping[str, str]  # 표지 → 번호, 번호가 없는 블록은 없다

    def settle(self, link: Node) -> None:
        """링크 노드에 가리킨 곳의 사정을 적고, 이름표의 번호를 지금 번호로 바꾼 조각(typed = 원문에 적힌 번호)으로 떼어 놓는다."""
        number = self.numbers.get(link["ref"])
        if number is not None:
            link["number"] = number
        elif link["ref"] not in self.ids:
            link["missing"] = True
        else:
            return
        spot = find_number_spot(link["c"], number)
        if spot is None:
            return
        text = spot.nodes[spot.at]["v"]
        typed = text[spot.start : spot.end]
        pieces = [{"t": "text", "v": text[: spot.start]}, {"t": "text", "v": number or typed, "typed": typed}, {"t": "text", "v": text[spot.end :]}]
        spot.nodes[spot.at : spot.at + 1] = [piece for piece in pieces if piece["v"]]


def rewrite_label_numbers(node: Node, write: Callable[[str, str], str]) -> Node:
    """링크 이름표의 번호 조각만 write(보이는 번호, 가리킨 표지)로 바꾼 사본 — 위에 조항이 늘어 번호만 밀린 것을 글이 바뀐 것으로 보지 않게 할 때."""
    return _rewrite(node, write, None)


def _rewrite(node: Node, write: Callable[[str, str], str], target: str | None) -> Node:
    target = node.get("ref", target)
    if "typed" in node and target is not None:
        return {**node, "v": write(node["v"], target)}
    changed = {name: [_rewrite(child, write, target) for child in node[name]] for name in ("c", "rows", "cells") if name in node}
    return {**node, **changed} if changed else node


def show_numbers_only(node: Node) -> Node:
    """번호가 있는 곳을 가리킨 링크의 이름표를 그 번호로만 바꾼 사본 — 두 언어가 같은 링크에 다른 이름표("5.3.2" · "세척 단계")를 달아도 같은 말로 읽히게."""
    if "ref" in node:
        return {**node, "c": [{"t": "text", "v": node["number"]}]} if "number" in node else node
    changed = {name: [show_numbers_only(child) for child in node[name]] for name in ("c", "rows", "cells") if name in node}
    return {**node, **changed} if changed else node


def iter_links(nodes: Sequence[Node]) -> Iterator[Node]:
    """블록 노드나 인라인 노드들 안의 문서 안 링크와 링크가 있는 흐름도 상자, 문서 차례 — 목록 · 인용 · 상자 안까지."""
    for node in nodes:
        if "ref" in node:
            yield node
        for name in ("c", "rows", "cells", "blocks", "items", "boxes"):
            if name in node:
                yield from iter_links(node[name])
