"""사람이 읽기 전에 앱이 견준 것 — 한 문단 보기(설계 §15 S17)가 "숫자 20 일치 · 단위 분 = minutes · 용어 세척액 = cleaning solution"처럼 보인다. 수와 단위는 짝 검사와 같은 읽기 · 같은 견주기
(numbers.py · units.py)이고, 용어는 이 문서에서 사람이 쓰거나 확인한 짧은 짝뿐이다 — 지어내지 않는다. 검사가 아니라 아무것도 막지 않는다. 순수 — DB 없음."""

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from itertools import zip_longest
from typing import Literal

from app.pairs.check import PairBlock, PairSide, _pair_texts
from app.pairs.excerpts import Span, are_paired, list_parts
from app.pairs.numbers import match_numbers, read_numbers
from app.pairs.units import find_unit_gap, read_unit_groups, read_unit_spans
from app.pairs.wrong_lang import has_letters

FactKind = Literal["number", "unit", "term"]

MAX_VALUE_FACTS = 20  # 수 · 단위마다 — 수가 많은 표에서 화면이 이것으로 차지 않게. 어긋난 것이 먼저라 잘리는 것은 맞은 것부터다
MAX_TERMS = 6
MAX_TERM_CHARS = {"ko": 30, "en": 60}  # 용어로 볼 글의 길이 — 넘으면 문장이다. 같은 말이 영어로는 두 배쯤 길다
MIN_TERM_LETTERS = {"ko": 2, "en": 3}  # 이보다 짧으면("값" · "No") 다른 낱말의 토막에 걸린다
TERM_KINDS = frozenset({"heading", "para", "figure", "table"})  # 흐름도의 글은 대개 동작이라 뺀다

_SENTENCE_END_RE = re.compile(r"(?:다|[.?!:;。])$")  # 문장으로 끝나는 글은 용어가 아니다
_LETTER_RE = {"ko": re.compile("[가-힣]"), "en": re.compile("[A-Za-z]")}
# 용어 뒤에 올 수 있는 조사(둘까지) — 그 밖의 한글이 이어지면 다른 낱말이다("시험" ≠ "시험실", "칭량" ≠ "칭량한다")
_PARTICLES = "(?:에서|에게|으로|까지|부터|보다|마다|처럼|이나|이며|이고|이다|[을를이가은는의에로와과도만나들]){0,2}(?![가-힣])"
_ENGLISH_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*")


@dataclass(frozen=True)
class PairFact:
    kind: FactKind
    en: str  # 글에 적힌 그대로 — 한쪽에만 있으면 다른 쪽은 빈 글
    ko: str
    is_same: bool


def list_facts(sides: Mapping[str, PairSide], block_id: str, *, source_lang: str) -> list[PairFact]:
    """수, 단위, 용어의 차례 — 수와 단위는 어긋난 것이 먼저이고 같은 것은 한 번만. source_lang은 원문 쪽(그 글에 든 용어를 본다). 한쪽에만 있는 문단은 견준 것이 없다."""
    blocks = {lang: side.blocks[block_id] for lang, side in sides.items() if block_id in side.blocks}
    if len(blocks) < 2:
        return []
    texts = [(ours.counted, theirs.counted) for ours, theirs in _pair_texts(blocks["en"], blocks["ko"])]
    numbers = _order_facts([fact for en, ko in texts for fact in _compare_numbers(en, ko)])
    units = _order_facts([fact for en, ko in texts for fact in _compare_units(en, ko)])
    return [*numbers, *units, *_find_terms(sides, blocks, source_lang)]


def _order_facts(facts: Sequence[PairFact]) -> list[PairFact]:
    return sorted(dict.fromkeys(facts), key=lambda fact: fact.is_same)[:MAX_VALUE_FACTS]


def _compare_numbers(en: str, ko: str) -> Iterator[PairFact]:
    mine, other = read_numbers(en), read_numbers(ko)
    found = match_numbers([number.value for number in mine], [number.value for number in other])
    en_texts, ko_texts = [en[number.start : number.end] for number in mine], [ko[number.start : number.end] for number in other]
    yield from (PairFact("number", en_texts[left], ko_texts[right], True) for left, right in found.pairs)
    yield from (PairFact("number", en_texts[left], "", False) for left in found.left)
    yield from (PairFact("number", "", ko_texts[right], False) for right in found.right)


def _compare_units(en: str, ko: str) -> Iterator[PairFact]:
    """두 쪽에 다 있는 수의 단위만 — 다르면 둘을 나란히("hours" · "분"), 한쪽이 더 많으면 남은 것의 짝은 빈 글이다."""
    en_written, ko_written = ({(span.value, span.label): span.unit for span in read_unit_spans(text)} for text in (en, ko))
    en_groups, ko_groups = read_unit_groups(en), read_unit_groups(ko)
    for value in [value for value in en_groups if value in ko_groups]:
        same = en_groups[value] & ko_groups[value]
        for left, right in [*((label, label) for label in same), *zip_longest(*find_unit_gap(en_groups[value], ko_groups[value]))]:
            en_unit, ko_unit = (written.get((value, label), label) if label is not None else "" for written, label in ((en_written, left), (ko_written, right)))
            yield PairFact("unit", en_unit, ko_unit, left == right)


# --- 용어 ----------------------------------------------------------------------------------------------------------------------------


def _find_terms(sides: Mapping[str, PairSide], blocks: Mapping[str, PairBlock], source_lang: str) -> list[PairFact]:
    """원문에 든 용어마다 그 짝이 다른 언어의 글에도 있는지 — 긴 것부터, 더 긴 용어 안에서만 나오는 것은 뺀다("세척 용액" 속의 "세척"). 문서가 한 용어를 여러 가지로 옮겼으면 그 가운데
    하나만 있어도 맞다."""
    target_lang = next(lang for lang in blocks if lang != source_lang)
    asked = blocks[source_lang].asked  # 옮길 때 문서 안 링크의 이름표는 번호로 보낸다 — 이름표에만 있던 말은 옮긴 글에 없는 것이 맞다
    source, target = blocks[source_lang].plain if asked is None else asked, blocks[target_lang].plain
    partners: dict[str, list[str]] = {}
    for term, partner in _iter_short_pairs(sides[source_lang], sides[target_lang], skipped=blocks[source_lang].ref.id):
        if is_term(term, source_lang) and is_term(partner, target_lang):
            partners.setdefault(term.casefold(), []).append(partner)
    facts: list[PairFact] = []
    taken: list[Span] = []
    for term in sorted(partners, key=len, reverse=True):
        spans = [span for span in find_term(source, term, source_lang, is_whole=True) if not any(start <= span[0] and span[1] <= end for start, end in taken)]
        if not spans or len(facts) == MAX_TERMS:
            continue
        taken += spans
        found = next((spot for partner in partners[term] for spot in find_term(target, partner, target_lang, is_whole=False)), None)
        shown = {source_lang: source[slice(*spans[0])], target_lang: partners[term][0] if found is None else target[slice(*found)]}
        facts.append(PairFact("term", shown["en"], shown["ko"], found is not None))
    return facts


def _iter_short_pairs(source: PairSide, target: PairSide, *, skipped: str | None) -> Iterator[tuple[str, str]]:
    """두 언어에 다 있고 사람이 쓰거나 확인한 글의 짝 — 제목 · 문단 · 캡션은 통째로, 표는 칸마다(모양이 같은 표만). 지금 보는 문단은 스스로의 근거가 되지 않는다."""
    for block_id, block in source.blocks.items():
        partner = target.blocks.get(block_id)
        if partner is None or block_id == skipped or block.kind not in TERM_KINDS or block.ref.is_draft or partner.ref.is_draft or not are_paired(block, partner):
            continue
        if block.table is None:
            yield block.plain, partner.plain
        else:
            yield from zip((part.text for part in list_parts(source, block)), (part.text for part in list_parts(target, partner)), strict=True)


def is_term(text: str, lang: str) -> bool:
    """짧은 이름인가 — 수가 든 글과 문장은 아니고, 그 언어로 쓴 것만(번역 안 한 사본이 짝으로 들지 않게)."""
    if len(text) > MAX_TERM_CHARS[lang] or _SENTENCE_END_RE.search(text) is not None or any(map(str.isdigit, text)):
        return False
    return len(_LETTER_RE[lang].findall(text)) >= MIN_TERM_LETTERS[lang] and not (lang == "en" and has_letters(text, "ko"))


def find_term(text: str, term: str, lang: str, *, is_whole: bool) -> list[Span]:
    """글에서 용어가 선 자리. 영어는 낱말끼리(대소문자와 단순한 복수는 접는다), 한국어는 띄어쓰기를 접고 — is_whole이면 앞뒤에 다른 한글이 붙지 않은 곳만(조사는 된다)."""
    if lang == "ko":
        letters = r"\s?".join(map(re.escape, "".join(term.split())))
        pattern = f"(?<![가-힣])({letters}){_PARTICLES}" if is_whole else f"({letters})"
        return [found.span(1) for found in re.finditer(pattern, text, re.IGNORECASE)]
    words = [(_fold_word(found.group()), *found.span()) for found in _ENGLISH_WORD_RE.finditer(text)]
    wanted = fold_words(term)
    if not wanted:
        return []
    return [(words[at][1], words[at + len(wanted) - 1][2]) for at in range(len(words) - len(wanted) + 1) if [word for word, _, _ in words[at : at + len(wanted)]] == wanted]


def fold_words(text: str) -> list[str]:
    """영어 낱말들 — 대소문자와 단순한 복수를 접은 것."""
    return [_fold_word(word) for word in _ENGLISH_WORD_RE.findall(text)]


def _fold_word(word: str) -> str:
    """소문자 · 단수로 — boxes · batches · solutions · assemblies까지. 불규칙한 복수(media · medium)는 접지 않는다."""
    word = word.lower()
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith(("sses", "xes", "zes", "ches", "shes")):
        return word[:-2]
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")) else word
