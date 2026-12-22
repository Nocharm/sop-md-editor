"""mermaid 울타리 가르기 — 목록 · 인용 · 상자 안 울타리의 머리를 떼고 읽고, 쓸 때 안쪽 줄에 같은 머리를 다시 붙인다(순수).

울타리 앞의 줄(블록 표지 {#b-…} · 목록 도입 줄)과 뒤의 줄(상자 닫는 줄)은 그대로 두고 안쪽 줄만 바꾼다.
"""

import re
from dataclasses import dataclass

from app.dialect.flowchart.mermaid import format_flowchart
from app.dialect.flowchart.types import Flowchart

_LIST_MARKER_RE = re.compile(r"[-+*]|\d{1,9}[.)]")
# 여는 줄의 머리 — 인용 ">" · 빈칸 · 목록 표시("-" "1.") 뒤에 울타리 글자(``` 이상 또는 ~~~ 이상)
_OPENING_RE = re.compile(r"(?P<head>(?:[ \t>]|(?:[-+*]|\d{1,9}[.)])(?=[ \t]))*)(?P<fence>`{3,}|~{3,})(?P<info>.*)")
_CLOSING_RE = re.compile(r"(?: {0,3}|[ \t]*>[ \t>]*)(?P<fence>`{3,}|~{3,})[ \t]*")  # 머리를 뗀 뒤 남은 들여쓰기 0~3칸(인용 머리가 덜 떨어진 줄은 `>`까지 허용)
DEFAULT_INFO = "mermaid"


@dataclass(frozen=True)
class FenceBlock:
    """울타리 하나를 둘러싼 줄들. 이어 붙이면(join_fence_block) 처음 글이다."""

    before: tuple[str, ...]  # 여는 줄 앞 — 표지 줄 · 목록 도입 줄 등, 건드리지 않는다
    opening: str  # 여는 줄 전체(목록 표시 · 인용 머리 · 정보 글 포함)
    prefix: str  # 안쪽 줄의 머리 — 목록 표시는 같은 폭의 빈칸, 인용 ">"은 그대로
    info: str  # 여는 울타리 뒤의 정보 글(mermaid 여부는 부르는 쪽이 본다)
    body: str  # 머리를 뗀 안쪽 글 — 줄바꿈 \n, 끝 줄바꿈 없음
    closing: str | None  # 닫는 줄 — 닫지 않은 울타리는 None(쓸 때도 닫지 않는다)
    after: tuple[str, ...]  # 닫는 줄 뒤


def read_fence_prefix(opening: str) -> str:
    """여는 울타리 줄의 앞 — 인용 ">"는 그대로, 목록 표시는 같은 폭의 빈칸(다음 줄부터 쓸 머리)."""
    found = _OPENING_RE.fullmatch(opening)
    head = found.group("head") if found else ""
    return _LIST_MARKER_RE.sub(lambda marker: " " * len(marker.group()), head)


def split_fence_block(markdown: str) -> FenceBlock | None:
    """블록 글(줄 그대로) → 울타리 가르기. 울타리가 없으면 None. 첫 울타리만 본다."""
    lines = markdown.split("\n")
    for number, line in enumerate(lines):
        opened = _OPENING_RE.fullmatch(line)
        if opened is None:
            continue
        fence, info = opened.group("fence"), opened.group("info")
        if fence[0] == "`" and "`" in info:  # 백틱 울타리의 정보 글에 백틱이 있으면 울타리가 아니라 글 속 코드
            continue
        prefix = read_fence_prefix(line)
        end = next((i for i in range(number + 1, len(lines)) if _is_closing(_strip_prefix(lines[i], prefix), fence)), None)
        if end is None:  # 닫지 않은 울타리는 그것을 품은 목록 항목 · 인용이 끝나는 줄에서 끝난다(파서와 같게) — 그 뒤 글은 울타리 밖이라 건드리지 않는다
            stop = next((i for i in range(number + 1, len(lines)) if not _is_inside(lines[i], prefix)), len(lines))
            while stop > number + 1 and not lines[stop - 1].strip():  # 뒤쪽 빈 줄도 밖으로
                stop -= 1
            inner, closing, after = lines[number + 1 : stop], None, tuple(lines[stop:])
        else:
            inner, closing, after = lines[number + 1 : end], lines[end], tuple(lines[end + 1 :])
        return FenceBlock(
            before=tuple(lines[:number]),
            opening=line,
            prefix=prefix,
            info=info.strip(),
            body="\n".join(_strip_prefix(row, prefix) for row in inner),
            closing=closing,
            after=after,
        )
    return None


def join_fence_block(block: FenceBlock, body: str) -> str:
    """울타리의 안쪽 글만 바꾼 블록 글 — 안쪽 줄마다 머리를 붙이고 나머지 줄은 그대로."""
    inner = [_add_prefix(row, block.prefix) for row in body.split("\n")] if body else []
    closing = [] if block.closing is None else [block.closing]
    return "\n".join([*block.before, block.opening, *inner, *closing, *block.after])


def format_flowchart_block(chart: Flowchart, block: FenceBlock | None = None) -> str:
    """그래프 → 블록 글. block이 있으면 그 울타리의 안쪽 줄만 새로, 없으면 맨 위 ```mermaid 울타리를 새로 만든다."""
    if block is None:
        return "\n".join([f"```{DEFAULT_INFO}", format_flowchart(chart), "```"])
    return join_fence_block(block, format_flowchart(chart))


def _is_closing(line: str, fence: str) -> bool:
    """머리(목록 · 인용)를 뗀 줄이 닫는 울타리인가 — 남은 들여쓰기는 세 칸까지다(네 칸 이상 들여쓴 ```는 울타리 안의 글, CommonMark)."""
    found = _CLOSING_RE.fullmatch(line)
    return found is not None and found.group("fence")[0] == fence[0] and len(found.group("fence")) >= len(fence)


def _is_inside(line: str, prefix: str) -> bool:
    """닫지 않은 울타리 안에 이 줄이 드는가 — 인용은 `>`로 이어지는 줄, 목록은 같은 들여쓰기(빈 줄은 안), 머리가 없으면 끝까지."""
    if not prefix:
        return True
    if ">" in prefix:
        return line.lstrip().startswith(">")
    return not line.strip() or line.startswith(prefix)


def _strip_prefix(line: str, prefix: str) -> str:
    """줄 머리에서 prefix만큼 떼기 — 머리의 글자마다: 인용 `>`는 앞 빈칸을 건너뛰고 하나 떼고(`>>` · `> >` · `>  >`는 같은 겹), 빈칸은 있으면 하나 뗀다.
    인용 표시가 없는 줄(느슨한 이어짐) · 덜 들여 쓴 줄은 있는 만큼만 뗀다."""
    at = 0
    for k, char in enumerate(prefix):
        if char == ">":
            skip = at
            while skip < len(line) and line[skip] in " \t":
                skip += 1
            if skip < len(line) and line[skip] == ">":
                at = skip + 1
                if prefix[k + 1 : k + 2] != " " and at < len(line) and line[at] in " \t":
                    at += 1  # 인용 표시에 딸린 빈칸 하나(머리에 그 빈칸이 따로 적혀 있으면 그쪽이 뗀다)
        elif at < len(line) and line[at] in " \t":
            at += 1
    return line[at:]


def _add_prefix(row: str, prefix: str) -> str:
    return prefix + row if row else prefix.rstrip()  # 빈 줄은 줄 끝 빈칸 없이(인용 ">"는 남는다)
