"""번역 확인의 대상과 결과의 자리(D80 · D81) — 어떤 짝을 모델에 묻고, 돌려받은 결과(두 글의 해시에 붙은 것)가 어느 블록에 의심으로 서는지. 판정은 이 한 곳이고 짝 보기 · 상태 ·
미리보기가 같은 함수를 쓴다. 순수 — stdlib · app.pairs.check · 방언만."""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime

from app.dialect import Issue
from app.pairs.check import EMPTY_VALUE, PRIMARY_LANG, PairBlock, PairSide

CHECKED_KINDS = {"heading": "heading", "para": "text", "figure": "caption", "table": "table", "flowchart": "flowchart"}  # 나무 노드 종류 → 프롬프트의 kind. 코드 글은 번역이 아니라 묻지 않는다
SEPARATED_KINDS = frozenset({"table", "flowchart"})  # 글이 여럿인 블록 — 모델에는 칸 사이 " | ", 줄 사이 " / "로 보낸다(프롬프트 check.md)
HashKey = tuple[str, str]  # (영어 글 해시, 한국어 글 해시) — 결과의 열쇠
MAX_PAIR_CHARS = 8_000  # 짝 하나의 두 쪽 글자 수 합의 상한 — 넘으면 묻지 않는다(too_long). 초안의 블록 상한(MAX_BLOCK_CHARS)과 같은 크기
SKIPPED_NAMES = {"no_partner": "missing", "same_text": "same_text", "kind": "other_kind", "nothing_to_ask": "other_kind", "table_shape": "other_shape", "draft": "draft", "too_long": "too_long"}  # 묻지 않는 까닭 → 계약의 skipped 이름(코드 글은 종류가 달라 묻지 않는 것으로 센다)


@dataclass(frozen=True)
class PairVerdict:
    """저장된 결과 한 줄 — verdict가 ok면 본 짝이고 의심이 아니다."""

    id: int
    verdict: str  # ok · meaning · missing
    en: str  # 다른 낱말 — 없으면 ""
    ko: str
    note_en: str
    note_ko: str
    dismissed_by: str | None = None
    dismissed_at: datetime | None = None
    prompt_version: int = 0  # 어느 프롬프트 판으로 물은 결과인지 — 지금보다 낮은 판의 ok는 안 본 짝으로 친다

    @property
    def is_suspect(self) -> bool:
        """사람이 아직 닫지 않은 의심 — 짝 보기 · 알약 · 얼림 창의 수가 센다."""
        return self.verdict != "ok" and self.dismissed_by is None


@dataclass(frozen=True)
class CheckPair:
    """모델에 물을 수 있는 짝 하나 — 두 쪽 모두 사람이 쓴(또는 확인한) 글이다."""

    block_id: str
    kind: str  # 프롬프트의 kind
    en: str  # 모델에 보낼 글
    ko: str
    key: HashKey

    @property
    def chars(self) -> int:
        return len(self.en) + len(self.ko)


def find_exclusion(block: PairBlock | None, partner: PairBlock | None) -> str | None:
    """이 짝을 묻지 않는 까닭, 물어도 되면 None. 다섯 가지(D80) — no_partner(짝 없음) · same_text(글이 같음) · kind(종류가 다름) · table_shape(표 모양이 다름) · draft(확인 안 한 초안) —
    그리고 너무 긴 짝(too_long) · 번역이 아닌 코드 글(nothing_to_ask). 한쪽 글이 빈 짝은 묻는다(한쪽에만 있는 말이 missing의 재료다). 번역 안 한 짝은 초안이나 짝 검사가 먼저 알리니 모델에 묻지 않는다."""
    if block is None or partner is None:
        return "no_partner"
    if block.ref.is_draft or partner.ref.is_draft:
        return "draft"
    if block.kind != partner.kind:
        return "kind"
    if block.table != partner.table:
        return "table_shape"
    if block.text_hash == partner.text_hash:
        return "same_text"
    if block.kind not in CHECKED_KINDS:
        return "nothing_to_ask"
    if len(block.plain) + len(partner.plain) > MAX_PAIR_CHARS:
        return "too_long"
    return None


def list_check_pairs(en: PairSide, ko: PairSide) -> dict[str, CheckPair]:
    """물을 수 있는 짝 — 블록 표지 → 짝, 영어 원문의 차례."""
    pairs: dict[str, CheckPair] = {}
    for block_id, block in en.blocks.items():
        partner = ko.blocks.get(block_id)
        if find_exclusion(block, partner) is None and partner is not None:
            pairs[block_id] = CheckPair(block_id, CHECKED_KINDS[block.kind], format_check_text(block), format_check_text(partner), (block.text_hash, partner.text_hash))
    return pairs


def format_check_text(block: PairBlock) -> str:
    """모델에 보낼 블록 글 — 표 · 흐름도는 칸 사이 " | ", 줄 사이 " / ", 그 밖은 한 줄로. 문서 안 링크는 두 언어 모두 가리킨 조항의 번호로 보인다."""
    text = block.plain if block.asked is None else block.asked
    if block.kind in SEPARATED_KINDS:
        return text.replace("\t", " | ").replace("\n", " / ")
    return " ".join(text.split())


def pick_suspect(block: PairBlock | None, partner: PairBlock | None, verdicts: Mapping[HashKey, PairVerdict], *, lang: str) -> PairVerdict | None:
    """이 짝에 서 있는 결과 — 의심만(ok는 None). lang은 block의 언어. 닫은 의심도 돌려준다(짝 보기가 "문제없음"으로 보인다)."""
    if block is None or partner is None or find_exclusion(block, partner) is not None:
        return None
    key = (block.text_hash, partner.text_hash) if lang == PRIMARY_LANG else (partner.text_hash, block.text_hash)
    found = verdicts.get(key)
    return found if found is not None and found.verdict != "ok" else None


def list_suspect_issues(mine: PairSide, other: PairSide, verdicts: Mapping[HashKey, PairVerdict]) -> list[Issue]:
    """이쪽 원문(친 글일 수 있다)의 의심 — 친 글의 해시로 보니 글을 고치면 열쇠가 달라져 사라진다. 닫은 의심은 내지 않는다. 무게 suspect는 얼림을 막지 않고 경고 수에도 들지 않는다."""
    return [issue for issue, _ in list_open_suspects(mine, other, verdicts)]


def list_open_suspects(mine: PairSide, other: PairSide, verdicts: Mapping[HashKey, PairVerdict]) -> list[tuple[Issue, PairVerdict]]:
    """의심마다 그 결과까지 — 점검 보고서는 까닭 글과 id도 싣는다."""
    suspects: list[tuple[Issue, PairVerdict]] = []
    for block_id, block in mine.blocks.items():
        found = pick_suspect(block, other.blocks.get(block_id), verdicts, lang=mine.lang)
        if found is not None and found.is_suspect:
            mine_word, other_word = (found.en, found.ko) if mine.lang == PRIMARY_LANG else (found.ko, found.en)
            args = {"mine": mine_word or EMPTY_VALUE, "other": other_word or EMPTY_VALUE}
            suspects.append((Issue("ai_suspect", "suspect", block.ref.line_start, args, block_id), found))
    return suspects


@dataclass(frozen=True)
class CheckCounts:
    seen: int  # 본 짝(블록 수) — 의심이 없는 것도 센다
    suspects: int  # 닫지 않은 의심
    unseen: list[CheckPair]  # 아직 안 본 짝 — 글이 바뀐 것 · 옛 프롬프트 판의 ok도 여기 든다
    skipped: dict[str, int]  # 묻지 않는 짝의 수 — 까닭(SKIPPED_NAMES의 값)마다, 0인 까닭은 없다


def count_checks(
    en: PairSide, ko: PairSide, pairs: Mapping[str, CheckPair], verdicts: Mapping[HashKey, PairVerdict], *, min_prompt_version: int = 0
) -> CheckCounts:
    """한 번 훑어 센다 — 해시를 읽는 값이라 1,700행에서도 DB를 다시 묻지 않는다. min_prompt_version보다 낮은 판의 ok는 안 본 짝이다(프롬프트를 고친 뒤 같은 문서로 다시 잴 수 있게) —
    그 판의 의심은 다시 물을 때까지 그대로 보인다. 본 짝 · 안 본 짝 · 못 묻는 짝을 합하면 두 원문의 블록 짝 모두다."""
    seen = suspects = 0
    unseen: list[CheckPair] = []
    for pair in pairs.values():
        found = verdicts.get(pair.key)
        if found is None or (found.verdict == "ok" and found.prompt_version < min_prompt_version):
            unseen.append(pair)
            continue
        seen += 1
        suspects += found.is_suspect
    return CheckCounts(seen, suspects, unseen, count_skipped(en, ko))


def count_skipped(en: PairSide, ko: PairSide) -> dict[str, int]:
    """묻지 않는 짝을 까닭마다 — 한쪽에만 있는 블록도 센다(missing)."""
    skipped: Counter[str] = Counter()
    for block_id, block in en.blocks.items():
        reason = find_exclusion(block, ko.blocks.get(block_id))
        if reason is not None:
            skipped[SKIPPED_NAMES[reason]] += 1
    skipped["missing"] += sum(block_id not in en.blocks for block_id in ko.blocks)
    return {name: count for name, count in skipped.items() if count}
