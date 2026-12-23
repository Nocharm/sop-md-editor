"""미리보기 HTML — 문서 나무를 이스케이프한 HTML로(블록마다 data-line · data-block-id, 클래스 접두 md-)."""

from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from html import escape
from typing import Any

from app.dialect.types import DocTree, IconView

Node = dict[str, Any]
SPAN_TAGS = {"strong": "strong", "em": "em", "strike": "s"}


def render_html(tree: DocTree, *, icons: Mapping[str, IconView], asset_ids: AbstractSet[str] | None = None) -> str:
    """asset_ids가 None이면 모든 그림이 있다고 본다. 모든 글 · 속성은 이스케이프하고 원시 HTML은 글로 보인다. 번호를 달지 않은 나무(build_doc_tree(steps=None))는 그리지 않는다."""
    if tree["steps"] is None:
        raise ValueError("a tree built without clause numbers cannot be drawn")
    out: list[str] = []
    _HtmlWriter(out, icons, asset_ids).write_blocks(tree["blocks"])
    return "".join(out)


def _escape(value: object) -> str:
    return escape(str(value), quote=True)


def _format_depth(block: Node) -> str:
    """든 절의 깊이 — 맨 위 블록에만 있고(안에 든 블록은 바깥을 따라간다) preview.css가 이것으로 들여 쓴다."""
    return f' data-depth="{_escape(block["depth"])}"' if "depth" in block else ""


def _format_block_attrs(block: Node) -> str:
    attrs = f' data-line="{_escape(block["line"])}"'
    if block.get("id"):
        attrs += f' data-block-id="{_escape(block["id"])}"'
    if block.get("draft"):
        attrs += ' data-ai-draft="true"'
    return attrs


class _HtmlWriter:
    def __init__(self, out: list[str], icons: Mapping[str, IconView], asset_ids: AbstractSet[str] | None) -> None:
        self.out = out
        self.icons = icons
        self.asset_ids = asset_ids

    def write_blocks(self, blocks: Sequence[Node]) -> None:
        for block in blocks:
            self.write_block(block)

    def write_block(self, block: Node) -> None:
        kind = block["t"]
        attrs = _format_block_attrs(block)
        out = self.out
        if kind == "heading":
            self.write_heading(block, attrs)
            return
        attrs = _format_depth(block) + attrs
        if kind == "para":
            out.append(f"<p{attrs}>")
            self.write_inlines(block["c"])
            out.append("</p>")
        elif kind == "figure":
            out.append(f'<figure class="md-figure"{attrs}>')
            self.write_image(block["asset"], _read_plain(block["c"]))
            if block["c"]:
                out.append("<figcaption>")
                self.write_inlines(block["c"])
                out.append("</figcaption>")
            out.append("</figure>")
        elif kind == "list":
            self.write_list(block, attrs)
        elif kind == "quote":
            out.append(f"<blockquote{attrs}>")
            self.write_blocks(block["blocks"])
            out.append("</blockquote>")
        elif kind == "box":
            out.append(f'<div class="md-box md-box-{_escape(block["kind"])}"{attrs}><div class="md-box-label">{_escape(block["label"])}</div>')
            self.write_blocks(block["blocks"])
            out.append("</div>")
        elif kind == "table":
            self.write_table(block, attrs)
        elif kind == "flowchart" and block["svg"] is not None:
            out.append(f'<figure class="md-flow-figure"{attrs}>{block["svg"]}</figure>')  # 서버가 그린 SVG 그대로 — 글은 svg.py가 이스케이프한다
        elif kind in ("flowchart", "code"):
            out.append(f'<pre class="md-{kind}"{attrs}>{_escape(block["v"])}</pre>')
        elif kind == "hr":
            out.append(f"<hr{attrs}>")
        elif kind == "raw":
            out.append(f'<div class="md-raw"{attrs}>{_escape(block["v"])}</div>')

    def write_heading(self, block: Node, attrs: str) -> None:
        """번호는 표지(data-block-id)가 달린 요소 밖에 둔다 — 의견의 닻이 그 요소 안의 글자를 센다. 번호가 없으면 감쌀 것도 없어 깊이는 제목 요소에."""
        attrs += ' class="md-sentence"' if block.get("sentence") else ""  # 문장 조항은 보통 굵기(D54)
        number = block.get("number")
        if number is not None:
            self.out.append(f'<div class="md-clause"{_format_depth(block)}><span class="md-number">{_escape(number)}</span>')
        else:
            attrs = _format_depth(block) + attrs
        self.out.append(f"<h{block['level']}{attrs}>")
        self.write_inlines(block["c"])
        self.out.append(f"</h{block['level']}>")
        if number is not None:
            self.out.append("</div>")

    def write_list(self, block: Node, attrs: str) -> None:
        if block.get("steps"):
            self.write_steps(block, attrs)
            return
        tag = "ol" if block["ordered"] else "ul"
        start = f' start="{_escape(block["start"])}"' if block["ordered"] and block["start"] != 1 else ""
        self.out.append(f"<{tag}{attrs}{start}>")
        for item in block["items"]:
            continued = ' class="md-continued"' if item.get("continued") else ""  # 항목의 첫 블록이 아닌 것만 떼어 그린다 — 번호 · 점을 되풀이하지 않게(documents/compare.py)
            self.out.append(f'<li{continued} data-line="{_escape(item["line"])}">')
            self.write_blocks(item["blocks"])
            self.out.append("</li>")
        self.out.append(f"</{tag}>")

    def write_steps(self, block: Node, attrs: str) -> None:
        """조항 번호를 잇는 목록 — 번호는 브라우저가 세지 않고 나무의 것을 그린다."""
        self.out.append(f'<ol class="md-steps"{attrs}>')
        for item in block["items"]:
            number = "" if item.get("continued") else _escape(item["number"])  # 빈 번호도 자리는 지킨다 — 글이 같은 세로줄에 선다
            self.out.append(f'<li data-line="{_escape(item["line"])}"><span class="md-number">{number}</span><div class="md-step">')
            self.write_blocks(item["blocks"])
            self.out.append("</div></li>")
        self.out.append("</ol>")

    def write_table(self, block: Node, attrs: str) -> None:
        """덮인 칸이 빠진 줄에서 칸마다 열을 다시 센다(위 줄 rowspan이 차지한 자리를 건너뛴다) — 열 맞춤을 붙이려고."""
        aligns = block["aligns"]
        header_rows = block["header_rows"]
        rows = block["rows"]
        out = self.out
        out.append(f'<table class="md-table"{attrs}>')
        if sum(block["shares"]) == 100:  # 열이 너무 많아 %로 나눌 수 없는 표는 적지 않는다 — 폭이 없으면 브라우저가 고르게 나눈다(preview.css의 fixed)
            out.append("<colgroup>" + "".join(f'<col style="width:{share}%">' for share in block["shares"]) + "</colgroup>")
        occupied: set[tuple[int, int]] = set()
        for r, row in enumerate(rows):
            if r == 0 and header_rows:  # 머리 없는 표(D57)는 <thead> 없이 바로 몸
                out.append("<thead>")
            if r == header_rows:
                out.append("<tbody>")
            tag = "th" if r < header_rows else "td"
            out.append(f'<tr data-line="{_escape(row["line"])}">')
            c = 0
            for cell in row["cells"]:
                while (r, c) in occupied:
                    c += 1
                occupied.update((r + dr, c + dc) for dr in range(cell["rs"]) for dc in range(cell["cs"]))
                cell_attrs = f' colspan="{cell["cs"]}"' if cell["cs"] > 1 else ""
                cell_attrs += f' rowspan="{cell["rs"]}"' if cell["rs"] > 1 else ""
                align = aligns[c] if c < len(aligns) else ""
                cell_attrs += f' style="text-align:{_escape(align)}"' if align else ""
                out.append(f"<{tag}{cell_attrs}>")
                self.write_inlines(cell["c"])
                out.append(f"</{tag}>")
                c += cell["cs"]
            out.append("</tr>")
            if r == header_rows - 1:
                out.append("</thead>")
        if len(rows) > header_rows:
            out.append("</tbody>")
        out.append("</table>")

    def write_inlines(self, nodes: Sequence[Node]) -> None:
        out = self.out
        for node in nodes:
            kind = node["t"]
            if kind == "text":
                out.append(_escape(node["v"]))
            elif kind in SPAN_TAGS:
                out.append(f"<{SPAN_TAGS[kind]}>")
                self.write_inlines(node["c"])
                out.append(f"</{SPAN_TAGS[kind]}>")
            elif kind == "code":
                out.append(f"<code>{_escape(node['v'])}</code>")
            elif kind == "link":
                opening = _open_link(node)
                out.append(opening)
                self.write_inlines(node["c"])
                out.append("</a>" if opening else "")
            elif kind == "icon":
                self.write_icon(node["key"])
            elif kind == "img":
                self.write_image(node["asset"], node["alt"])
            elif kind == "br":
                out.append("<br>")
            elif kind == "soft":
                out.append("\n")
            elif kind == "raw":
                out.append(f'<span class="md-raw">{_escape(node["v"])}</span>')

    def write_icon(self, key: str) -> None:
        view = self.icons.get(key)
        if view is None:
            self.out.append(f'<span class="md-icon-missing" data-icon-key="{_escape(key)}">:icon[{_escape(key)}]</span>')
            return
        picture = f' data-asset-id="{_escape(view.asset_id)}"' if view.asset_id is not None else ""
        self.out.append(
            f'<img class="md-icon" data-icon-key="{_escape(view.resolved_key)}"{picture} data-icon-status="{_escape(view.status)}" alt="{_escape(view.name)}">'
        )

    def write_image(self, asset: str | None, alt: str) -> None:
        if asset is None:
            self.out.append(f'<span class="md-missing">{_escape(alt)}</span>')
        elif self.asset_ids is not None and asset not in self.asset_ids:
            self.out.append(f'<span class="md-missing" data-asset-id="{_escape(asset)}">{_escape(alt)}</span>')
        else:
            self.out.append(f'<img class="md-img" data-asset-id="{_escape(asset)}" alt="{_escape(alt)}">')


def _open_link(link: Node) -> str:
    """바깥 링크는 새 창으로, 문서 안 링크는 그 표지의 블록으로(화면이 data-ref를 보고 옮긴다). 열 수 없는 주소와 사라진 곳은 글만 — 빈 글."""
    if "ref" in link and not link.get("missing"):
        target = _escape(link["ref"])
        return f'<a class="md-ref" href="#{target}" data-ref="{target}">'
    return "" if link["href"] is None else f'<a href="{_escape(link["href"])}" rel="noopener noreferrer" target="_blank">'


def _read_plain(nodes: Sequence[Node]) -> str:
    return "".join(node.get("v", "") + _read_plain(node.get("c", ())) for node in nodes)
