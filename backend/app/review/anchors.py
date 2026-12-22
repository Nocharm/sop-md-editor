"""의견 닻(설계 §6.5 · D34 · D35) — 검토자가 미리보기에서 고른 글이 지금 원문의 어디인지 다시 찾고, 고침 제안을 원문의 그 자리에 넣는다.
순수 — stdlib · app.dialect · blocks.py만(tests/review/test_anchors.py가 import를 본다). 애매하면 늘 낡음 · 못 넣음이다: 의견이 다른 글에 붙어 보이거나
제안이 엉뚱한 자리에 들어가는 것보다 낫다.

블록 글 = 미리보기에서 그 블록에 보이는 글. 글 노드 그대로(줄바꿈은 빈칸 하나, <pre> 안만 그대로), <br>은 줄바꿈, 표는 칸 사이 탭 · 줄 사이 줄바꿈,
그림 문단은 캡션, 아이콘 · 그림 · 원시 HTML은 빈 글이다(app/dialect/positions.py read_visible_text). 화면은 같은 규칙으로 DOM을 걷고, 두 쪽 시험이
tests/review/block_text_cases.json을 같이 본다.

쓰는 차례 — 위치는 모두 Python 글자 위치다. API로 낼 때 review.utf16(원문) · block.utf16(블록 글) · to_utf16_edits(고침)로 바꾼다. 해석이 드는
1 · 4 · 5는 스레드에서 부른다.
1. review = build_review_source(원문) — 원문 하나에 한 번이면 닻이 몇이든 푼다.
2. 의견 달기 — 화면이 보낸 (표지, 고른 글, 앞뒤 문맥, 처음 자리)로 만든 Anchor를 capture_selection(block, …)에 넣어 나온 닻의 모든 칸을 저장한다. None이면
   그 사이 글이 바뀐 것이니 거절한다. 블록 전체 의견은 Anchor(표지), 문서 전체 의견은 Anchor()다.
3. 목록 — resolve_anchor(review, 닻). 제안은 낡지 않았고 build_suggestion_edits(resolved, 제안 글)이 None이 아닐 때 "받기 가능"(해석하지 않아 싸다).
4. 받기 — apply_suggestion(review, 닻, 제안 글)이 SourceChange면 change.edits를 원문에 얹고 change.applied의 모든 칸을 의견에 남긴다. 글이면 못 넣은
   까닭이다. 받은 의견은 그 뒤로 applied.anchor로 푼다(지운 제안이면 블록 전체로 풀린다). 제안 글은 화면의 한 줄 칸에서 온 그대로 준다 — 칸 사이 ·
   줄바꿈이 빈칸이 되어 와도 된다.
5. 받기 취소 — revert_suggestion(review, applied)가 SourceChange면 얹고, None이면 그 사이 바뀐 것이다.
6. 받기 · 받기 취소 뒤 — 같은 블록의 다른 닻(받은 의견이면 applied.anchor)은 carry_anchor(review, change, 닻)로 새 글에 옮겨 저장한다."""

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from itertools import accumulate
from typing import Literal

from app.dialect import TextEdit, apply_edits
from app.review.blocks import ReviewBlock, ReviewSource, build_review_source

CONTEXT_CHARS = 32  # 고른 글 앞뒤로 남기는 글자 수(쪽마다). 이보다 짧은 문맥은 블록의 처음 · 끝이었다는 뜻이라, 바꾸면 저장된 닻이 다르게 읽힌다
MIN_ANCHOR_EVIDENCE = 12  # 고른 글 + 맞은 문맥이 이 글자 수는 되어야 같은 글로 본다 — 내리면 "3회"가 뒤 문장의 "3회"에 붙고, 올리면 옆 글이 조금만 바뀌어도 낡음이 된다
NO_TWIN = -1  # 닻을 만들 때 블록 안에 똑같은 글이 하나뿐이었다
WORD_DIFF_LIMIT = 500_000  # 제안 비교에서 두 쪽 낱말 수의 곱 한도 — 넘으면 바뀐 곳을 한 덩이로 본다(그 안에 표시가 있으면 못 넣는다). 한도에서 최악 20ms(2026-12-22 측정), 의견 목록이 제안마다 비교한다
_WORD_RE = re.compile(r"\w+\s*|[^\w\s]\s*|\s+")  # 먼저 이것으로 — 빈칸을 낱말에 붙이면 2,000자 비교가 20ms에서 1ms가 된다(따로면 빈칸마다 짝이 수백이다)
_TOKEN_RE = re.compile(r"\w+|\s+|[^\w\s]")  # 바뀐 덩이 안은 이것으로 — 나란히 바뀐 두 낱말 사이의 빈칸 · 표시를 건드리지 않게
_MARKUP_RE = re.compile(r"[\\`*_\[\]<&~|^]|(?<=\{)#")  # 줄 가운데서도 문법이 되는 글자 — "|" · "^"는 표 칸과 병합 표시(^^), "{#"는 블록 표지(역슬래시가 앞에만 있으면 표지로 읽힌다)
_LEADING_MARKUP_RE = re.compile(r"\A(\s*\d*)([#>+\-=:.)])")  # 줄 앞에서만 문법이 되는 글자 — 제목 · 인용 · 목록(- · 1. · 1)) · 밑줄 제목 · 상자
_BREAK_RE = re.compile(r"[\t\n]")  # 블록 글의 칸 사이 · 줄바꿈
_LITERAL_KINDS = frozenset({"code", "flowchart"})  # 빈칸 · 줄바꿈까지 글인 블록

AnchorState = Literal["ok", "stale", "general"]
StaleReason = Literal["block_missing", "text_changed"]
ApplyFailure = Literal["stale", "markup"]  # markup — 바꿀 글 사이에 표시(** · 링크 · 아이콘)나 칸 경계가 있거나, 넣으면 그 글 말고도 달라진다
Target = tuple[int, int, str]  # 블록 글 [시작, 끝)을 이 글로


@dataclass(frozen=True)
class Anchor:
    """저장하는 닻. 표지가 없으면 문서 전체 의견, 고른 글이 비면 블록 전체."""

    block_id: str | None = None
    quote: str = ""
    prefix: str = ""  # 고른 글 바로 앞 CONTEXT_CHARS자까지
    suffix: str = ""
    start: int = 0  # 블록 글 안 처음 자리
    twin_context: int = NO_TWIN  # 만들 때 블록 안의 똑같은 다른 글이 이 문맥과 가장 많이 맞던 글자 수 — 다시 찾은 글은 이보다 더 맞아야 한다
    block_length: int = 0  # 만들 때 블록 글의 글자 수 — 문맥까지 똑같은 글이 이어진 곳(같은 줄이 열 개인 표)에서는 이것이 그대로일 때만 제자리로 본다


@dataclass(frozen=True)
class ResolvedAnchor:
    state: AnchorState
    reason: StaleReason | None = None  # stale일 때만
    block: ReviewBlock | None = None  # 글이 바뀌어 낡았어도 있다 — 화면이 블록 머리로 간다
    text_range: tuple[int, int] | None = None  # 블록 글 안 고른 글 — 블록 전체 의견이면 None
    source_range: tuple[int, int] | None = None  # 원문에서 칠할 범위 — 사이의 ** 같은 표시까지, 자리를 모르면 None


@dataclass(frozen=True)
class AppliedSuggestion:
    """받은 제안 — 받기 취소에 쓴다."""

    anchor: Anchor  # 넣은 글의 닻 — 지운 제안이면 고른 글이 비고 앞뒤 문맥만 있다
    replaced: str  # 빠진 화면 글 — 고른 글, 지운 제안이면 함께 지운 빈칸까지
    source_before: str  # 그 글(닿은 표시까지)의 원문 — 바꾸기 전과 뒤
    source_after: str


@dataclass(frozen=True)
class SourceChange:
    """다시 해석해 확인을 마친 원문 고침."""

    edits: tuple[TextEdit, ...]  # 고치기 전 원문 기준
    review: ReviewSource  # 고친 뒤 원문(review.parsed.source) — 다른 닻을 바로 풀 수 있다
    source_range: tuple[int, int]  # 고친 뒤 원문에서 바뀐 글(닿은 표시까지)의 범위
    target: Target  # 고치기 전 블록 글의 어디가 무슨 글이 됐는지
    applied: AppliedSuggestion | None = None  # 받기일 때만


def capture_selection(block: ReviewBlock, selected: Anchor) -> Anchor | None:
    """화면에서 고른 글(selected)을 저장할 닻으로 — 문맥 길이 · twin_context · block_length를 서버가 다시 센다. 화면이 보던 글은 지금 원문보다 낡았을 수 있고
    거기 똑같은 다른 글이 있었는지는 알 수 없으므로, 보낸 문맥이 다 맞는 곳만 받는다(여럿이면 처음 자리에 가까운 곳). 못 찾으면 None — 다시 고르면 된다."""
    text = block.text
    starts = [at for at in _iter_occurrences(text, selected.quote) if _has_sent_context(text, at, selected)]
    if not starts:
        return None
    start = min(starts, key=lambda at: abs(at - selected.start))
    return build_anchor(block, start, start + len(selected.quote))


def build_anchor(block: ReviewBlock, start: int, end: int) -> Anchor:
    """블록 글 [start, end)의 닻 — 앞뒤 문맥과, 똑같은 다른 글이 그 문맥과 얼마나 비슷한지를 지금 글에서 센다."""
    text = block.text
    prefix, suffix = text[max(0, start - CONTEXT_CHARS) : start], text[end : end + CONTEXT_CHARS]
    anchor = Anchor(block.id, text[start:end], prefix, suffix, start, block_length=len(text))
    twins = (sum(_match_context(text, at, anchor)) for at in _iter_occurrences(text, anchor.quote) if at != start)
    return replace(anchor, twin_context=max(twins, default=NO_TWIN))


def find_anchor(text: str, anchor: Anchor) -> tuple[int, int] | None:
    """블록 글에서 고른 글의 지금 자리 — 똑같은 글 가운데 문맥이 더 맞는 곳, 같으면 처음 자리에 가까운 곳. 같은 글이라 볼 근거가 모자라면 None."""
    is_unchanged = len(text) == anchor.block_length and text.startswith(anchor.quote, anchor.start)
    if is_unchanged and _is_whole_context(text, anchor.start, anchor):
        return anchor.start, anchor.start + len(anchor.quote)
    best: tuple[int, int, int] | None = None  # (맞은 문맥, 처음 자리에서 먼 만큼 뺀 값, 자리)
    for start in _iter_occurrences(text, anchor.quote):
        matched = sum(_match_context(text, start, anchor))
        found = (matched, -abs(start - anchor.start), start)
        if (best is None or found > best) and _is_same_text(text, start, anchor, matched):
            best = found
    return None if best is None else (best[2], best[2] + len(anchor.quote))


def resolve_anchor(review: ReviewSource, anchor: Anchor) -> ResolvedAnchor:
    if anchor.block_id is None:
        return ResolvedAnchor("general")
    block = review.get_block(anchor.block_id)
    if block is None:
        return ResolvedAnchor("stale", "block_missing")
    if not anchor.quote:
        return ResolvedAnchor("ok", None, block, None, block.find_source_range(0, len(block.text)))
    found = find_anchor(block.text, anchor)
    if found is None:
        return ResolvedAnchor("stale", "text_changed", block)
    return ResolvedAnchor("ok", None, block, found, block.find_source_range(*found))


def build_suggestion_edits(resolved: ResolvedAnchor, suggestion: str) -> list[TextEdit] | None:
    """제안 글로 바꾸는 고침 — 바뀐 낱말만 고쳐 굵게 · 링크 · 아이콘을 지킨다. 하나라도 원문에 옮기지 못하면 None. 넣어 보지는 않으므로 실제로 받을
    때는 apply_suggestion이 확인한다."""
    if resolved.block is None or resolved.text_range is None:
        return None
    return _build_edits(resolved.block, _fit_to_edges(resolved.block, *resolved.text_range, suggestion), is_escaped=False)


def apply_suggestion(review: ReviewSource, anchor: Anchor, suggestion: str) -> SourceChange | ApplyFailure:
    """제안을 원문에 넣는다 — 다시 해석해 그 블록의 고른 글만 제안 글이 되고 문서의 나머지가 그대로일 때만. 제안에 든 글자가 마크다운으로 읽혀
    어긋나면 이스케이프해 한 번 더 넣어 본다."""
    resolved = resolve_anchor(review, anchor)
    block = resolved.block
    if resolved.state != "ok" or block is None:
        return "stale"
    if resolved.text_range is None:
        return "markup"
    target = _fit_to_edges(block, *resolved.text_range, suggestion)
    plain, escaped = _build_edits(block, target, is_escaped=False), _build_edits(block, target, is_escaped=True)
    for edits in (plain, escaped if escaped != plain else None):
        change = _check_edits(review, block, edits, target) if edits is not None else None
        applied = _record_applied(review, block, change, target) if change is not None else None
        if change is not None and applied is not None:
            return replace(change, applied=applied)
    return "markup"


def revert_suggestion(review: ReviewSource, applied: AppliedSuggestion) -> SourceChange | None:
    """받기 취소 — 넣은 글이 그 자리에 있고 그 원문이 받을 때와 글자까지 같을 때만, 바꾸기 전 원문으로 되돌린다."""
    anchor = applied.anchor
    block = review.get_block(anchor.block_id) if anchor.block_id is not None else None
    if block is None:
        return None
    found = find_anchor(block.text, anchor) if anchor.quote else _find_junction(block.text, anchor)
    spot = block.find_enclosing_range(*found) if found is not None else None
    if found is None or spot is None or review.parsed.source[slice(*spot)] != applied.source_after:
        return None
    skipped, before, after = _trim_common(applied.source_after, applied.source_before)
    at = spot[0] + skipped
    edits = [TextEdit(at, at + len(before), after)] if before or after else []
    return _check_edits(review, block, edits, (*found, applied.replaced))


def carry_anchor(review: ReviewSource, change: SourceChange, anchor: Anchor) -> Anchor:
    """받기 · 받기 취소로 글이 바뀐 블록에 달린 다른 닻을 바뀐 글에서 다시 만든다(review는 고치기 전 원문). 어디가 바뀌었는지는 이때만 안다 — 두면 문맥으로
    다시 찾아야 하는데 짧은 글이나 똑같은 줄이 이어진 표에서는 근거가 모자라 낡아 버린다. 지금 못 찾거나 바뀐 글과 겹치면 그대로 둔다."""
    if anchor.block_id is None:
        return anchor
    before, after = review.get_block(anchor.block_id), change.review.get_block(anchor.block_id)
    if before is None or after is None:
        return anchor
    found = find_anchor(before.text, anchor) if anchor.quote else _find_junction(before.text, anchor)
    if found is None:
        return anchor
    start, end, text = change.target
    shift = 0
    for low, high, new in _find_changes(before.text[start:end], text):  # 문장을 통째로 고른 제안도 바뀐 낱말 사이의 글은 그대로다
        is_before, is_after = start + high <= found[0], start + low >= found[1]
        if is_before == is_after:  # 둘 다 아니면 겹쳤고, 둘 다면 글을 지운 바로 그 자리에 새 글이 들어왔다
            return anchor
        shift += len(new) - (high - low) if is_before else 0
    return build_anchor(after, found[0] + shift, found[1] + shift)


def is_same_suggestion(quote: str, suggestion: str) -> bool:
    """고른 글과 다름없는 제안인지 — 한 줄 칸에서 쓴 제안은 칸 사이 · 줄바꿈이 빈칸으로 온다."""
    return suggestion in (quote, _BREAK_RE.sub(" ", quote))


def _is_same_text(text: str, start: int, anchor: Anchor, matched: int) -> bool:
    """똑같은 글이라도 문맥이 딴판이면 다른 글이다 — "3회"를 "4회"로 고친 뒤 뒤 문장의 "3회"에 붙지 않게. 만들 때 이미 똑같은 글이 또 있었으면(표의
    같은 칸 · 되풀이한 문장) 글이 길어도 근거가 못 된다: 그 쌍둥이보다 문맥이 더 맞아야 한다."""
    if matched <= anchor.twin_context:
        return False
    return len(anchor.quote) + matched >= MIN_ANCHOR_EVIDENCE or _is_whole_context(text, start, anchor)


def _is_whole_context(text: str, start: int, anchor: Anchor) -> bool:
    """닻의 문맥이 다 맞는지 — 짧은 문맥은 블록 처음 · 끝이었으니 지금도 거기여야 한다."""
    end = start + len(anchor.quote)
    is_whole_before = text.endswith(anchor.prefix, 0, start) and len(anchor.prefix) in (CONTEXT_CHARS, start)
    return is_whole_before and text.startswith(anchor.suffix, end) and len(anchor.suffix) in (CONTEXT_CHARS, len(text) - end)


def _has_sent_context(text: str, start: int, selected: Anchor) -> bool:
    """화면이 보낸 문맥이 다 맞는지 — 화면은 UTF-16으로 32를 세어 이모지가 들면 글자 수가 절반까지 준다. 그보다 짧으면 블록 처음 · 끝이어야 한다."""
    end, enough = start + len(selected.quote), CONTEXT_CHARS // 2
    has_before = text.endswith(selected.prefix, 0, start) and (len(selected.prefix) >= enough or len(selected.prefix) == start)
    return has_before and text.startswith(selected.suffix, end) and (len(selected.suffix) >= enough or len(selected.suffix) == len(text) - end)


def _match_context(text: str, start: int, anchor: Anchor) -> tuple[int, int]:
    """start에 있는 고른 글의 바로 앞에서 거꾸로, 바로 뒤에서 이어 닻의 문맥과 맞는 글자 수."""
    end = start + len(anchor.quote)
    before = _count_common(anchor.prefix[::-1], text[max(0, start - CONTEXT_CHARS) : start][::-1])
    return before, _count_common(anchor.suffix, text[end : end + CONTEXT_CHARS])


def _count_common(left: str, right: str) -> int:
    count = 0
    for a, b in zip(left, right, strict=False):
        if a != b:
            break
        count += 1
    return count


def _iter_occurrences(text: str, quote: str) -> Iterator[int]:
    """똑같은 글이 시작하는 자리 — 겹치는 것도. 빈 글은 어디에나 있으니 없다고 본다."""
    at = text.find(quote) if quote else -1
    while at >= 0:
        yield at
        at = text.find(quote, at + 1)


def _find_junction(text: str, anchor: Anchor) -> tuple[int, int] | None:
    """지운 글의 자리 — 앞뒤 문맥이 그대로 맞닿은 곳이 하나뿐일 때만. 없는 글은 문맥 말고 근거가 없다."""
    if not text:  # 글을 다 지운 블록 — 그림 · 아이콘만 남은 문단, 빈 울타리
        return 0, 0
    spots = [at + len(anchor.prefix) for at in _iter_occurrences(text, anchor.prefix + anchor.suffix)]
    spots = [at for at in spots if _is_whole_context(text, at, anchor)]
    return (spots[0], spots[0]) if len(spots) == 1 else None


def _fit_to_edges(block: ReviewBlock, start: int, end: int, suggestion: str) -> Target:
    """문단 · 칸 · 줄의 처음과 끝에 닿은 빈칸은 마크다운이 버려 화면에 없다 — 제안에 딸려 온 그런 빈칸은 떼고, 글을 지울 때는 그 때문에 끝에 남거나
    둘로 겹칠 빈칸도 함께 지운다. 그래야 넣은 뒤의 글이 바란 글과 글자까지 같다."""
    text = block.text
    suggestion = _restore_breaks(text[start:end], suggestion)
    if block.kind in _LITERAL_KINDS:
        return start, end, suggestion
    is_first, is_last = block.is_line_start(start), block.is_line_end(end)
    suggestion = suggestion.lstrip(" \t\n") if is_first else suggestion
    suggestion = suggestion.rstrip(" \t\n") if is_last else suggestion
    if suggestion:
        return start, end, suggestion

    def is_loose_space(at: int) -> bool:
        """지울 글과 원문에서도 바로 이어진 빈칸 — 사이에 아이콘 같은 표시가 끼면 그것이 남으니 끝에 남는 빈칸이 아니다."""
        return 0 <= at < len(text) and text[at] == " " and block.find_edit_range(min(at, start), max(at + 1, end)) is not None

    picked = start
    while is_last and is_loose_space(start - 1):
        start -= 1
    while is_first and start == picked and is_loose_space(end):
        end += 1
    if not (is_first or is_last) and text[end] == " " and is_loose_space(start - 1):
        start -= 1
    return start, end, ""


def _restore_breaks(old: str, new: str) -> str:
    """한 줄 입력 칸에서 쓴 제안에는 고른 글의 칸 사이 · 줄바꿈이 빈칸으로 온다 — 바꾸지 않은 그 빈칸을 제 글자로 되돌린다. 줄바꿈이나 탭이 하나라도 든
    제안은 그것을 담을 수 있는 칸에서 왔으니 그대로 둔다."""
    if not _BREAK_RE.search(old) or _BREAK_RE.search(new):
        return new
    parts: list[str] = []
    at = 0
    for low, high, text in _find_changes(_BREAK_RE.sub(" ", old), new):
        parts += (old[at:low], text)
        at = high
    return "".join(parts) + old[at:]


def _build_edits(block: ReviewBlock, target: Target, *, is_escaped: bool) -> list[TextEdit] | None:
    """바뀐 곳마다 원문 고침 하나 — 원문에 옮길 수 없는 곳이 하나라도 있으면 None."""
    start, end, text = target
    old = block.text[start:end]
    changes = _find_changes(old, text)
    if is_escaped and len(changes) > 1:
        low, high = changes[0][0], changes[-1][1]
        if block.find_edit_range(start + low, start + high) is not None:
            # 사이에 남긴 글자도 새 글자와 함께 문법이 된다("칭량." → "1. 항목"의 ".") — 표시가 끼지 않았으면 한 덩이로 바꿔 함께 이스케이프한다
            changes = [(low, high, text[low : len(text) - len(old) + high])]
    edits: list[TextEdit] = []
    for low, high, new in changes:
        spot = block.find_edit_range(start + low, start + high, is_opening=low == 0)
        if spot is None or ("\n" in new and block.kind != "table"):  # 새 줄바꿈을 글로 적을 길은 표 칸의 <br>뿐이다
            return None
        written = _escape_markdown(new) if is_escaped else new
        edits.append(TextEdit(*spot, written.replace("\n", "<br>")))
    return edits


def _find_changes(old: str, new: str) -> list[Target]:
    """바뀐 곳만 — 낱말로 비교하고, 바뀐 덩이 안을 더 잘게 다시 비교한다."""
    return [
        (start + low, start + high, text)
        for start, end, replaced in _compare(old, new, _WORD_RE)
        for low, high, text in _compare(old[start:end], replaced, _TOKEN_RE)
    ]


def _compare(old: str, new: str, pattern: re.Pattern[str]) -> list[Target]:
    """pattern으로 가른 낱말의 차이. 처음과 바뀐 덩이마다 양 끝의 같은 글자를 뗀다 — "칭량은"을 "칭량을"로 고치면 "은"만 바뀐 것이다."""
    skipped, old, new = _trim_common(old, new)
    old_words, new_words = pattern.findall(old), pattern.findall(new)
    if len(old_words) * len(new_words) > WORD_DIFF_LIMIT:
        return [(skipped, skipped + len(old), new)]
    old_at, new_at = _list_offsets(old_words), _list_offsets(new_words)
    changes: list[Target] = []
    for tag, a1, a2, b1, b2 in SequenceMatcher(None, old_words, new_words, autojunk=False).get_opcodes():
        if tag != "equal":
            kept, before, after = _trim_common(old[old_at[a1] : old_at[a2]], new[new_at[b1] : new_at[b2]])
            start = skipped + old_at[a1] + kept
            changes.append((start, start + len(before), after))
    return changes


def _list_offsets(words: Sequence[str]) -> list[int]:
    return list(accumulate(map(len, words), initial=0))


def _trim_common(old: str, new: str) -> tuple[int, str, str]:
    """(앞에서 뗀 글자 수, 남은 옛 글, 남은 새 글)."""
    head = _count_common(old, new)
    old, new = old[head:], new[head:]
    tail = _count_common(old[::-1], new[::-1])
    return head, old[: len(old) - tail], new[: len(new) - tail]


def _escape_markdown(text: str) -> str:
    return _LEADING_MARKUP_RE.sub(r"\1\\\2", _MARKUP_RE.sub(r"\\\g<0>", text))


def _check_edits(review: ReviewSource, block: ReviewBlock, edits: Sequence[TextEdit], target: Target) -> SourceChange | None:
    """고침을 얹어 다시 해석한다 — 그 블록의 글이 target대로만 바뀌고 문서의 나머지(겹 · 다른 블록의 표지 · 종류 · 글)가 그대로일 때만."""
    start, end, text = target
    at = next(index for index, entry in enumerate(review.outline) if entry[:2] == (block.kind, block.id))
    expected = (*review.outline[at][:-1], block.text[:start] + text + block.text[end:])
    changed = build_review_source(apply_edits(review.parsed.source, edits))
    if changed.outline != [*review.outline[:at], expected, *review.outline[at + 1 :]]:
        return None
    after = changed.get_block(block.id)
    spot = after.find_enclosing_range(start, start + len(text)) if after is not None else None
    return SourceChange(tuple(edits), changed, spot, target) if spot is not None else None


def _record_applied(review: ReviewSource, block: ReviewBlock, change: SourceChange, target: Target) -> AppliedSuggestion | None:
    """받기 취소에 쓸 것 — 고침이 고른 글(닿은 표시까지) 밖에 걸쳤으면 되돌릴 수 없으니 None."""
    start, end, text = target
    old, new = review.parsed.source, change.review.parsed.source
    low, high = change.source_range
    old_high = high - len(new) + len(old)
    after = change.review.get_block(block.id)
    if after is None or old[:low] + new[low:high] + old[old_high:] != new:
        return None
    return AppliedSuggestion(build_anchor(after, start, start + len(text)), block.text[start:end], old[low:old_high], new[low:high])
