"""문서 안 링크가 가리킬 수 있는 곳 — 번호가 붙은 제목 · 단계와 표 · 그림 · 흐름도를 문서 차례로(미리보기 답의 targets). 순수 — 나무와 센 번호만 읽는다."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any

from app.dialect import DocTree
from app.dialect.numbers import NumberedLine
from app.dialect.positions import read_visible_text

MAX_TARGET_CHARS = 80  # 고르는 목록의 한 줄 — 어느 것인지 알아볼 만큼만
TARGET_KINDS = frozenset({"heading", "table", "figure", "flowchart"})  # 번호가 없어도 가리킬 수 있는 블록 — 문단은 단계의 첫 글일 때만

Node = dict[str, Any]


@dataclass(frozen=True)
class LinkTarget:
    id: str  # 블록 표지
    kind: str  # heading | step | table | figure | flowchart
    label: str  # 조항 번호("5.3.1"), 없으면 ""
    text: str
    line: int


def list_targets(tree: DocTree, numbers: Sequence[NumberedLine]) -> list[LinkTarget]:
    """표지가 있는 것만(저장 전의 새 블록은 아직 가리킬 수 없다). 표나 그림으로 시작하는 단계는 번호가 있는 단계로 한 번만 낸다."""
    numbered = {number.block_id: number for number in numbers if number.block_id is not None}
    targets: dict[str, LinkTarget] = {}
    for node, before in _iter_leaves(tree["blocks"]):
        block_id, number = node["id"], numbered.get(node["id"])
        if block_id is None or block_id in targets or (number is None and node["t"] not in TARGET_KINDS):
            continue
        kind, label, line = (number.kind, number.label, number.line) if number is not None else (node["t"], "", node["line"])
        targets[block_id] = LinkTarget(block_id, kind, label, _shorten(_read_text(node, before)), line)
    return list(targets.values())


def _iter_leaves(blocks: Sequence[Node]) -> Iterator[tuple[Node, Node | None]]:
    """(표지를 갖는 블록, 바로 앞 형제) — 목록 · 인용 · 상자 안까지 문서 차례."""
    before: Node | None = None
    for block in blocks:
        if "id" in block:
            yield block, before
        for inner in (block.get("blocks", ()), *(item["blocks"] for item in block.get("items", ()))):
            yield from _iter_leaves(inner)
        before = block


def _read_text(node: Node, before: Node | None) -> str:
    """제목 · 단계의 글, 그림의 캡션. 표는 바로 위의 제목 문단이고 없으면 첫 줄의 칸들, 흐름도는 상자의 글들 — 이름이 없어도 어느 것인지 보이게."""
    kind = node["t"]
    if kind == "table":
        if before is not None and before.get("table_title"):
            return read_visible_text(before)
        return " · ".join(filter(None, read_visible_text(node).partition("\n")[0].split("\t")))
    if kind == "flowchart":
        return " · ".join(box["text"] for box in node["boxes"])
    return read_visible_text(node)


def _shorten(text: str) -> str:
    line = " ".join(text.split())
    return line if len(line) <= MAX_TARGET_CHARS else line[: MAX_TARGET_CHARS - 1].rstrip() + "…"
