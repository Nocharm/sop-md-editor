"""표지에서 떨어진 초안 표시를 되살리기(D73 · D74) — 표지는 글 밖의 글자라 편집 한 번(표지 앞의 Enter · 글만 잘라 옮기기 · 가르기 · 되돌리기)에 글과 헤어진다.
저장이 앞에 저장된 글과 견줘, 확인하지 않은 초안의 글이 표시 없는 블록에 있으면 그 블록에 표시를 단다. 얼림은 저장된 글로 보니 여기가 마지막 문이다.

잘못 단 표시는 사람이 확인 한 번으로 지우지만 잃은 표시는 아무도 모른다 — 의심스러우면 단다. 아래 앞의 네 수는 지어낸 SOP 문장(영어 · 한국어 90개씩)에 무작위
편집을 돌려 정했다(2026-12-23): 표시를 잃은 조각(세 낱말부터)은 글이 그대로면 모두 찾고(9,830개), 낱말 열에 하나를 함께 고쳤으면 1% 안팎을 놓치며, 사람 글만 고친
저장은 0.4% 아래로 헛표시가 붙는다. 수를 올리면 놓치는 것이, 내리면 헛표시가 는다.

저장은 단일 워커에서 도니 초안 수 × 블록 수로 느는 일은 하지 않는다. 블록 여럿에 든 흔한 말로는 후보를 찾지 않고(그런 말뿐인 새 글은 견주지 않고 초안으로 본다), 견준 수가
한도를 넘으면 새로 쓴 블록을 모두 초안으로 본다."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import NamedTuple

from app.dialect.markers import DRAFT_MARK, MARKER_RE, ensure_block_ids, find_draft_mark
from app.dialect.tree import FLOWCHART_LANG
from app.dialect.types import BlockKind, ParsedDocument, TextEdit

MOST = 0.5  # 초안이 잃은 글 가운데 이만큼이 표시 없는 블록에 있으면 옮겨 간 것으로 본다(비율) — 나머지는 사람이 지웠거나 고쳤다
NEARLY_ALL = 0.8  # 새로 든 글의 이만큼이 초안이 잃은 글이면, 그 초안을 거의 다 지웠어도 거기서 남은 조각으로 본다(비율)
SMALLEST_PIECE = 5  # 그렇게 볼 조각의 낱말 + 이웃 수(세 낱말이 이어진 만큼) — 더 짧으면 사람이 같은 말로 시작한 글과 가를 수 없다
COPIED_PAIRS = 4  # 초안과 이웃한 낱말이 이만큼 같으면(다섯 낱말이 이어진 만큼) 베낀 것으로 본다 — 그 초안이 제자리에 그대로 있어도
MAX_PLACES = 8  # 새로 쓴 블록 이보다 많은 곳에 든 말은 흔한 말이다(블록 수) — 올리면 견줄 것이 그만큼 는다
MAX_COMPARISONS = 50_000  # 저장 하나가 견줄 초안과 블록의 짝 수(하나에 1 µs쯤) — 넘으면 새로 쓴 블록을 모두 초안으로 본다
_WORD_RE = re.compile(r"[^\W\d_]+")  # 글자로 된 낱말만 — 번호를 다시 매긴 제목끼리 글이 오간 것으로 보이지 않게
_FLOW_TEXT_RE = re.compile(r'"([^"\n]*)"')  # 흐름도의 상자 · 화살표 글 — 나머지(머리 · 상자 id)는 흐름도마다 같아 옮겨 온 글로 보인다

Trace = str | tuple[str, str]  # 낱말 하나나 이웃한 두 낱말 — 낱말만 보면 흔한 말이 겹치고, 이웃만 보면 한 낱말짜리 글을 못 본다


class _MarkedText(NamedTuple):
    """표지 하나가 거느린 글."""

    key: str | None  # 표지의 id
    index: int  # 글이 든 블록의 차례(blocks)
    is_draft: bool
    words: tuple[str, ...]


def restore_draft_marks(previous: ParsedDocument, parsed: ParsedDocument) -> list[TextEdit]:
    """parsed에 표지를 다는 고침(ensure_block_ids)에, 앞 글(previous)의 확인 안 한 초안이 잃은 표시까지. 글이 옮겨 간 것을 찾았으면 제자리에 홀로 남은 표지는 지운다."""
    found, moved = find_unmarked_drafts(previous, parsed)
    blocks = tuple(replace(block, is_draft=True) if index in found else block for index, block in enumerate(parsed.blocks))
    return ensure_block_ids(replace(parsed, blocks=blocks), moved=moved)


def find_unmarked_drafts(previous: ParsedDocument, parsed: ParsedDocument) -> tuple[set[int], set[str]]:
    """표시 없는 블록 가운데 앞 글(previous)의 초안에서 온 글이 든 것(parsed.blocks의 차례)과, 거기로 글이 옮겨 간 초안의 id. 같은 표지가 표시 없이 남은 글은 사람이
    확인한 것이라 고르지 않는다 — 확인한 것은 그 글뿐이라, 거기서 갈라져 나간 글은 그래도 본다."""
    before = _read_texts(previous)
    drafts = {text.key or f"#{text.index}": text.words for text in before if text.is_draft}
    plain = {text.key: text.words for text in before if not text.is_draft}
    own_texts = {text.words for text in before if not text.is_draft} - {*drafts.values()}  # 옮기거나 표지 없이 다시 붙인 사람 글
    intact: set[str] = set()  # 표시도 글도 그대로인 초안
    confirmed: dict[str, set[Trace]] = {}
    held: set[Trace] = set()  # 표시가 있는 블록에 새로 든 글 — 거기로 간 글은 표시를 잃지 않았다
    written: dict[int, set[Trace]] = {}  # 표시 없는 블록마다 이번에 새로 든 글
    for key, index, is_draft, words in _read_texts(parsed):
        if key is not None and key in drafts:
            if not is_draft:
                confirmed[key] = _read_traces(words)
            elif drafts[key] == words:
                intact.add(key)
            else:
                held |= _read_traces(words)
        elif is_draft:
            held |= _read_traces(words)
        elif words not in own_texts and (added := _read_traces(words) - _read_traces(plain.get(key, ()) if key is not None else ())):
            written.setdefault(index, set()).update(added)
    if not written:
        return set(), set()
    return _match_drafts(drafts, written, intact, confirmed, held, {pair for text in before if not text.is_draft for pair in _read_pairs(text.words)})


def _match_drafts(
    drafts: Mapping[str, tuple[str, ...]],
    written: Mapping[int, set[Trace]],
    intact: set[str],
    confirmed: Mapping[str, set[Trace]],
    held: set[Trace],
    own_pairs: set[tuple[str, str]],  # 사람이 이미 쓰던 말 — 초안에도 있다고 베낀 글은 아니다
) -> tuple[set[int], set[str]]:
    """find_unmarked_drafts의 견주기 — 초안마다 드문 말을 나눠 가진 블록만 본다."""
    where = _index_traces(written)
    found: set[int] = set()
    moved: set[str] = set()
    common: set[Trace] = set()  # 초안에 있던 흔한 말 — 어느 블록으로 갔는지 가리지 못한다
    compared = 0
    for key, words in drafts.items():
        pairs = _read_pairs(words)
        lost = _read_traces(words) - held - confirmed.get(key, set()) if key not in intact else set()
        copied = pairs - own_pairs if key not in confirmed else set()
        near: set[int] = set()
        for trace in lost | copied:
            places = where.get(trace, ())
            if len(places) > MAX_PLACES:
                common.add(trace)
            elif isinstance(trace, tuple) or not pairs:
                near.update(places)
            else:  # 초안의 여러 낱말 가운데 하나만 겹친 것은 우연이다 — 새 글이 그 낱말뿐인 블록만
                near.update(index for index in places if len(written[index]) == 1)
        compared += len(near)
        if compared > MAX_COMPARISONS:
            return set(written), set()  # 홀로 남은 표지는 둔다 — 어디로 갔는지 모른다
        if holders := _find_holders(lost, {index: written[index] for index in near}):
            found |= holders
            moved.add(key)
        found |= {index for index in near - found if len(written[index] & copied) >= COPIED_PAIRS}
    # 새 글의 반이 초안에 있던 흔한 말이면 되풀이되는 틀 문장이다 — 어느 초안의 것인지 가릴 수 없으니 초안으로 본다
    return found | {index for index, added in written.items() if len(added & common) >= MOST * len(added)}, moved


def _index_traces(written: Mapping[int, set[Trace]]) -> dict[Trace, list[int]]:
    """낱말 · 이웃한 두 낱말 → 그것이 새로 든 블록."""
    where: dict[Trace, list[int]] = {}
    for index, added in written.items():
        for trace in added:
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
            texts += [_MarkedText(found["id"], index, DRAFT_MARK in found["classes"], _read_words([line], block.kind)) for line, found in stuck.items()]
            lines, is_draft = [line for line in lines if line not in stuck], False
        texts.append(_MarkedText(block.id, index, is_draft, _read_words(lines, block.kind)))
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
