"""표지에서 떨어진 초안 표시를 되살리기(D73 · D74) — 표지는 글 밖의 글자라 편집 한 번(표지 앞의 Enter · 글만 잘라 옮기기 · 가르기 · 되돌리기)에 글과 헤어진다.
저장이 앞에 저장된 글과 견줘, 확인하지 않은 초안의 글이 표시 없는 블록에 있으면 그 블록에 표시를 단다. 얼림은 저장된 글로 보니 여기가 마지막 문이다.

잘못 단 표시는 사람이 확인 한 번으로 지우지만 잃은 표시는 아무도 모른다 — 의심스러우면 단다. 아래 네 수는 지어낸 SOP 문장(영어 · 한국어 90개씩)에 무작위 편집을
돌려 정했다(2026-12-23): 표시를 잃은 조각(세 낱말부터)은 글이 그대로면 모두 찾고(9,830개), 낱말 열에 하나를 함께 고쳤으면 1% 안팎을 놓치며, 사람 글만 고친 저장은
0.4% 아래로 헛표시가 붙는다. 수를 올리면 놓치는 것이, 내리면 헛표시가 는다."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import NamedTuple

from app.dialect.markers import MARKER_RE, build_draft_edit, ensure_block_ids, find_draft_mark
from app.dialect.tree import FLOWCHART_LANG
from app.dialect.types import BlockKind, ParsedDocument, TextEdit

MOST = 0.5  # 초안이 잃은 글 가운데 이만큼이 표시 없는 블록에 있으면 옮겨 간 것으로 본다(비율) — 나머지는 사람이 지웠거나 고쳤다
NEARLY_ALL = 0.8  # 새로 든 글의 이만큼이 초안이 잃은 글이면, 그 초안을 거의 다 지웠어도 거기서 남은 조각으로 본다(비율)
SMALLEST_PIECE = 5  # 그렇게 볼 조각의 낱말 + 이웃 수(세 낱말이 이어진 만큼) — 더 짧으면 사람이 같은 말로 시작한 글과 가를 수 없다
COPIED_PAIRS = 4  # 초안과 이웃한 낱말이 이만큼 같으면(다섯 낱말이 이어진 만큼) 베낀 것으로 본다 — 그 초안이 제자리에 그대로 있어도
_WORD_RE = re.compile(r"[^\W\d_]+")  # 글자로 된 낱말만 — 번호를 다시 매긴 제목끼리 글이 오간 것으로 보이지 않게
_FLOW_TEXT_RE = re.compile(r'"([^"\n]*)"')  # 흐름도의 상자 · 화살표 글 — 나머지(머리 · 상자 id)는 흐름도마다 같아 옮겨 온 글로 보인다

Trace = str | tuple[str, str]  # 낱말 하나나 이웃한 두 낱말 — 낱말만 보면 흔한 말이 겹치고, 이웃만 보면 한 낱말짜리 글을 못 본다


class _MarkedText(NamedTuple):
    """표지 하나가 거느린 글."""

    key: str  # 표지의 id — 아직 표지가 없는 블록은 차례
    index: int  # 글이 든 블록의 차례(blocks)
    is_draft: bool
    words: tuple[str, ...]


def restore_draft_marks(previous: ParsedDocument, parsed: ParsedDocument) -> list[TextEdit]:
    """parsed(표지를 단 글)에서 표시를 잃은 초안에 표시를 다는 고침. 아직 표지가 없는 블록이면 표지째 단다. 글이 옮겨 간 것을 찾았으면 제자리에 홀로 남은 표지는 지운다."""
    found, moved = find_unmarked_drafts(previous, parsed)
    if not found:
        return []
    marks = [build_draft_edit(parsed, block) for index, block in enumerate(parsed.blocks) if index in found and block.marker is not None]
    blocks = tuple(replace(block, is_draft=True) if index in found and block.marker is None else block for index, block in enumerate(parsed.blocks))
    strays = tuple(stray for stray in parsed.strays if stray.id not in moved)
    left = [TextEdit(*stray.span, "") for stray in parsed.strays if stray.id in moved]
    return sorted([*marks, *ensure_block_ids(replace(parsed, blocks=blocks, strays=strays)), *left], key=lambda edit: (edit.start, edit.end))


def find_unmarked_drafts(previous: ParsedDocument, parsed: ParsedDocument) -> tuple[set[int], set[str]]:
    """표시 없는 블록 가운데 앞 글(previous)의 초안에서 온 글이 든 것(parsed.blocks의 차례)과, 거기로 글이 옮겨 간 초안의 id. 같은 표지가 표시 없이 남은 글은 사람이
    확인한 것이라 고르지 않는다 — 확인한 것은 그 글뿐이라, 거기서 갈라져 나간 글은 그래도 본다."""
    before = _read_texts(previous)
    drafts = {text.key: text.words for text in before if text.is_draft}
    plain = {text.key: text.words for text in before if not text.is_draft}
    own_texts = {*plain.values()} - {*drafts.values()}  # 옮기거나 표지 없이 다시 붙인 사람 글
    intact: set[str] = set()  # 표시도 글도 그대로인 초안
    confirmed: dict[str, set[Trace]] = {}
    held: set[Trace] = set()  # 표시가 있는 블록에 새로 든 글 — 거기로 간 글은 표시를 잃지 않았다
    written: dict[int, set[Trace]] = {}  # 표시 없는 블록마다 이번에 새로 든 글
    for text in _read_texts(parsed):
        if text.is_draft and drafts.get(text.key) == text.words:
            intact.add(text.key)
        elif text.is_draft:
            held |= _read_traces(text.words)
        elif text.key in drafts:
            confirmed[text.key] = _read_traces(text.words)
        elif text.words not in own_texts and (added := _read_traces(text.words) - _read_traces(plain.get(text.key, ()))):
            written.setdefault(text.index, set()).update(added)
    if not written:
        return set(), set()
    own_pairs = {pair for words in plain.values() for pair in _read_pairs(words)}  # 사람이 이미 쓰던 말 — 초안에도 있다고 베낀 글은 아니다
    where = _index_traces(written)
    found: set[int] = set()
    moved: set[str] = set()
    for key, words in drafts.items():
        pairs = _read_pairs(words)
        near = {index for trace in (*pairs, *words) for index in where.get(trace, ())} if pairs else set(written)
        if key not in intact and (holders := _find_holders(_read_traces(words) - held - confirmed.get(key, set()), {index: written[index] for index in near})):
            found |= holders
            moved.add(key)
        if key not in confirmed:
            found |= {index for index in near - found if len(written[index] & pairs - own_pairs) >= COPIED_PAIRS}
    return found, moved


def _index_traces(written: Mapping[int, set[Trace]]) -> dict[Trace, list[int]]:
    """이웃한 두 낱말 → 그것이 새로 든 블록. 낱말은 그것뿐인 블록만 적는다 — 흔한 낱말까지 적으면 긴 문서를 통째로 붙였을 때 블록마다 모든 초안과 견준다(5,000블록에 12초)."""
    where: dict[Trace, list[int]] = {}
    for index, added in written.items():
        for trace in added:
            if isinstance(trace, tuple) or len(added) == 1:
                where.setdefault(trace, []).append(index)
    return where


def _find_holders(lost: set[Trace], written: Mapping[int, set[Trace]]) -> set[int]:
    """초안이 잃은 글을 나눠 가진 블록 — 잃은 글이나 제 새 글의 반을 채우는 것(못 채우면 우연히 겹친 말이다). 다 모아도 잃은 글의 반이 안 되면 나머지는 지운 글이고, 새 글이
    거의 다 거기서 온 블록만 남는다."""
    shares = {index: shared for index, added in written.items() if (shared := added & lost) and len(shared) >= MOST * min(len(lost), len(added))}
    if shares and len(set().union(*shares.values())) >= MOST * len(lost):
        return set(shares)
    return {index for index, shared in shares.items() if len(shared) >= max(SMALLEST_PIECE, NEARLY_ALL * len(written[index]))}


def _read_texts(parsed: ParsedDocument) -> list[_MarkedText]:
    """블록마다 글 하나 — 빈 줄 없이 사람의 표 아래에 붙어 표의 줄로 읽히는 문단은 제 표지가 든 그 줄을 따로. 표의 글로 읽으면, 그 문단이 다시 떨어져 나간 것이 표의
    표시를 사람이 지운 것(확인)으로 보인다."""
    texts: list[_MarkedText] = []
    for index, block in enumerate(parsed.blocks):
        lines, is_draft = parsed.lines[block.line_start : block.line_end], block.is_draft
        if block.kind == "table" and find_draft_mark(parsed, block) is None:
            stuck = {line: found for line in lines if "{#" in line and (found := MARKER_RE.search(line))}
            texts += [_MarkedText(found.group(1), index, found.group(2) is not None, _read_words([line], block.kind)) for line, found in stuck.items()]
            lines, is_draft = [line for line in lines if line not in stuck], False
        texts.append(_MarkedText(block.id if block.id is not None else str(index), index, is_draft, _read_words(lines, block.kind)))
    return texts


def _read_words(lines: Sequence[str], kind: BlockKind) -> tuple[str, ...]:
    text = MARKER_RE.sub("", "\n".join(lines))
    if kind == "fence" and FLOWCHART_LANG in lines[0]:
        text = "\n".join(_FLOW_TEXT_RE.findall(text)) or text
    return tuple(_WORD_RE.findall(text.lower()))


def _read_traces(words: Sequence[str]) -> set[Trace]:
    return {*words, *_read_pairs(words)}


def _read_pairs(words: Sequence[str]) -> set[tuple[str, str]]:
    return set(zip(words, words[1:], strict=False))
