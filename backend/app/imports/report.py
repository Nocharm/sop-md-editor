"""들여오기 보고의 자리 — 만들 때 보고마다 그 블록의 줄과 글의 해시를 달고, 만든 뒤에는 지금 원문에서 그 블록을 다시 찾아 고쳐졌는지 · 지워졌는지 낸다(순수).

본 것인지는 서버에 두지 않는다 — 며칠에 걸쳐 대조하는 사람이 화면마다 다르게 표시하고, 서버는 원문이 그 뒤 어떻게 됐는지만 안다.
"""

import hashlib
from collections.abc import Mapping, Sequence
from typing import Any, Literal

from app.dialect import BlockRef, ParsedDocument
from app.dialect.markers import MARKER_RE
from app.dialect.tables import drop_delimiter
from app.imports.compose import ReportLine

BlockState = Literal["same", "edited", "gone"]
HASH_CHARS = 16  # 블록 글 해시의 길이(16진수) — 그 뒤 고쳐졌는지만 가르면 된다


def locate_report(report: Sequence[ReportLine], parsed: Mapping[str, ParsedDocument]) -> list[ReportLine]:
    """보고에 그 블록의 첫 줄과 글의 해시를 단다(만들 원문 기준) — 고름으로 사라진 블록의 보고는 자리 없이 남는다."""
    blocks = _index_blocks(parsed)
    located = []
    for item in report:
        found = blocks.get((item["lang"], item["block_id"]))
        line, digest = (found[1].line_start, hash_block(*found)) if found is not None else (None, None)
        located.append({**item, "lang": item["lang"] or None, "block_id": item["block_id"] if found is not None else None, "line": line, "hash": digest})
    return located


def track_report(report: Sequence[Mapping[str, Any]], parsed: Mapping[str, ParsedDocument]) -> list[dict[str, Any]]:
    """만든 뒤 — parsed(지금 저장된 원문)에서 그 블록을 다시 찾아 줄과 상태를 새로 단다. 자리가 없던 보고는 그대로 자리가 없다."""
    blocks = _index_blocks(parsed)
    tracked = []
    for item in report:
        line: int | None = None
        state: BlockState | None = None
        if item["block_id"] is not None:
            found = blocks.get((item["lang"], item["block_id"]))
            state = "gone" if found is None else "same"
            if found is not None:
                line = found[1].line_start
                if item.get("hash") not in (None, hash_block(*found)):  # 해시를 달기 전에 만든 것은 알 수 없으니 그대로로 본다
                    state = "edited"
        tracked.append({**item, "line": line, "block_state": state})
    return tracked


def hash_block(parsed: ParsedDocument, block: BlockRef) -> str:
    """블록 원문의 해시 — 표지와 표의 구분 줄(폭 · 맞춤)은 빼고, 목록 머리 · 서식은 넣는다."""
    lines = parsed.lines[block.line_start : block.line_end]
    text = MARKER_RE.sub("", "\n".join(drop_delimiter(lines) if block.kind == "table" else lines))
    return hashlib.sha256(text.encode()).hexdigest()[:HASH_CHARS]


def _index_blocks(parsed: Mapping[str, ParsedDocument]) -> dict[tuple[str, str], tuple[ParsedDocument, BlockRef]]:
    return {(lang, block.id): (document, block) for lang, document in parsed.items() for block in document.blocks if block.id}
