"""문서 나무(D6) — 토큰을 JSON 나무로. 미리보기 HTML(Python)과 PDF(Typst)가 같은 나무를 그린다."""

import re
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from markdown_it.token import Token

from app.dialect.flowchart.fence import FenceLines
from app.dialect.flowchart.view import read_flowchart_block
from app.dialect.labels import get_container_label
from app.dialect.link_labels import LinkTargets, index_labels, read_link_target
from app.dialect.numbers import NumberedLine, StepNumbers, index_numbers
from app.dialect.tables import BR_RE, CellText, calc_shares, is_headless
from app.dialect.types import DocTree, ParsedDocument, TableGrid

ASSET_REF_RE = re.compile(r"asset:(a-[a-z0-9]{8})")  # D19 — 그림 주소는 앱 자산 id("a-" + 8자)만
SAFE_HREF_RE = re.compile(r"(?:https?|mailto):", re.IGNORECASE)  # 그 밖의 링크 주소는 null — 글만 그린다
SPANS = {"strong_open": "strong", "em_open": "em", "s_open": "strike", "link_open": "link"}
FLOWCHART_LANG = "mermaid"
ICON_STAND_IN = "가"  # 표의 폭을 잴 때 아이콘 하나 — 글자 높이의 네모라 한글 한 글자쯤이다
IMAGE_STAND_IN = "x" * 12  # 칸 안의 그림 — 폭은 자산만 알아 A4에서 3 cm쯤으로 본다. 세지 않으면 그림뿐인 열이 가장 좁은 폭이 되어 그림이 점처럼 찍힌다

Node = dict[str, Any]


def build_doc_tree(parsed: ParsedDocument, *, steps: StepNumbers | None, follows_links: bool = True) -> DocTree:
    """steps는 그 판의 규칙(RuleSet.numbering_steps) — 기본값이 없어 부르는 곳마다 정한다. None이면 번호를 달지 않는다: 글과 모양만 읽는 곳이 쓰고, 그런 나무는 그리지 못한다.
    follows_links가 아니면 문서 안 링크의 이름표를 원문에 적힌 글 그대로 읽는다 — Word의 글과 견줄 때만 쓴다."""
    meta = dict(parsed.front_matter)
    lang = meta.get("lang", "")
    numbers = index_numbers(parsed.tokens, steps=steps) if steps is not None else {}
    links = LinkTargets({block.id for block in parsed.blocks if block.id is not None}, index_labels(numbers.values()))
    blocks = _TreeReader(parsed.tokens, lang, numbers, links if follows_links else None).read_blocks(None)
    section = 0
    for block in blocks:  # 맨 위 블록마다 든 절의 깊이 — 화면과 PDF의 들여쓰기가 이것 하나를 쓴다(S12)
        section = block["level"] if block["t"] == "heading" else section
        block["depth"] = section
    return {"meta": meta, "lang": lang, "steps": steps, "blocks": blocks}


def read_fence_lang(token: Token) -> str:
    info = token.info.strip()
    return info.split(maxsplit=1)[0] if info else ""


def is_flowchart_fence(token: Token) -> bool:
    return token.type == "fence" and read_fence_lang(token) == FLOWCHART_LANG


def read_fence_text(token: Token) -> str:
    """울타리 안 글 — 끝 줄바꿈 하나만 뗀다(목록 · 인용 안이면 markdown-it이 이미 머리를 뗀 글)."""
    return _drop_final_newline(token.content)


def read_fence_lines(token: Token) -> FenceLines:
    """파서가 본 울타리의 줄 — 안쪽 줄만 바꿔 쓸 때 어디까지가 안쪽인지."""
    start, end = token.map or (0, 0)  # 울타리 토큰은 늘 줄을 갖는다
    has_open_end = bool(token.content) and not token.content.endswith("\n")  # 글 끝에서 닫지 않고 끝난 마지막 줄
    return FenceLines(start, token.content.count("\n") + has_open_end, end)


def read_block_node(parsed: ParsedDocument, index: int) -> Node | None:
    """parsed.tokens[index]에서 시작하는 블록 하나의 노드 — 번호 · 깊이와 문서 안 링크의 번호만 빼고 build_doc_tree의 그 노드와 같다(검토 의견은 긴 문서에서 몇 블록만 본다)."""
    reader = _TreeReader(parsed.tokens, parsed.front_matter.get("lang", ""), {}, None)
    reader.pos = index
    return reader.read_block(parsed.tokens[index])


def read_asset_id(src: object) -> str | None:
    found = ASSET_REF_RE.fullmatch(src) if isinstance(src, str) else None
    return found.group(1) if found else None


def is_figure(children: Sequence[Token]) -> bool:
    """그림 하나뿐인 문단 — 캡션 있는 그림이 된다."""
    return len(children) == 1 and children[0].type == "image"


class _TreeReader:
    def __init__(self, tokens: Sequence[Token], lang: str, numbers: Mapping[int, NumberedLine], links: LinkTargets | None) -> None:
        self.tokens = tokens
        self.pos = 0
        self.lang = lang
        self.numbers = numbers  # 여는 토큰의 자리 → 번호
        self.links = links  # None이면 이름표를 원문에 적힌 그대로 둔다

    def read_blocks(self, close: str | None) -> list[Node]:
        blocks: list[Node] = []
        while self.pos < len(self.tokens):
            token = self.tokens[self.pos]
            if token.type == close:
                self.pos += 1
                break
            block = self.read_block(token)
            if block is None:
                continue
            if block["t"] == "table" and blocks and _is_table_title(blocks[-1]):
                blocks[-1]["table_title"] = True
            blocks.append(block)
        return blocks

    def read_block(self, token: Token) -> Node | None:
        kind = token.type
        line = token.map[0] if token.map else 0
        block_id = token.attrs.get("id")
        if kind in ("heading_open", "paragraph_open"):
            inline = self.tokens[self.pos + 1]
            number = self.numbers.get(self.pos)
            self.pos += 3
            if kind == "heading_open":
                nodes = read_inlines(inline.children, self.links)
                heading: Node = {"t": "heading", "level": int(token.tag[1:]), "line": line, "id": block_id, "c": nodes}
                if number is not None:  # 목록 · 인용 · 상자 안의 제목과 번호 없음 제목에는 없다
                    heading["number"] = number.label
                if _is_sentence_title(_read_plain_text(nodes)):
                    heading["sentence"] = True  # 있을 때만 — 그리개가 보통 굵기로 그린다(D54). 목차 · 번호 · 짝 검사는 지금처럼 제목으로 본다
                return _mark_draft(heading, token)
            return _mark_draft(_read_paragraph(inline.children or [], line, block_id, self.links), token)
        if kind in ("bullet_list_open", "ordered_list_open"):
            return self.read_list(token, line)
        if kind == "blockquote_open":
            self.pos += 1
            return {"t": "quote", "line": line, "blocks": self.read_blocks("blockquote_close")}
        if kind.startswith("container_") and kind.endswith("_open"):
            box = kind[len("container_") : -len("_open")]
            self.pos += 1
            label = get_container_label(box, self.lang)
            return {"t": "box", "line": line, "kind": box, "label": label, "blocks": self.read_blocks(f"container_{box}_close")}
        if kind == "table_open":
            return _mark_draft(self.read_table(token, line, block_id), token)
        self.pos += 1
        if kind == "fence":
            if is_flowchart_fence(token):
                return _mark_draft(_read_flowchart(token, line, block_id), token)
            return _mark_draft({"t": "code", "line": line, "id": block_id, "lang": read_fence_lang(token), "v": read_fence_text(token)}, token)
        if kind == "code_block":
            return {"t": "code", "line": line, "id": None, "lang": "", "v": _drop_final_newline(token.content)}
        if kind == "hr":
            return {"t": "hr", "line": line}
        if kind == "html_block":
            return {"t": "raw", "line": line, "v": _drop_final_newline(token.content)}
        return None  # front_matter — 뿌리의 meta로 간다

    def read_list(self, token: Token, line: int) -> Node:
        ordered = token.type == "ordered_list_open"
        self.pos += 1
        items: list[Node] = []
        continues = False
        while self.tokens[self.pos].type == "list_item_open":
            item = self.tokens[self.pos]
            number = self.numbers.get(self.pos)
            self.pos += 1
            node: Node = {"line": item.map[0] if item.map else line, "blocks": self.read_blocks("list_item_close")}
            if number is not None:
                node["number"], continues = number.label, True
            items.append(node)
        self.pos += 1
        start = int(token.attrs.get("start", 1)) if ordered else None
        block: Node = {"t": "list", "line": line, "ordered": ordered, "start": start, "items": items}
        if continues:  # 조항 번호를 잇는 목록 — 항목마다 number가 있고, 사람이 적은 표시(start)는 쓰이지 않는다
            block["steps"] = True
        return block

    def read_table(self, token: Token, line: int, block_id: object) -> Node:
        """칸 인라인은 markdown-it 칸 토큰에서, 병합은 격자에서 — 덮인 칸은 버린다."""
        grid: TableGrid = token.meta["grid"]
        headless = is_headless(grid)  # 빈 머리 줄은 나무에 싣지 않는다 — 열 번호는 격자 기준이라 줄 번호만 센다
        rows: list[Node] = []
        cells: list[Node] = []
        texts: list[CellText] = []
        r = c = -1
        self.pos += 1
        while self.tokens[self.pos].type != "table_close":
            part = self.tokens[self.pos]
            if part.type == "tr_open":
                r, c, cells = r + 1, 0, []
                if not (headless and r == 0):
                    rows.append({"line": part.map[0] if part.map else line, "cells": cells})
            elif part.type in ("th_open", "td_open"):
                cell = grid.rows[r][c]
                if not cell.covered:
                    inlines = read_inlines(self.tokens[self.pos + 1].children, self.links, in_cell=True)
                    cells.append({"c": inlines, "cs": cell.colspan, "rs": cell.rowspan})
                    texts.append((c, cell.colspan, _read_measured_text(inlines)))
                c += 1
            self.pos += 1
        self.pos += 1
        shares = calc_shares(grid.weights, len(grid.aligns), texts)
        return {
            "t": "table", "line": line, "id": block_id, "aligns": list(grid.aligns), "shares": list(shares), "is_auto": grid.weights is None,
            "header_rows": 0 if headless else grid.header_rows, "rows": rows,
        }  # fmt: skip


SENTENCE_ENDS = (".", "。", "?", "？")
TABLE_TITLE_RE = re.compile(r"\s*(?:표|[Tt]able|TABLE)\s*\d")


# 줄임말의 마침표는 문장 끝이 아니다 — "4.2 Weighing, sieving, etc." · "3.1 Form No."
ABBREVIATION_END_RE = re.compile(r"(?<![A-Za-z])(?:etc|rev|ltd|inc|co|corp|nos?|vs|approx|max|min|vol|fig|e\.g|i\.e)\.$", re.IGNORECASE)


def _is_sentence_title(text: str) -> bool:
    """마침표 · 물음표로 끝나는 제목 — "Weigh the sample." 같은 문장 조항(D54). 글자 없이 부호 · 숫자뿐이거나 줄임말로 끝나는 제목은 아니다."""
    title = text.strip()
    return title.endswith(SENTENCE_ENDS) and any(map(str.isalpha, title)) and ABBREVIATION_END_RE.search(title) is None


def _is_table_title(block: Node) -> bool:
    """표 바로 위의 제목 문단("표 2. …" · "Table 2. …") — PDF가 표와 붙여 두고, 문서 안 링크가 그 표의 이름으로 쓴다."""
    return block["t"] == "para" and TABLE_TITLE_RE.match(_read_plain_text(block["c"])) is not None


def _read_plain_text(nodes: Sequence[Node]) -> str:
    return "".join(node.get("v", "") + _read_plain_text(node.get("c", ())) for node in nodes)


def _read_measured_text(nodes: Sequence[Node]) -> str:
    """표의 폭을 재는 칸 글 — 보이는 글 그대로(링크는 이름표만, 칸 안 줄바꿈은 줄바꿈)이고 아이콘 · 그림은 그만한 글자로."""
    stand_ins = {"icon": ICON_STAND_IN, "img": IMAGE_STAND_IN, "br": "\n", "soft": " "}
    return "".join(stand_ins.get(node["t"]) or node.get("v", "") + _read_measured_text(node.get("c", ())) for node in nodes)


def _mark_draft(node: Node, token: Token) -> Node:
    """AI 초안 표시(D73) — 미리보기만 쓴다(인쇄 꼴은 이 칸을 읽지 않는다). 표시가 없으면 칸도 없다."""
    if token.meta.get("ai_draft"):
        node["draft"] = True
    return node


def _read_flowchart(token: Token, line: int, block_id: object) -> Node:
    """흐름도 노드 — v는 원문 그대로(그릴 수 없을 때 보이는 글), svg · w · h는 그린 것(못 그리면 null), boxes · arrows는 글과 원문 줄(검토 · 글꼴 검사가 쓴다)."""
    view = read_flowchart_block(read_fence_text(token))  # 여기서 그린다 — 파서는 읽기만 하고, 그림은 같은 글이면 캐시
    chart, drawing = view.chart, view.drawing
    first = line + 1  # 안쪽 첫 줄의 원문 줄
    node: Node = {"t": "flowchart", "line": line, "id": block_id, "v": read_fence_text(token), "svg": view.svg, "w": None, "h": None, "over_budget": view.is_over_budget, "boxes": [], "arrows": []}
    if drawing is not None:
        node["w"], node["h"] = drawing.w, drawing.h
    if chart is not None:
        node["boxes"] = [{"id": box.id, "kind": box.kind, "text": box.text, "line": first + box.line} for box in chart.boxes]
        for at, box in enumerate(chart.boxes):
            if box.link is not None and drawing is not None:  # 그림은 통째로 한 장이라, PDF는 이 자리에 눌리는 칸을 얹는다
                drawn = drawing.boxes[at]
                node["boxes"][at] |= {"ref": box.link, "x": drawn.x, "y": drawn.y, "w": drawn.w, "h": drawn.h}
        node["arrows"] = [{"source": arrow.source, "target": arrow.target, "text": arrow.text, "line": first + arrow.line} for arrow in chart.arrows]
    return node


def _read_paragraph(children: list[Token], line: int, block_id: object, links: LinkTargets | None) -> Node:
    if is_figure(children):
        image = children[0]
        asset = read_asset_id(image.attrs.get("src"))
        return {"t": "figure", "line": line, "id": block_id, "asset": asset, "c": read_inlines(image.children, links)}
    return {"t": "para", "line": line, "id": block_id, "c": read_inlines(children, links)}


def read_inlines(children: Sequence[Token] | None, links: LinkTargets | None, *, in_cell: bool = False) -> list[Node]:
    """인라인 토큰 → 노드. 문서 안 링크(ref)의 이름표는 links가 있으면 가리킨 곳의 지금 번호로 읽는다."""
    root: list[Node] = []
    stack = [root]
    for token in children or []:
        out = stack[-1]
        kind = token.type
        if kind in ("text", "text_special"):
            if token.content:
                out.append({"t": "text", "v": token.content})
        elif kind == "code_inline":
            out.append({"t": "code", "v": token.content})
        elif kind == "softbreak":
            out.append({"t": "soft"})
        elif kind == "hardbreak":
            out.append({"t": "br"})
        elif kind == "html_inline":
            is_cell_break = in_cell and BR_RE.fullmatch(token.content) is not None
            out.append({"t": "br"} if is_cell_break else {"t": "raw", "v": token.content})
        elif kind == "icon":
            out.append({"t": "icon", "key": token.meta["key"]})
        elif kind == "image":
            out.append({"t": "img", "asset": read_asset_id(token.attrs.get("src")), "alt": _read_plain(token.children)})
        elif kind in SPANS:
            node: Node = {"t": SPANS[kind], "c": []}
            if kind == "link_open":
                href = token.attrs.get("href")
                node["href"] = href if isinstance(href, str) and SAFE_HREF_RE.match(href) else None
                if (target := read_link_target(href)) is not None:
                    node["ref"] = target
            out.append(node)
            stack.append(node["c"])
        elif kind.endswith("_close") and len(stack) > 1:
            stack.pop()
            if links is not None and "ref" in stack[-1][-1]:  # 방금 닫은 것 — 이름표를 다 읽은 뒤라야 번호를 안다
                links.settle(stack[-1][-1])
    return root


def _read_plain(children: Sequence[Token] | None) -> str:
    return "".join(
        token.content if token.type in ("text", "text_special", "code_inline") else _read_plain(token.children)
        for token in children or []
    )


def _drop_final_newline(text: str) -> str:
    return text[:-1] if text.endswith("\n") else text


def iter_text_nodes(tree: DocTree) -> Iterator[tuple[str, int]]:
    """찍히는 글마다 (글, 블록 줄) — 글꼴 검사가 쓴다. 문서 머리 값은 줄 0."""
    for value in tree["meta"].values():
        yield value, 0
    yield from _iter_blocks(tree["blocks"])


def iter_flowchart_nodes(tree: DocTree) -> Iterator[Node]:
    return iter_nodes(tree, "flowchart")


def iter_nodes(tree: DocTree, kind: str) -> Iterator[Node]:
    """그 종류의 블록 노드 모두 — 목록 · 인용 · 상자 안까지. 문서 순서가 아니다: 같은 겹을 먼저 보고 안쪽 겹은 스택에서 나오는 차례(뒤에 쌓은 것부터)로 보므로, 차례가 필요하면 줄(line)로 정렬한다."""
    stack: list[Sequence[Node]] = [tree["blocks"]]
    while stack:
        for block in stack.pop():
            if block["t"] == kind:
                yield block
            if "blocks" in block:
                stack.append(block["blocks"])
            stack.extend(item["blocks"] for item in block.get("items", ()))


def _iter_blocks(blocks: Sequence[Node]) -> Iterator[tuple[str, int]]:
    for block in blocks:
        line = block["line"]
        kind = block["t"]
        if kind == "box":
            yield block["label"], line
        if kind == "flowchart" and block["svg"] is not None:
            for text in _iter_flowchart_texts(block):  # 그려지는 글만 — 읽지 못한 줄 · 자리 줄은 그림에 없다
                yield text, line
        elif kind in ("code", "flowchart", "raw"):
            yield block["v"], line
        if "c" in block:
            yield from _iter_inlines(block["c"], line)
        if "blocks" in block:
            yield from _iter_blocks(block["blocks"])
        for item in block.get("items", ()):
            yield from _iter_blocks(item["blocks"])
        for row in block.get("rows", ()):
            for cell in row["cells"]:
                yield from _iter_inlines(cell["c"], row["line"])


def _iter_flowchart_texts(block: Node) -> Iterator[str]:
    for box in block["boxes"]:
        yield box["text"]
    for arrow in block["arrows"]:
        if arrow["text"]:
            yield arrow["text"]


def _iter_inlines(nodes: Sequence[Node], line: int) -> Iterator[tuple[str, int]]:
    for node in nodes:
        if "v" in node:
            yield node["v"], line
        if "c" in node:
            yield from _iter_inlines(node["c"], line)
