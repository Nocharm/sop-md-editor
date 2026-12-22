"""모델에 보내는 데이터(D76) — 번역할 조각과, 함께 보내는 것(바로 앞뒤 글 · 윗 제목 · 템플릿의 두 언어 장 이름 · 이 문서에서 이미 확인한 비슷한 짝). 칸 이름은 프롬프트
translate.md와 같아야 한다(tests/ai/test_payloads.py가 대조한다). 순수 — stdlib · 순수한 app.pairs · app.templates.rules만."""

import re
import secrets
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from math import sqrt
from typing import Any

from app.ai.replies import Problem, describe_problem
from app.ai.segments import Segment
from app.pairs.check import PairSide, find_untranslated
from app.templates.rules import RuleSet

MAX_EXAMPLES = 4  # 본보기 짝 — 용어를 앞의 번역과 맞추려고. 늘리면 입력 토큰이 는다
MAX_EXAMPLE_CHARS = 300  # 본보기 한 쪽의 글자 수 — 긴 문단은 말의 재료보다 자리를 더 쓴다
MAX_CONTEXT_CHARS = 200  # 앞뒤 글 — 대명사 · 이어지는 문장을 읽을 만큼만
_KEY_LETTERS = "abcdefghjkmnpqrstuvwxyz"  # i · l · o는 숫자와 헷갈려 잘못 옮겨 적기 쉽다
_KEY_NUMBERS = 100  # 글자 하나에 두 자리 수(00~99) — 한 물음의 조각 수(40)보다 훨씬 많아야 지어낸 열쇠가 우연히 맞지 않는다
_EXAMPLE_KINDS = frozenset({"heading", "para", "figure"})  # 글이 하나인 블록 — 표 · 흐름도는 칸이 이어 붙어 본보기가 되지 않는다
_LETTER_RE = re.compile(r"[^\W\d_]+")


@dataclass
class Piece:
    """모델에 물을 조각 하나와 지금까지 받은 답."""

    block_id: str
    number: int  # 블록 안 조각의 번호
    segment: Segment
    section: str  # 윗 제목
    text: str | None = None  # 다듬은 답(replies.clean_reply)
    problem: Problem | None = "no_reply"  # 그 답에서 찾은 것 — 없으면 None

    @property
    def size(self) -> tuple[int, int]:
        return len(self.segment.text), 1


@dataclass(frozen=True)
class PayloadContext:
    """요청 하나가 나눠 쓰는 재료."""

    mine: PairSide  # 옮길 언어
    other: PairSide
    doc_type: str
    rules: RuleSet
    examples: list[tuple[str, str, frozenset[str]]] = field(default_factory=list)  # (다른 언어 글, 이쪽 글, 다른 언어 글의 글자 둘씩)


def build_context(mine: PairSide, other: PairSide, *, doc_type: str, rules: RuleSet) -> PayloadContext:
    return PayloadContext(mine, other, doc_type, rules, _list_confirmed_pairs(mine, other))


def read_sections(side: PairSide) -> dict[str, str]:
    """표지 → 그 블록이 든 조항의 제목(번호까지). 제목은 저보다 위 단계의 제목, 첫 제목 앞은 빈 글."""
    above: list[tuple[int, str]] = []
    sections: dict[str, str] = {}
    for block_id, block in side.blocks.items():
        if block.kind == "heading" and block.level is not None:
            while above and above[-1][0] >= block.level:
                above.pop()
        sections[block_id] = above[-1][1] if above else ""
        if block.kind == "heading" and block.level is not None:
            number = ".".join(map(str, block.clause)) if block.clause else ""
            above.append((block.level, f"{number} {block.plain}".strip()))
    return sections


def draw_keys(count: int) -> list[str]:
    """조각마다 붙일 짧은 임의 열쇠("k47") — 한 물음 안에서 겹치지 않고 물을 때마다 새로 뽑는다. 차례 번호를 붙이면 모델이 첫 항목을 빠뜨리고 1부터 다시 매겨도 알 길이 없어, 남의 번역이
    제자리인 듯 들어간다."""
    drawn = secrets.SystemRandom().sample(range(len(_KEY_LETTERS) * _KEY_NUMBERS), count)
    return [f"{_KEY_LETTERS[number // _KEY_NUMBERS]}{number % _KEY_NUMBERS:02d}" for number in drawn]


def build_translate_payload(context: PayloadContext, keyed: Mapping[str, Piece], *, is_retry: bool = False) -> dict[str, Any]:
    """한 번에 물을 것(열쇠 → 조각) — is_retry면 조각마다 앞의 답이 왜 안 됐는지(problems)도 싣는다."""
    mine, other, pieces = context.mine, context.other, list(keyed.values())
    before, after = _read_neighbours(other, pieces[0].block_id, pieces[-1].block_id)
    payload: dict[str, Any] = {
        "from": other.lang,
        "to": mine.lang,
        "doc_type": context.doc_type,
        "terms": [{other.lang: rule.names[other.lang], mine.lang: rule.names[mine.lang]} for rule in context.rules.sections],
        "examples": [{other.lang: theirs, mine.lang: ours} for theirs, ours in _pick_examples(context, pieces)],
        "before": before,
        "after": after,
        "items": [{"key": key, "kind": piece.segment.kind, "section": piece.section, "text": piece.segment.text} for key, piece in keyed.items()],
    }
    if is_retry:
        payload["problems"] = [
            {"key": key, "problem": describe_problem(piece.problem, piece.segment, piece.text, mine.lang)}
            for key, piece in keyed.items()
            if piece.problem is not None
        ]
    return payload


def _read_neighbours(side: PairSide, first: str, last: str) -> tuple[str, str]:
    """묶음 바로 앞 글의 끝과 바로 뒤 글의 앞."""
    order = list(side.blocks)
    before, after = order.index(first) - 1, order.index(last) + 1
    return (
        " ".join(side.blocks[order[before]].plain.split())[-MAX_CONTEXT_CHARS:] if before >= 0 else "",
        " ".join(side.blocks[order[after]].plain.split())[:MAX_CONTEXT_CHARS] if after < len(order) else "",
    )


def _list_confirmed_pairs(mine: PairSide, other: PairSide) -> list[tuple[str, str, frozenset[str]]]:
    """사람이 쓰거나 확인한 짝 — 초안 표시가 없고 번역이 된 것. 장 이름은 terms가 싣는다."""
    pairs: list[tuple[str, str, frozenset[str]]] = []
    for block_id, theirs in other.blocks.items():
        ours = mine.blocks.get(block_id)
        if ours is None or ours.kind != theirs.kind or theirs.kind not in _EXAMPLE_KINDS or theirs.level == 1:
            continue
        if ours.ref.is_draft or theirs.ref.is_draft or not ours.plain or not 0 < len(theirs.plain) <= MAX_EXAMPLE_CHARS or len(ours.plain) > MAX_EXAMPLE_CHARS:
            continue
        if find_untranslated(mine, other, block_id) is None and find_untranslated(other, mine, block_id) is None:
            pairs.append((theirs.plain, ours.plain, _read_bigrams(theirs.plain)))
    return pairs


def _pick_examples(context: PayloadContext, pieces: Sequence[Piece]) -> list[tuple[str, str]]:
    """물을 글과 글자 둘씩이 많이 겹치는 짝 — 긴 글이 늘 이기지 않게 길이로 나눈다. 하나도 안 겹치면 싣지 않는다."""
    wanted: frozenset[str] = frozenset().union(*(_read_bigrams(piece.segment.text) for piece in pieces))
    scored = [(len(wanted & bigrams) / sqrt(len(bigrams)), at) for at, (_, _, bigrams) in enumerate(context.examples) if wanted & bigrams]
    best = sorted(scored, key=lambda score: (-score[0], score[1]))[:MAX_EXAMPLES]
    return [context.examples[at][:2] for _, at in best]


def _read_bigrams(text: str) -> frozenset[str]:
    """글자 둘씩 — 낱말을 넘지 않는다. 숫자 · 기호는 뜻이 비슷한지와 상관없다."""
    return frozenset(word[at : at + 2] for word in _LETTER_RE.findall(text.lower()) for at in range(len(word) - 1))
