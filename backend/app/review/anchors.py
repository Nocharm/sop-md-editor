"""의견 닻(설계 §6.5 · D34 · D35) — 검토자가 미리보기에서 고른 글이 지금 원문의 어디인지 다시 찾고, 고침 제안을 원문의 그 자리에 넣는다.
순수 — stdlib · app.dialect · blocks.py만(tests/review/test_anchors.py가 import를 본다). 애매하면 늘 낡음 · 못 넣음이다: 의견이 다른 글에 붙어 보이거나
제안이 엉뚱한 자리에 들어가는 것보다 낫다.

블록 글 = 미리보기에서 그 블록에 보이는 글. 글 노드 그대로(줄바꿈은 빈칸 하나, <pre> 안만 그대로), <br>은 줄바꿈, 표는 칸 사이 탭 · 줄 사이 줄바꿈,
그림 문단은 캡션, 아이콘 · 그림 · 원시 HTML은 빈 글이다(app/dialect/positions.py read_visible_text). 그린 흐름도는 상자 글 다음에 화살표 글을 한 줄씩이다
(그리지 못한 흐름도는 원문이 그대로 보이니 코드와 같다). 화면은 같은 규칙으로 DOM을 걷고, 두 쪽 시험이 tests/review/block_text_cases.json을 같이 본다.

흐름도의 닻은 블록이 아니라 상자(화살표) 하나에 단다 — "확인" · "예"처럼 똑같은 글이 여럿이고, 상자를 고치거나 지우면 문맥만으로는 다른 상자에 붙는다. 앞 문맥의
맨 앞에 상자 id를 적어 두고(LABEL_NAME_END까지) 그 상자의 글에서만 찾으며, 문맥 · start · block_length도 그 글의 것이다. 상자 id가 바뀌거나 사라지면 낡음이다 —
화살표만은 두 끝이 이름이라, 상자를 끼워 끝이 바뀌어도 같은 상자에서 나가는 똑같은 글이 하나뿐이면 그것으로 찾는다. 그리지 못한 흐름도에 단 닻은 울타리 글의
것이라 그림이 되면 낡는다. 받은 제안만 그 뒤로도 울타리 글에서 찾는다 — 그 제안이 그림이 되게 했을 수 있다.

쓰는 차례 — 위치는 모두 Python 글자 위치다. API로 낼 때 review.utf16(원문) · block.utf16(블록 글) · to_utf16_edits(고침)로 바꾼다. 해석이 드는
1 · 4 · 5는 스레드에서 부른다.
1. review = build_review_source(원문) — 원문 하나에 한 번이면 닻이 몇이든 푼다.
2. 의견 달기 — 화면이 보낸 (표지, 고른 글, 앞뒤 문맥, 처음 자리)로 만든 Anchor를 capture_selection(block, …)에 넣어 나온 닻의 모든 칸을 저장한다. None이면
   그 사이 글이 바뀐 것이니 거절한다. 블록 전체 의견은 Anchor(표지), 문서 전체 의견은 Anchor()다.
3. 목록 — resolve_anchor(review, 닻). 제안은 낡지 않았고 build_suggestion_edits(resolved, 제안 글)이 None이 아닐 때 "받기 가능", 받은 제안은
   can_revert(review, applied)일 때 "받기 취소 가능"이다(둘 다 문서를 해석하지 않아 싸다 — 흐름도의 제안만 그 울타리 하나를 고쳐 읽어 본다).
4. 받기 — apply_suggestion(review, 닻, 제안 글)이 SourceChange면 change.edits를 원문에 얹고 change.applied의 모든 칸을 의견에 남긴다. 글이면 못 넣은
   까닭이다. 받은 의견은 그 뒤로 applied.anchor로 푼다(지운 제안이면 블록 전체로 풀린다). 제안 글은 화면의 한 줄 칸에서 온 그대로 준다 — 칸 사이 ·
   줄바꿈이 빈칸이 되어 와도 된다.
5. 받기 취소 — revert_suggestion(review, applied)가 SourceChange면 얹고, None이면 그 사이 바뀐 것이다.
6. 받기 · 받기 취소 뒤 — 같은 블록의 다른 닻(받은 의견이면 applied.anchor)은 carry_anchor(review, change, 닻)로 새 글에 옮겨 저장한다. 받은 글에 덮여
   낡았으면 covered_at이 나온다 — 그 제안의 받기를 취소한 뒤 restore_anchor(change, 닻, covered_at)에 주면 제자리로 돌아온다.
7. 저장이 문서 안 링크의 이름표를 새 번호로 바꾼 뒤(5.3.9 → 5.3.10) — 그 블록의 닻은 follow_label_numbers(바꾸기 전 블록, 뒤 블록, 닻)로 옮겨 저장한다."""

import re
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from difflib import SequenceMatcher
from itertools import accumulate, product
from typing import Literal

from app.dialect import TextEdit, apply_edits, build_draft_edit
from app.dialect.flowchart.labels import FlowLabel, clean_label_part, list_labels, write_label_changes
from app.dialect.flowchart.mermaid import probe_flowchart
from app.review.blocks import ReviewBlock, ReviewSource, TextPart, build_review_source

CONTEXT_CHARS = 32  # 고른 글 앞뒤로 남기는 글자 수(쪽마다, 적어도) — 화면이 보내는 문맥도 이만큼이다
LINE_CHARS = 1_000  # 줄(문장 · 표의 한 줄)의 처음 · 끝이 고른 글에서 이 안이면 줄 전체를 문맥에 담는다 — 표에서 어느 줄인지는 첫 칸(단계 이름)이 말해 준다
MIN_ANCHOR_EVIDENCE = 12  # 고른 글 + 맞은 문맥이 이 글자 수는 되어야 같은 글로 본다 — 내리면 "3회"가 뒤 문장의 "3회"에 붙고, 올리면 옆 글이 조금만 바뀌어도 낡음이 된다
LINE_MARGIN = 4  # 줄의 앞뒤로 더 담는 글자 수 — 줄이 어디서 갈렸는지(줄바꿈 · 마침표와 따옴표)를 문맥만 보고 다시 읽게
NO_TWIN = -1  # 닻을 만들 때 블록 안에 똑같은 글이 하나뿐이었다
LABEL_NAME_END = "\x1f"  # 흐름도 닻의 앞 문맥에서 상자 id와 문맥 사이 — 상자 글에는 나올 수 없는 글자다(읽을 때 제어 글자를 버린다). 문단 글에는 그대로 들 수 있으니 흐름도의 닻에서만 본다
HOME_GAP = 40  # 고친 글이 남긴 자리를 찾을 때 앞뒤 문맥 사이로 보는 글자 수(+ 고른 글의 두 배) — 늘리면 멀쩡한 의견이 낡고, 줄이면 긴 글로 고친 자리를 놓친다
WORD_PAIR_LIMIT = 20_000  # 제안 비교에서 두 쪽에 다 있는 낱말의 짝 수 한도 — 넘으면 바뀐 곳을 한 덩이로 본다(그 안에 표시가 있으면 못 넣는다). 보통 글은 4,000자도 만을 넘지 않고, 낱말 두셋만 되풀이한 글이 한도에서 80ms다(2026-12-22 측정) — 의견 목록이 제안마다 비교한다
_WORD_RE = re.compile(r"\w+\s*|[^\w\s]\s*|\s+")  # 먼저 이것으로 — 낱말과 그 뒤 빈칸을 함께 견준다
_TOKEN_RE = re.compile(r"\w+|\s+|[^\w\s]")  # 바뀐 덩이 안은 이것으로 — 나란히 바뀐 두 낱말 사이의 빈칸 · 표시를 건드리지 않게
_MARKUP_RE = re.compile(r"[\\`*_\[\]<&~|^]|(?<=\{)#")  # 줄 가운데서도 문법이 되는 글자 — "|" · "^"는 표 칸과 병합 표시(^^), "{#"는 블록 표지(역슬래시가 앞에만 있으면 표지로 읽힌다)
_LEADING_MARKUP_RE = re.compile(r"\A(\s*\d*)([#>+\-=:.)])")  # 줄 앞에서만 문법이 되는 글자 — 제목 · 인용 · 목록(- · 1. · 1)) · 밑줄 제목 · 상자
_BREAK_RE = re.compile(r"[\t\n]")  # 블록 글의 칸 사이 · 줄바꿈
_SENTENCE_END_RE = re.compile(r"""[.!?。…]["'”’)\]]*(?=\s)""")  # 소수점 · 조항 번호의 점은 뒤에 빈칸이 없다
_LABEL_NUMBER_RE = re.compile(r"\d+(?:\.\d+)*")
_JOINTS = frozenset(".,-−–/:_~^×")  # 뒤에 글자나 숫자가 오면 앞뒤를 한 수 · 한 이름으로 잇는다 — 2.5 · 10,000 · 2–8 · SOP-QA-001
_SIGNS = frozenset("-−–+±~<>≤≥=≈")  # 수 바로 앞에 붙어 다른 값을 만든다

AnchorState = Literal["ok", "stale", "general"]
StaleReason = Literal["block_missing", "text_changed"]
# markup — 바꿀 글 사이에 표시(** · 링크 · 아이콘)나 칸 경계가 있거나, 넣으면 그 글 말고도 달라진다. too_long — 원문의 글자 수 한도를 넘는다(부르는 쪽이 본다)
ApplyFailure = Literal["stale", "markup", "too_long"]
Target = tuple[int, int, str]  # 블록 글 [시작, 끝)을 이 글로


@dataclass(frozen=True)
class Anchor:
    """저장하는 닻. 표지가 없으면 문서 전체 의견, 고른 글이 비면 블록 전체."""

    block_id: str | None = None
    quote: str = ""
    prefix: str = ""  # 고른 글 바로 앞 글 — 그 줄 전체와 적어도 CONTEXT_CHARS자, 블록 처음이 더 가까우면 거기까지. 흐름도면 그 앞에 상자 id
    suffix: str = ""
    start: int = 0  # 블록 글(흐름도면 그 상자의 글) 안 처음 자리
    twin_context: int = NO_TWIN  # 만들 때 블록 안의 똑같은 다른 글이(화살표 글이면 같은 상자에서 나가는 똑같은 글도) 이 문맥과 가장 많이 맞던 글자 수 — 다시 찾은 글은 이보다 더 맞아야 한다
    block_length: int = 0  # 만들 때 블록 글(흐름도면 그 상자의 글)의 글자 수 — 문맥까지 똑같은 글이 이어진 곳(같은 줄이 열 개인 표)에서는 이것이 그대로일 때만 제자리로 본다

    @property
    def has_block_head(self) -> bool:
        """앞 문맥이 블록 처음까지인지."""
        return len(self.prefix) == self.start

    @property
    def has_block_tail(self) -> bool:
        return self.start + len(self.quote) + len(self.suffix) == self.block_length

    @property
    def is_pinned(self) -> bool:
        """문맥까지 똑같은 글이 또 있거나 받은 제안에 덮였다 — 블록이 그대로일 때 말고는 제자리를 알 수 없다."""
        return self.twin_context >= len(self.prefix) + len(self.suffix)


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

    anchor: Anchor  # 넣은 글의 닻 — 지운 제안이면 고른 글이 비고 앞뒤 문맥만 있다. 그리지 못한 흐름도에서 받았으면 울타리 글의 것이다
    replaced: str  # 빠진 화면 글 — 고른 글, 지운 제안이면 함께 지운 빈칸까지
    source_before: str  # 그 글(닿은 표시까지)의 원문 — 바꾸기 전과 뒤
    source_after: str
    is_draft: bool = False  # 받을 때 확인 안 한 AI 초안이었다 — 받은 뒤에 확인했어도, 받기를 취소하면 돌아오는 글은 아무도 확인하지 않은 AI의 처음 글이다


@dataclass(frozen=True)
class SourceChange:
    """다시 해석해 확인을 마친 원문 고침."""

    edits: tuple[TextEdit, ...]  # 고치기 전 원문 기준
    review: ReviewSource  # 고친 뒤 원문(review.parsed.source) — 다른 닻을 바로 풀 수 있다
    block: ReviewBlock  # 고친 뒤의 그 블록 — target과 같은 글로 본 것이다(그리지 못한 흐름도를 고쳤으면 그림이 됐어도 울타리 글)
    source_range: tuple[int, int]  # 고친 뒤 원문에서 바뀐 글(닿은 표시까지)의 범위
    target: Target  # 고치기 전 블록 글의 어디가 무슨 글이 됐는지
    changes: tuple[Target, ...]  # 그 가운데 바뀐 낱말만 — 사이의 글은 그대로 남았다. 받기 취소는 받을 때의 비교를 뒤집은 것이라 옮긴 닻이 그대로 돌아온다
    applied: AppliedSuggestion | None = None  # 받기일 때만


@dataclass(frozen=True)
class CarriedAnchor:
    """바뀐 글로 옮긴 닻."""

    anchor: Anchor
    covered_at: int | None = None  # 바뀐 글에 덮여 낡았을 때만 — 바뀐 글의 시작에서 고른 글까지의 글자 수(앞에 걸쳤으면 음수)


def capture_selection(block: ReviewBlock, selected: Anchor) -> Anchor | None:
    """화면에서 고른 글(selected)을 저장할 닻으로 — 문맥 길이 · twin_context · block_length를 서버가 다시 센다. 화면이 보던 글은 지금 원문보다 낡았을 수 있고
    거기 똑같은 다른 글이 있었는지는 알 수 없으므로, 보낸 문맥이 다 맞는 곳만 받는다(여럿이면 처음 자리에 가까운 곳 — 흐름도는 "확인 · 기록"이 되풀이되니 바로 그
    자리만). 상자 둘에 걸친 글은 받지 않는다. 못 찾으면 None — 다시 고르면 된다."""
    text, length = block.text, len(selected.quote)
    starts = [at for at in _iter_occurrences(text, selected.quote) if _has_sent_context(text, at, selected) and block.find_part(at, at + length) is not None]
    if not starts or (block.labels and len(starts) > 1 and selected.start not in starts):
        return None
    start = min(starts, key=lambda at: abs(at - selected.start))
    return build_anchor(block, start, start + length)


def build_anchor(block: ReviewBlock, start: int, end: int) -> Anchor:
    """블록 글 [start, end)의 닻 — 앞뒤 문맥(그 줄 전체와 적어도 CONTEXT_CHARS자)과, 똑같은 다른 글이 그 문맥과 얼마나 비슷한지를 지금 글에서 센다. 흐름도면 그 상자의
    글에서 — 상자 둘에 걸친 자리는 줄 수 없다."""
    part = block.find_part(start, end)
    if part is None:
        raise ValueError(f"[{start}, {end}) of block {block.id} crosses flowchart labels")
    text, start, end = block.text[part.start : part.end], start - part.start, end - part.start
    low, high = _find_line(text, start, end) or (start, end)
    prefix = text[max(0, min(start - CONTEXT_CHARS, low - LINE_MARGIN)) : start]
    suffix = text[end : max(end + CONTEXT_CHARS, high + LINE_MARGIN)]
    anchor = Anchor(block.id, text[start:end], prefix, suffix, start, block_length=len(text))
    twins = [sum(_match_context(text, at, anchor)) for at in _iter_occurrences(text, anchor.quote) if at != start]
    if part.label is not None and any(block.text[other.start : other.end] == text for other in _list_arrows_from(block, part.label.source) if other is not part):
        twins.append(len(prefix) + len(suffix))
    name = "" if part.name is None else part.name + LABEL_NAME_END
    return replace(anchor, prefix=name + prefix, twin_context=max(twins, default=NO_TWIN))


def find_anchor(text: str, anchor: Anchor) -> tuple[int, int] | None:
    """블록 글에서 고른 글의 지금 자리 — 고른 글이 빈 닻이면 글을 지운 자리. 애매하면 None: 의견이 다른 글에 붙어 보이는 것보다 낡음이 낫다.
    1. 블록이 그대로면 그 자리. 2. 글자가 붙거나 떨어져 다른 수 · 낱말이 된 곳은 뺀다. 3. 고른 글이 든 줄(문장 · 표의 한 줄)이 그대로인 곳이 하나면 거기.
    4. 줄도 바뀌었으면 문맥이 가장 많이 맞는 곳 — 같은 글이라 볼 근거가 있고, 처음 자리로 보이는 곳이 따로 없을 때만."""
    length = len(anchor.quote)
    if _is_unchanged(text, anchor):
        return anchor.start, anchor.start + length
    if anchor.is_pinned:
        return None
    if not length:
        return _find_junction(text, anchor)
    attached = _read_attached(anchor.quote, anchor.prefix, anchor.suffix)
    spots = [at for at in _iter_occurrences(text, anchor.quote) if _read_attached_at(text, at, at + length) == attached]
    start = _pick_same_line(text, anchor, spots)
    if start is None:
        start = _pick_by_context(text, anchor, spots)
    return None if start is None else (start, start + length)


def _find_in_block(block: ReviewBlock, anchor: Anchor) -> tuple[int, int] | None:
    """블록 글에서 닻의 지금 자리 — 흐름도면 닻이 적어 둔 상자의 글에서만. 그림이 됐거나 글이 된 흐름도(그리지 못하게 고침)의 옛 닻은 없는 이름이라 낡음이다."""
    name, own = None, anchor
    if block.kind == "flowchart" and LABEL_NAME_END in anchor.prefix:
        name, _, prefix = anchor.prefix.rpartition(LABEL_NAME_END)
        own = replace(anchor, prefix=prefix)
    part = block.find_named_part(name) or _find_moved_arrow(block, name, own)
    found = find_anchor(block.text[part.start : part.end], own) if part is not None else None
    return (part.start + found[0], part.start + found[1]) if part is not None and found is not None else None


def _find_moved_arrow(block: ReviewBlock, name: str | None, anchor: Anchor) -> TextPart | None:
    """이름이 사라진 화살표의 글 — 화살표에 상자를 끼우거나 끝을 다른 상자로 옮기면 글은 나가는 상자 곁에 그대로 있다. 같은 상자에서 나가는 똑같은 글이 닻을 만들 때도
    지금도 하나뿐일 때만 그것이다."""
    source, arrow, _ = (name or "").partition(">")
    if not arrow or anchor.is_pinned:
        return None
    same = [part for part in _list_arrows_from(block, source) if _is_unchanged(block.text[part.start : part.end], anchor)]
    return same[0] if len(same) == 1 else None


def _list_arrows_from(block: ReviewBlock, source: str | None) -> list[TextPart]:
    """그 상자에서 나가는 화살표의 글들."""
    return [part for part in block.parts if source is not None and part.label is not None and part.label.source == source]


def resolve_anchor(review: ReviewSource, anchor: Anchor) -> ResolvedAnchor:
    if anchor.block_id is None:
        return ResolvedAnchor("general")
    block = review.get_block(anchor.block_id)
    if block is None:
        return ResolvedAnchor("stale", "block_missing")
    if not anchor.quote:
        return ResolvedAnchor("ok", None, block, None, block.find_source_range(0, len(block.text)))
    found = _find_in_block(block, anchor)
    if found is None:
        return ResolvedAnchor("stale", "text_changed", block)
    return ResolvedAnchor("ok", None, block, found, block.find_source_range(*found))


def build_suggestion_edits(resolved: ResolvedAnchor, suggestion: str) -> list[TextEdit] | None:
    """제안 글로 바꾸는 고침 — 바뀐 낱말만 고쳐 굵게 · 링크 · 아이콘을 지킨다. 하나라도 원문에 옮기지 못하면 None. 넣어 보지는 않으므로 실제로 받을
    때는 apply_suggestion이 확인한다."""
    if resolved.block is None or resolved.text_range is None:
        return None
    start, end, text = target = _fit_to_edges(resolved.block, *resolved.text_range, suggestion)
    return _build_edits(resolved.block, target, _find_changes(resolved.block.text[start:end], text, at=start))


def apply_suggestion(review: ReviewSource, anchor: Anchor, suggestion: str) -> SourceChange | ApplyFailure:
    """제안을 원문에 넣는다 — 다시 해석해 그 블록의 고른 글만 제안 글이 되고 문서의 나머지가 서식까지 그대로일 때만. 제안에 든 글자가 마크다운으로 읽히면
    이스케이프해, 굵게 · 링크의 끝에 붙인 글이 그 표시를 깨면 표시 밖에 넣어 본다."""
    resolved = resolve_anchor(review, anchor)
    block = resolved.block
    if resolved.state != "ok" or block is None:
        return "stale"
    if resolved.text_range is None:
        return "markup"
    start, end, text = target = _fit_to_edges(block, *resolved.text_range, suggestion)
    changes = _find_changes(block.text[start:end], text, at=start)
    tried: list[list[TextEdit]] = []
    for is_outside, is_escaped in product((False, True), repeat=2):
        edits = _build_edits(block, target, changes, is_escaped=is_escaped, is_outside=is_outside)
        if edits is None or edits in tried:
            continue
        tried.append(edits)
        change = _check_edits(review, block, edits, target, changes)
        applied = _record_applied(review, block, change) if change is not None and not _has_new_marks(block, change) else None
        if change is not None and applied is not None:
            return replace(change, applied=applied)
    return "markup"


def can_revert(review: ReviewSource, applied: AppliedSuggestion) -> bool:
    """받은 글이 그 자리에 그대로 있는지 — 다시 해석하지 않아 목록이 받은 의견마다 부른다. 옆 글이 지워져 되돌린 글의 끝 빈칸이 사라지는 것 같은 드문 때는
    revert_suggestion이 거절한다."""
    return _find_applied(review, applied) is not None


def revert_suggestion(review: ReviewSource, applied: AppliedSuggestion) -> SourceChange | None:
    """받기 취소 — 넣은 글이 그 자리에 있고 그 원문이 받을 때와 글자까지 같을 때만, 바꾸기 전 원문으로 되돌린다. 초안이던 블록이면 표시까지."""
    found = _find_applied(review, applied)
    if found is None:
        return None
    block, (start, end), spot, applied = found
    skipped, before, after = _trim_common(applied.source_after, applied.source_before)
    at = spot[0] + skipped
    edits = [TextEdit(at, at + len(before), after)] if before or after else []
    if applied.is_draft and not block.is_draft:
        edits.append(build_draft_edit(review.parsed, next(ref for ref in review.parsed.blocks if ref.id == block.id)))
        edits.sort(key=lambda edit: edit.start)  # 표 · 울타리의 표지는 글보다 앞에 있다
    changes = _invert_changes(_find_changes(applied.replaced, applied.anchor.quote, at=0), applied.replaced, start)
    return _check_edits(review, block, edits, (start, end, applied.replaced), changes)


def carry_anchor(review: ReviewSource, change: SourceChange, anchor: Anchor, *, deleted: str = "") -> CarriedAnchor:
    """받기 · 받기 취소로 글이 바뀐 블록에 달린 다른 닻을 바뀐 글에서 다시 만든다(review는 고치기 전 원문). 어디가 바뀌었는지는 이때만 안다 — 두면 문맥으로
    다시 찾아야 하는데 짧은 글이나 똑같은 줄이 이어진 표에서는 근거가 모자라 낡아 버린다. 바뀐 글에 덮였으면 고치기 전 자리로 못 박아 낡게 둔다 — 그냥 두면
    다른 곳의 똑같은 글에 붙는다. 지금 못 찾는 닻은 그대로 둔다. deleted는 글을 지운 자리의 닻일 때 그 지운 글이다."""
    before, after = review.get_block(anchor.block_id) if anchor.block_id is not None else None, change.block
    if before is not None and after.is_literal:  # 울타리 글로 본 흐름도 — 바뀐 자리와 같은 글에서 찾는다
        before = before.undrawn
    found = _find_in_block(before, anchor) if before is not None and before.id == after.id else None
    if before is None or found is None:
        return CarriedAnchor(anchor)
    moved = _move_range(before, change, *found)
    if moved is not None and _read_attached_at(after.text, *moved, deleted) == _read_attached_at(before.text, *found, deleted):
        return CarriedAnchor(build_anchor(after, *moved))
    fresh = build_anchor(before, *found)
    return CarriedAnchor(replace(fresh, twin_context=len(fresh.prefix) + len(fresh.suffix)), found[0] - change.target[0])


def restore_anchor(change: SourceChange, anchor: Anchor, covered_at: int, *, deleted: str = "") -> Anchor:
    """받기를 취소한 글에서, 그 제안에 덮였던 닻(carry_anchor의 covered_at)을 제자리로 — 그 사이 고른 글이나 거기 이어진 글자가 달라졌으면 낡은 채로 둔다."""
    block, start = change.block, change.target[0] + covered_at
    end = start + len(anchor.quote)
    if start < 0 or block.text[start:end] != anchor.quote or block.find_part(start, end) is None:
        return anchor
    is_same = _read_attached_at(block.text, start, end, deleted) == _read_attached(anchor.quote or deleted, anchor.prefix, anchor.suffix)
    return build_anchor(block, start, end) if is_same else anchor


def follow_label_numbers(before: ReviewBlock, after: ReviewBlock, anchor: Anchor) -> Anchor:
    """링크 이름표의 번호만 바뀐 블록에서 닻을 새 글로 다시 만든다 — 어디가 바뀌었는지는 이때만 안다. 두면 문맥으로 다시 찾아야 해서 "3회"처럼 짧은 글은 옆의 번호가 한 글자
    늘었을 뿐인데 낡는다. 번호를 고른 의견은 그 링크를 두고 한 말이라 새 번호를 따라간다. 지금도 못 찾는 닻은 그대로 둔다."""
    changes = _find_number_changes(before.text, after.text)
    found = _find_in_block(before, anchor) if changes else None
    if found is None:
        return anchor
    start, end = _shift_edge(changes, found[0], is_end=False), _shift_edge(changes, found[1], is_end=True)
    return build_anchor(after, start, end) if after.find_part(start, end) is not None else anchor


def follow_suggestion_numbers(suggestion: str, old_quote: str, new_quote: str) -> str:
    """고른 글의 번호가 바뀌었을 때(follow_label_numbers) 제안 글에 그대로 옮겨 적은 그 번호도 함께 — 두면 검토자가 옛 번호로 고치자는 것으로 보인다."""
    for low, high, number in _find_number_changes(old_quote, new_quote):
        suggestion = re.sub(rf"(?<![\d.]){re.escape(old_quote[low:high])}(?!\.?\d)", number, suggestion, count=1)
    return suggestion


def _find_number_changes(old: str, new: str) -> list[Target]:
    """두 글에서 다른 번호들 — 번호 말고 다른 데가 있으면 빈 목록(이름표를 따라 바꾼 것이 아니다)."""
    olds, news = list(_LABEL_NUMBER_RE.finditer(old)), _LABEL_NUMBER_RE.findall(new)
    if _LABEL_NUMBER_RE.split(old) != _LABEL_NUMBER_RE.split(new):
        return []
    return [(found.start(), found.end(), number) for found, number in zip(olds, news, strict=True) if found.group() != number]


def _shift_edge(changes: Sequence[Target], at: int, *, is_end: bool) -> int:
    shift = 0
    for low, high, new in changes:
        if low < at < high:  # 번호의 일부만 골랐다 — 번호째로 넓힌다
            at = high if is_end else low
        if high <= at:
            shift += len(new) - (high - low)
    return at + shift


def is_same_suggestion(quote: str, suggestion: str) -> bool:
    """고른 글과 다름없는 제안인지 — 한 줄 칸에서 쓴 제안은 칸 사이 · 줄바꿈이 빈칸으로 온다."""
    return suggestion in (quote, _BREAK_RE.sub(" ", quote))


def _is_unchanged(text: str, anchor: Anchor) -> bool:
    """블록 글의 길이와 그 자리 · 문맥이 닻을 만들 때 그대로인지."""
    return len(text) == anchor.block_length and text.startswith(anchor.quote, anchor.start) and _has_whole_context(text, anchor.start, anchor)


def _has_whole_context(text: str, start: int, anchor: Anchor) -> bool:
    """닻의 문맥이 다 맞는지 — 블록의 처음 · 끝까지였던 문맥은 지금도 거기여야 한다."""
    end = start + len(anchor.quote)
    is_at_edges = (start == len(anchor.prefix) or not anchor.has_block_head) and (end + len(anchor.suffix) == len(text) or not anchor.has_block_tail)
    return is_at_edges and text.endswith(anchor.prefix, 0, start) and text.startswith(anchor.suffix, end)


def _read_attached_at(text: str, start: int, end: int, deleted: str = "") -> tuple[str, str]:
    return _read_attached(text[start:end] or deleted, text[max(0, start - CONTEXT_CHARS) : start], text[end : end + CONTEXT_CHARS])


def _read_attached(quote: str, before: str, after: str) -> tuple[str, str]:
    """고른 글의 양 끝에 빈칸 없이 붙어 한 수 · 한 낱말을 이루는 글 — "0.5"의 "5"면 "0.", "30분"의 "30"이면 "분". 이것이 달라졌으면 글자는 같아도 다른
    값 · 다른 말이다(5분 → 25분, 승인 → 미승인). 고른 글이 비면(글을 지운 자리) 되돌릴 글과 이어질 수 · 영문이다."""
    head, tail = quote[:1], quote[-1:]
    return _read_run(head, before[: -CONTEXT_CHARS - 1 : -1], is_before=True), _read_run(tail, after[:CONTEXT_CHARS], is_before=False)


def _read_run(edge: str, outside: str, *, is_before: bool) -> str:
    """고른 글의 끝 글자(edge)에서 바깥으로 이어지는 글 — outside는 바깥으로 가는 차례라 앞쪽이면 거꾸로다."""
    if edge and not edge.isalnum():
        return ""
    is_hangul_apart = not edge or not (is_before or edge.isdigit())  # 낱말 뒤에 붙은 한글은 조사지만, 수 뒤의 한글은 단위고 낱말 앞의 한글은 다른 말을 만든다
    size = 0
    for index, char in enumerate(outside):
        if char.isalnum():
            if is_hangul_apart and "가" <= char <= "힣":
                break
            size = index + 1
        elif is_before and size == index and char in _SIGNS and not edge.isalpha():
            size = index + 1
        elif char not in _JOINTS:
            break
    return outside[:size]


def _find_line(text: str, start: int, end: int) -> tuple[int, int] | None:
    """[start, end)가 든 줄 — 표의 한 줄이나 문장 하나. 처음이나 끝이 LINE_CHARS보다 멀면 None."""
    floor, ceiling = max(0, start - LINE_CHARS), min(len(text), end + LINE_CHARS)
    low, high = text.rfind("\n", floor, start) + 1, text.find("\n", end, ceiling)
    has_head, has_tail = low > 0 or floor == 0, high >= 0 or ceiling == len(text)
    low, high = max(low, floor), high if high >= 0 else ceiling
    if "\t" not in text[low:high]:  # 표의 줄이면 칸 안의 문장으로 더 가르지 않는다 — 자리는 줄이 말해 준다
        closed = [found.end() for found in _SENTENCE_END_RE.finditer(text, low, start)]
        if closed:
            low, has_head = start - len(text[closed[-1] : start].lstrip()), True
        closing = next((found.end() for found in _SENTENCE_END_RE.finditer(text, max(start, end - LINE_MARGIN), high) if found.end() >= end), None)
        if closing is not None:
            high, has_tail = closing, True
    return (low, high) if has_head and has_tail else None


def _read_own_line(anchor: Anchor) -> tuple[str, str] | None:
    """닻의 문맥에 담긴 그 줄의 (앞, 뒤) — 줄이 문맥보다 길면 None."""
    context, start = anchor.prefix + anchor.quote + anchor.suffix, len(anchor.prefix)
    end = start + len(anchor.quote)
    line = _find_line(context, start, end)
    if line is None or (line[0] == 0 and not anchor.has_block_head) or (line[1] == len(context) and not anchor.has_block_tail):
        return None
    return context[line[0] : start], context[end : line[1]]


def _pick_same_line(text: str, anchor: Anchor, spots: Sequence[int]) -> int | None:
    """고른 글이 든 줄이 글자까지 그대로인 곳 — 하나뿐일 때만. 만들 때도 똑같은 줄이 또 있었거나(어느 줄이 남았는지 모른다), 고른 글만 다른 줄이 지금 있으면
    (그 줄이 고쳐진 처음 자리일 수 있다) None."""
    own = _read_own_line(anchor)
    if own is None or anchor.twin_context >= len(own[0]) + len(own[1]):
        return None
    before, after = own
    has_name = sum(map(str.isalnum, before + after)) >= 2  # 고른 글 말고도 줄을 알아볼 글이 있는지
    if not has_name and len(anchor.quote) < MIN_ANCHOR_EVIDENCE:
        return None
    length = len(anchor.quote)
    same = [
        at
        for at in spots
        if text.endswith(before, 0, at) and text.startswith(after, at + length) and _find_line(text, at, at + length) == (at - len(before), at + length + len(after))
    ]
    return same[0] if len(same) == 1 and not (has_name and _has_edited_line(text, anchor.quote, before, after)) else None


def _has_edited_line(text: str, quote: str, before: str, after: str) -> bool:
    """앞뒤가 똑같고 고른 글만 다른 줄이 있는지."""
    gap = HOME_GAP + 2 * len(quote)
    for at in _iter_occurrences(text, before or after):
        inside = at + len(before)  # 앞이 비었으면 고른 글이 줄의 처음이라 뒤(after)가 시작하는 자리다
        line = _find_line(text, inside, inside)
        if line is None:
            continue
        low, high = line[0] + len(before), line[1] - len(after)
        if low <= high <= low + gap and text[line[0] : low] == before and text[high : line[1]] == after and text[low:high] != quote:
            return True
    return False


def _pick_by_context(text: str, anchor: Anchor, spots: Sequence[int]) -> int | None:
    """문맥이 가장 많이 맞는 곳 — 똑같이 맞는 곳이 둘이면 None. 만들 때 이미 똑같은 글이 또 있었으면(표의 같은 칸 · 되풀이한 문장) 그 쌍둥이보다 문맥이 더
    맞아야 한다. 근거는 셋 가운데 하나 — 고른 글 + 맞은 문맥이 MIN_ANCHOR_EVIDENCE자, 닻의 문맥이 다 맞음, 만들 때도 지금도 하나뿐이고 한쪽 문맥이 끝까지
    맞음."""
    scores = [sum(_match_context(text, at, anchor)) for at in spots]
    matched = max(scores, default=NO_TWIN)
    if matched <= anchor.twin_context or scores.count(matched) > 1:
        return None
    start = spots[scores.index(matched)]
    end, is_only = start + len(anchor.quote), anchor.twin_context == NO_TWIN and text.count(anchor.quote) == 1
    has_evidence = (
        len(anchor.quote) + matched >= MIN_ANCHOR_EVIDENCE
        or _has_whole_context(text, start, anchor)
        or (is_only and (start in _iter_home_starts(text, anchor) or end in _iter_home_ends(text, anchor)))
    )
    return start if has_evidence and not _has_other_home(text, anchor, start) else None


def _has_other_home(text: str, anchor: Anchor, start: int) -> bool:
    """처음 자리로 보이는 곳이 따로 있는지 — 한쪽 문맥이 통째로 맞고 그 가까이에서 반대쪽 문맥이 이어지는 곳. 거기서 고른 글이 고쳐졌고 start는 나중에 생긴
    똑같은 글일 수 있다(칸을 고치고 그 줄을 베껴 더한 표). start까지 이어지더라도 사이에 줄 끝이 끼면 다른 곳이다."""
    end, gap = start + len(anchor.quote), HOME_GAP + 2 * len(anchor.quote)
    head = anchor.suffix[:1] if _BREAK_RE.match(anchor.suffix) else anchor.suffix[:4]
    tail = anchor.prefix[-1:] if _BREAK_RE.match(anchor.prefix[-1:]) else anchor.prefix[-4:]
    for low in _iter_home_starts(text, anchor):
        high = text.find(head or "\n", low, low + gap + len(head))
        if high < 0 and not head and len(text) - low <= gap:
            high = len(text)
        if low != start and high >= 0 and (not low < start <= high or _has_line_end(text, low, start)):
            return True
    for high in _iter_home_ends(text, anchor):
        low = text.rfind(tail or "\n", max(0, high - gap - len(tail)), high)
        low = low + len(tail or "\n") if low >= 0 else 0 if not tail and high <= gap else -1
        if high != end and low >= 0 and (not low <= start < high or _has_line_end(text, end, high)):
            return True
    return False


def _has_line_end(text: str, start: int, end: int) -> bool:
    return "\n" in text[start:end] or _SENTENCE_END_RE.search(text, start, end) is not None


def _iter_home_starts(text: str, anchor: Anchor) -> Iterator[int]:
    """앞 문맥이 통째로(CONTEXT_CHARS자나 블록 처음부터) 맞는 곳의 끝 — 고른 글이 시작하던 자리."""
    prefix = anchor.prefix[-CONTEXT_CHARS:]
    if len(prefix) == anchor.start:
        yield from [len(prefix)] if text.startswith(prefix) else []
    else:
        yield from (at + len(prefix) for at in _iter_occurrences(text, prefix))


def _iter_home_ends(text: str, anchor: Anchor) -> Iterator[int]:
    """뒤 문맥이 통째로 맞는 곳의 시작 — 고른 글이 끝나던 자리."""
    suffix = anchor.suffix[:CONTEXT_CHARS]
    if anchor.has_block_tail and suffix == anchor.suffix:
        yield from [len(text) - len(suffix)] if text.endswith(suffix) else []
    else:
        yield from _iter_occurrences(text, suffix)


def _has_sent_context(text: str, start: int, selected: Anchor) -> bool:
    """화면이 보낸 문맥이 다 맞는지 — 화면은 UTF-16으로 32를 세어 이모지가 들면 글자 수가 절반까지 준다. 그보다 짧으면 블록 처음 · 끝이어야 한다."""
    end, enough = start + len(selected.quote), CONTEXT_CHARS // 2
    has_before = text.endswith(selected.prefix, 0, start) and (len(selected.prefix) >= enough or len(selected.prefix) == start)
    return has_before and text.startswith(selected.suffix, end) and (len(selected.suffix) >= enough or len(selected.suffix) == len(text) - end)


def _match_context(text: str, start: int, anchor: Anchor) -> tuple[int, int]:
    """start에 있는 고른 글의 바로 앞에서 거꾸로, 바로 뒤에서 이어 닻의 문맥과 맞는 글자 수."""
    end = start + len(anchor.quote)
    before = _count_common(anchor.prefix[::-1], text[max(0, start - len(anchor.prefix)) : start][::-1])
    return before, _count_common(anchor.suffix, text[end : end + len(anchor.suffix)])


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


def _find_applied(review: ReviewSource, applied: AppliedSuggestion) -> tuple[ReviewBlock, tuple[int, int], tuple[int, int], AppliedSuggestion] | None:
    """받은 글의 (블록, 블록 글 범위, 원문 범위, 지금 원문에 맞춘 받은 제안) — 원문이 받을 때와 글자까지 같을 때만(표의 폭은 글이 아니다 — _follow_delimiter). 그리지 못한 흐름도에서
    받았으면 그 뒤로 그림이 됐어도 울타리 글에서 찾는다."""
    block = review.get_block(applied.anchor.block_id) if applied.anchor.block_id is not None else None
    if block is not None and LABEL_NAME_END not in applied.anchor.prefix:
        block = block.undrawn
    found = _find_in_block(block, applied.anchor) if block is not None else None
    spot = block.find_enclosing_range(*found) if block is not None and found is not None else None
    if block is None or found is None or spot is None:
        return None
    applied = _follow_delimiter(applied, block, spot)
    return (block, found, spot, applied) if block.source[slice(*spot)] == applied.source_after else None


def _follow_delimiter(applied: AppliedSuggestion, block: ReviewBlock, spot: tuple[int, int]) -> AppliedSuggestion:
    """머리 줄과 몸 줄에 걸친 글을 받았으면 원문 조각에 그 사이의 구분 줄(폭 · 맞춤)도 들었다 — 그 뒤에 폭을 고친 것은 글이 바뀐 것이 아니니 지금의 구분 줄로 맞춘다."""
    current = block.source[slice(*spot)].split("\n")
    if block.kind != "table" or len(current) < 3 or block.source.count("\n", 0, spot[0]) != block.line:
        return applied

    def follow(piece: str) -> str:
        lines = piece.split("\n")
        return "\n".join([lines[0], current[1], *lines[2:]]) if len(lines) == len(current) else piece

    return replace(applied, source_before=follow(applied.source_before), source_after=follow(applied.source_after))


def _move_range(block: ReviewBlock, change: SourceChange, start: int, end: int) -> tuple[int, int] | None:
    """바뀐 블록 글에서의 자리 — 바뀐 낱말과 겹치면 None. 바뀐 글 안에 든 글은 그대로 남은 덩이가 고른 글 밖으로도 이어져야 같은 글이다: 문장을 통째로 고쳐
    쓴 제안의 비교는 뜻이 다른 "3회"끼리도 짝짓는다."""
    before = [item for item in change.changes if item[1] <= start]
    after = [item for item in change.changes if item[0] >= end]
    if len(before) + len(after) != len(change.changes):  # 겹쳤거나(어느 쪽도 아니다), 글을 지운 바로 그 자리에 새 글이 들어왔다(둘 다다)
        return None
    if start == end and any(not new and start in (low, high) for low, high, new in change.changes):  # 지운 자리 둘이 맞닿았다 — 하나를 되돌릴 때 어느 쪽인지 모른다
        return None
    low, high, _ = change.target
    part = block.find_part(start, end)
    if part is not None and (low <= start < end <= high or low < start == end < high):
        kept = block.text[before[-1][1] if before else part.start : after[0][0] if after else part.end]
        has_evidence = len(kept) >= MIN_ANCHOR_EVIDENCE if before and after else kept.strip() != block.text[start:end].strip()
        if not has_evidence:
            return None
    shift = sum(len(new) - (high - low) for low, high, new in before)
    return start + shift, end + shift


def _find_junction(text: str, anchor: Anchor) -> tuple[int, int] | None:
    """글을 지운 자리 — 앞뒤 문맥이 그대로 맞닿은 곳이 하나뿐일 때만. 없는 글은 문맥 말고 근거가 없다."""
    prefix, suffix = anchor.prefix[-CONTEXT_CHARS:], anchor.suffix[:CONTEXT_CHARS]
    near = replace(anchor, prefix=prefix, suffix=suffix)
    spots = [at + len(prefix) for at in _iter_occurrences(text, prefix + suffix) if _has_whole_context(text, at + len(prefix), near)]
    return (spots[0], spots[0]) if len(spots) == 1 else None


def _fit_to_edges(block: ReviewBlock, start: int, end: int, suggestion: str) -> Target:
    """문단 · 칸 · 줄의 처음과 끝에 닿은 빈칸은 마크다운이 버려 화면에 없다 — 제안에 딸려 온 그런 빈칸은 떼고, 글을 지울 때는 그 때문에 끝에 남거나
    둘로 겹칠 빈칸도 함께 지운다. 그래야 넣은 뒤의 글이 바란 글과 글자까지 같다."""
    text = block.text
    suggestion = _restore_breaks(text[start:end], suggestion)
    if block.is_literal:
        return start, end, suggestion
    spaces: str | None = " \t\n"
    if block.labels:
        suggestion, spaces = clean_label_part(suggestion), None  # 상자 글은 줄 끝의 어떤 빈칸(전각 · 줄바꿈 없는 빈칸)도 읽을 때 버린다
    is_first, is_last = block.is_line_start(start), block.is_line_end(end)
    suggestion = suggestion.lstrip(spaces) if is_first else suggestion
    suggestion = suggestion.rstrip(spaces) if is_last else suggestion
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
    for low, high, text in _find_changes(_BREAK_RE.sub(" ", old), new, at=0):
        parts += (old[at:low], text)
        at = high
    return "".join(parts) + old[at:]


def _build_edits(
    block: ReviewBlock, target: Target, changes: Sequence[Target], *, is_escaped: bool = False, is_outside: bool = False
) -> list[TextEdit] | None:
    """바뀐 곳마다 원문 고침 하나 — 원문에 옮길 수 없는 곳이 하나라도 있으면 None. is_outside면 끼워 넣는 글을 닿은 표시(굵게 · 링크)의 반대쪽에 둔다."""
    if block.labels:  # 바뀐 낱말만, 그대로 둔 옆 글자까지 달리 적어야 하면 고른 글을 통째로
        options = [[target]] if is_escaped else [changes, [target]]
        return next((edits for option in options if (edits := _build_label_edits(block, target, option)) is not None), None)
    start, end, text = target
    if is_escaped and len(changes) > 1:
        low, high = changes[0][0], changes[-1][1]
        if block.find_edit_range(low, high) is not None:
            # 사이에 남긴 글자도 새 글자와 함께 문법이 된다("칭량." → "1. 항목"의 ".") — 표시가 끼지 않았으면 한 덩이로 바꿔 함께 이스케이프한다
            changes = [(low, high, text[low - start : len(text) - (end - high)])]
    edits: list[TextEdit] = []
    for low, high, new in changes:
        spot = block.find_edit_range(low, high, is_opening=(low == start) != is_outside)
        if spot is None or ("\n" in new and block.kind != "table"):  # 새 줄바꿈을 글로 적을 길은 표 칸의 <br>뿐이다
            return None
        written = _escape_markdown(new) if is_escaped else new
        edits.append(TextEdit(*spot, written.replace("\n", "<br>")))
    return edits


def _build_label_edits(block: ReviewBlock, target: Target, changes: Sequence[Target]) -> list[TextEdit] | None:
    """흐름도 글의 고침 — 바뀐 곳마다 Mermaid가 읽을 꼴로 적고(write_label_changes), 고친 울타리를 읽어 그 글만 달라질 때만. 글만 고칠 길이 없으면 None이다: 글을 적지 않은
    상자(id가 곧 글이다) · 여러 화살표가 나눠 쓰는 글(A & B -->|글| C) · 다 지운 화살표 글(그림에서 줄이 사라진다) · 따옴표 없이 적은 글에 넣는 괄호나 맨 앞의 "/"."""
    start, end, text = target
    part = block.find_part(start, end)
    spot = block.find_enclosing_range(part.start, part.end) if part is not None else None
    if part is None or part.label is None or spot is None:
        return None
    places = [block.find_edit_range(low, high) for low, high, _ in changes]
    pieces = write_label_changes(part.label.text, [(low - part.start, high - part.start, new) for low, high, new in changes])
    if pieces is None or None in places:
        return None
    edits = [TextEdit(*place, piece) for place, piece in zip(places, pieces, strict=True) if place is not None]
    raw = apply_edits(block.source[slice(*spot)], [TextEdit(edit.start - spot[0], edit.end - spot[0], edit.text) for edit in edits])
    changed = block.text[part.start : start] + text + block.text[end : part.end]
    return edits if _is_only_text_changed(block, part.label, raw, changed) else None


def _is_only_text_changed(block: ReviewBlock, label: FlowLabel, raw: str, changed: str) -> bool:
    """흐름도의 글 하나를 raw로 적으면 그 글만 changed가 되는지 — 진짜 Mermaid가 다르게 읽을 곳이 새로 생겨도 안 된다."""
    if label.span is None or not label.is_written:
        return False
    start, end = label.span
    chart, misread_count = probe_flowchart(block.fence_text[:start] + raw + block.fence_text[end:])
    expected = [(other.name, changed if other is label else other.text) for other in block.labels]
    return chart is not None and [(other.name, other.text) for other in list_labels(chart)] == expected and misread_count <= block.misread_count


def _find_changes(old: str, new: str, *, at: int) -> tuple[Target, ...]:
    """바뀐 곳만 — 낱말로 비교하고, 바뀐 덩이 안을 더 잘게 다시 비교한다. 자리는 old가 at에서 시작하는 글의 것."""
    return tuple(
        (at + start + low, at + start + high, text)
        for start, end, replaced in _compare(old, new, _WORD_RE)
        for low, high, text in _compare(old[start:end], replaced, _TOKEN_RE)
    )


def _invert_changes(changes: Sequence[Target], old: str, at: int) -> tuple[Target, ...]:
    """old를 고친 changes(at=0)를 되돌리는 변화 — 자리는 고친 글이 at에서 시작하는 글의 것."""
    inverted: list[Target] = []
    for low, high, new in changes:
        inverted.append((at + low, at + low + len(new), old[low:high]))
        at += len(new) - (high - low)
    return tuple(inverted)


def _compare(old: str, new: str, pattern: re.Pattern[str]) -> list[Target]:
    """pattern으로 가른 낱말의 차이. 처음과 바뀐 덩이마다 양 끝의 같은 글자를 뗀다 — "칭량은"을 "칭량을"로 고치면 "은"만 바뀐 것이다."""
    skipped, old, new = _trim_common(old, new)
    old_words, new_words = pattern.findall(old), pattern.findall(new)
    counts = Counter(new_words)
    if sum(counts[word] for word in old_words) > WORD_PAIR_LIMIT:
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


def _check_edits(
    review: ReviewSource, block: ReviewBlock, edits: Sequence[TextEdit], target: Target, changes: tuple[Target, ...]
) -> SourceChange | None:
    """고침을 얹어 다시 해석한다 — 그 블록의 글이 target대로만 바뀌고 문서의 나머지(겹 · 다른 블록의 표지 · 종류 · 글)와 그 블록의 다른 글자의 서식이 그대로일
    때만. 넣은 "*" 하나가 멀리 있던 "*"와 짝을 지으면 글은 맞아도 사이가 기울임이 된다. 그리지 못한 흐름도는 앞뒤 모두 울타리 글로 견준다 — 고쳐서 그림이 되면 보이는
    글이 통째로 달라진다."""
    start, end, text = target
    at = next(index for index, entry in enumerate(review.outline) if entry[:2] == (block.kind, block.id))
    expected = (*block.entry[:-1], block.text[:start] + text + block.text[end:])
    changed = build_review_source(apply_edits(review.parsed.source, edits))
    after, outline = changed.get_block(block.id), changed.outline
    if after is not None and block.is_literal:
        after = after.undrawn
        outline = [after.entry if entry[:2] == after.entry[:2] else entry for entry in outline]
    if after is None or outline != [*review.outline[:at], expected, *review.outline[at + 1 :]]:
        return None
    if block.marks[:start] != after.marks[:start] or block.marks[end:] != after.marks[start + len(text) :]:
        return None
    spot = after.find_enclosing_range(start, start + len(text))
    return SourceChange(tuple(edits), changed, after, spot, target, changes) if spot is not None else None


def _has_new_marks(block: ReviewBlock, change: SourceChange) -> bool:
    """넣은 글에 고른 글과 그 옆 글자에는 없던 서식이 생겼는지 — 이름표만 쓴 링크("[r]")는 글을 고치면 다른 주소로 간다."""
    start, end, text = change.target
    return not {(), *block.marks[max(0, start - 1) : end + 1]}.issuperset(change.block.marks[start : start + len(text)])


def _record_applied(review: ReviewSource, block: ReviewBlock, change: SourceChange) -> AppliedSuggestion | None:
    """받기 취소에 쓸 것 — 고침이 고른 글(닿은 표시까지) 밖에 걸쳤으면 되돌릴 수 없으니 None."""
    start, end, text = change.target
    old, new = review.parsed.source, change.review.parsed.source
    low, high = change.source_range
    old_high = high - len(new) + len(old)
    if old[:low] + new[low:high] + old[old_high:] != new:
        return None
    anchor = build_anchor(change.block, start, start + len(text))
    return AppliedSuggestion(anchor, block.text[start:end], old[low:old_high], new[low:high], is_draft=block.is_draft)
