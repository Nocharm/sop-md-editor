"""아이콘 :icon[<키>] — 인라인 text 토큰을 icon 토큰으로 가른다."""

import re

from markdown_it.rules_core import StateCore
from markdown_it.token import Token

ICON_KEY_PATTERN = r"[a-z0-9][a-z0-9-]{0,39}"  # D19 — 아이콘 키 정규식은 이것 하나(아이콘 사전도 쓴다)
ICON_RE = re.compile(r":icon\[(" + ICON_KEY_PATTERN + r")\]")


def split_icon_tokens(state: StateCore) -> None:
    """core 규칙(text_join 뒤) — markdown-it의 text 규칙은 ":"에서 멈추지 않아 인라인 규칙으로는 ":icon["을 못 본다."""
    for token in state.tokens:
        if token.type == "inline" and token.children:
            token.children = _split_children(token.children)


def _split_children(children: list[Token]) -> list[Token]:
    out: list[Token] = []
    for child in children:
        if child.children:  # 그림 alt는 따로 나무를 갖는다
            child.children = _split_children(child.children)
        if child.type != "text" or ":icon[" not in child.content:
            out.append(child)
            continue
        text = child.content
        pos = 0
        for found in ICON_RE.finditer(text):
            if found.start() > pos:
                out.append(child.copy(content=text[pos : found.start()]))
            out.append(Token("icon", "", 0, content=found.group(0), meta={"key": found.group(1)}, level=child.level))
            pos = found.end()
        if pos < len(text):
            out.append(child.copy(content=text[pos:]))
    return out
