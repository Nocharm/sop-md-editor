"""점검 보고서의 AI 도움에 온 답 보기(설계 §15 S16) — 답은 남이 쓴 글로 본다. **고침은 앱이 얹어 본 것만 내놓는다**: 초안과 같은 확인(replies.check_reply)을 지나고, 그 자리에 넣은 원문을 다시 해석해 그
행의 짝 검사를 다시 돌렸을 때 알린 문제가 사라지고 새 문제가 없을 때만. 용어와 요약은 그 글과 수가 정말 문서에 있을 때만 남긴다. 순수 — DB 없음."""

import json
import re
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from app.ai.check_replies import clean_note, find_word_span, read_check_items
from app.ai.help_payloads import FixAsk, TermPair
from app.ai.insert import plan_texts, read_known_problems
from app.ai.replies import SOFT_PROBLEMS, Problem, check_reply, clean_reply, is_unchanged, list_foreign
from app.ai.segments import read_segments
from app.pairs.check import PairSide, check_pairs
from app.pairs.excerpts import Span
from app.pairs.facts import find_term, fold_words, is_term
from app.pairs.wrong_lang import has_letters, is_mostly_wrong_lang

HelpProblem = Literal["undecided", "unsolved", "unsupported"]  # 답을 쓰지 않은 까닭 가운데 이 기능만의 것 — 어느 쪽인지 모른다고 함 · 얹어 보니 문제가 남거나 새로 생김 · 문서에 없는 말
MAX_FIXES = 12
MAX_TERMS = 6
MAX_VARIANTS = 6  # 한 용어의 영어 이름 수
MAX_TERM_PLACES = 20
MAX_READ_TERMS = 24  # 답에서 볼 용어 수 — 하나마다 문서의 짝을 모두 훑으니, 같은 말을 되풀이하는 망가진 답이 스레드를 붙들지 않게
MIN_COMPARED_WORDS = 4  # 고친 글이 앞 글을 얼마나 남겼는지 볼 만한 낱말 수
OTHER_LANG = {"en": "ko", "ko": "en"}

Changes = dict[str, tuple[FixAsk, str, Mapping[str, Any]]]  # 조각의 이름 → (물은 것, 다듬은 새 글, 답의 항목) — 한 문단의 한 언어

_NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")
_WORD_RE = re.compile(r"[^\W\d_]+")


@dataclass(frozen=True)
class Fix:
    """한 문단의 수정안 — texts를 그대로 조각 고치기(PUT …/pieces)에 보낼 수 있다."""

    block_id: str
    lang: str
    text_hash: str
    partner_hash: str
    note_ko: str
    note_en: str
    before: tuple[str, ...]
    texts: tuple[str, ...]


@dataclass(frozen=True)
class TermPlace:
    block_id: str
    en: str  # 그 글에 적힌 대로


@dataclass(frozen=True)
class SplitTerm:
    """한 문서에서 두 가지 넘게 옮긴 용어."""

    ko: str
    en: tuple[str, ...]  # 많이 쓴 것부터
    places: tuple[TermPlace, ...]  # 문서의 차례


def read_summary(data: Mapping[str, Any], payload: Mapping[str, Any]) -> tuple[str, str] | None:
    """(한국어, 영어) 요약 — 저마다 그 언어의 글이고, 든 수가 모두 보낸 데이터에 있을 때만(없는 조항이나 수를 지어낸 요약은 할 일을 잘못 알린다)."""
    summary = data.get("summary")
    if not isinstance(summary, Mapping):
        return None
    texts = {lang: clean_note(summary.get(lang)) for lang in ("ko", "en")}
    sent = json.dumps({**payload, "items": [{**item, "key": ""} for item in payload["items"]]}, ensure_ascii=False)  # 임의 열쇠("k47") 속의 수는 빼고
    known = {".".join(parts[:size]) for number in _NUMBER_RE.findall(sent) if (parts := number.split(".")) for size in range(1, len(parts) + 1)}  # 5.1.2를 보냈으면 5장 · 5.1도 있는 것이다
    if any(not _is_written_in(text, lang) or not set(_NUMBER_RE.findall(text)) <= known for lang, text in texts.items()):
        return None
    return texts["ko"], texts["en"]


def _is_written_in(text: str, lang: str) -> bool:
    return has_letters(text, lang) and not is_mostly_wrong_lang(text, lang) and not list_foreign(text)


def take_fixes(data: Mapping[str, Any], keyed: Mapping[str, FixAsk], sides: Mapping[str, PairSide]) -> tuple[list[Fix] | None, dict[str, int]]:
    """(내놓을 수정안, 못 쓴 까닭별 수). 모르는 열쇠나 겹친 열쇠가 있으면 None — 한 칸씩 밀린 답이라 맞는 열쇠의 글도 믿을 수 없다. 한 문단의 여러 조각(표의 두 칸)은 함께 얹어 본다: 하나만 고치면
    문제가 남는다."""
    items = read_check_items(data, keyed.keys())
    if items is None:
        return None, {"mixed": len(keyed)}
    reasons: Counter[str] = Counter()
    groups: dict[tuple[str, str], Changes] = {}
    for key, ask in keyed.items():
        lang, text, problem = _read_fix_text(items.get(key), ask)
        if problem is not None:
            reasons[problem] += 1
        elif lang is not None:
            groups.setdefault((ask.block_id, lang), {})[ask.name] = (ask, text, items[key])
    fixes: dict[str, Fix] = {}
    trials: dict[str, _Trial] = {}
    for (block_id, lang), changes in groups.items():
        if block_id in fixes or len(fixes) == MAX_FIXES:  # 한 문단에 하나 — 하나를 넣으면 두 글의 해시가 달라져 나머지는 못 쓴다
            continue
        if lang not in trials:
            trials[lang] = _Trial(sides[lang], sides[OTHER_LANG[lang]])
        fix = trials[lang].try_fix(block_id, changes)
        if fix is None:
            reasons["unsolved"] += len(changes)
        else:
            fixes[block_id] = fix
    return list(fixes.values()), dict(reasons)


def _read_fix_text(item: Mapping[str, Any] | None, ask: FixAsk) -> tuple[str | None, str, Problem | HelpProblem | None]:
    """(고칠 언어, 다듬은 글, 못 쓰는 까닭). 초안과 같은 확인을 **고치기 전의 글**에 견줘 — 아이콘 · 링크 · 표시가 그대로이고 그 언어로 쓴 글일 때만. 수와 단위는 고친 것이라 여기서 보지 않고 얹어 보고 정한다."""
    if item is None:
        return None, "", "no_reply"
    lang = item.get("side")
    lang = lang.strip().lower() if isinstance(lang, str) else None
    if lang not in OTHER_LANG:
        return None, "", "undecided"
    reply = item.get("text")
    if not isinstance(reply, str):
        return None, "", "no_reply"
    current = ask.pieces[lang]
    text = clean_reply(reply, current)
    problem = "same" if is_unchanged(current, text) else check_reply(current, text, lang)
    if problem is None or problem in SOFT_PROBLEMS:
        problem = None if _keeps_words(current.text, text) else "mixed"
    return lang, text, problem


def _keeps_words(current: str, text: str) -> bool:
    """낱말의 절반은 남아 있나 — 틀린 곳만 고치라고 했으니, 거의 다른 글이면 다른 자리의 답이 밀려 온 것이다(수가 우연히 맞으면 얹어 봐도 모른다). 낱말이 몇 없는 칸은 따지지 않는다."""
    words, kept = (Counter(_WORD_RE.findall(one.casefold())) for one in (current, text))
    return words.total() < MIN_COMPARED_WORDS or (words & kept).total() * 2 >= words.total()


class _Trial:
    """한 언어의 원문에 하나씩 얹어 본다 — 얹기 전의 문제는 한 번만 읽는다(긴 문서에서 하나가 0.1초 넘게 걸린다)."""

    def __init__(self, mine: PairSide, other: PairSide) -> None:
        self.mine, self.other = mine, other
        self.known = read_known_problems(mine, other)
        self.codes = _list_codes(mine, other)

    def try_fix(self, block_id: str, changes: Changes) -> Fix | None:
        """그 자리에 넣어 보고, 알린 문제가 사라졌고 그 행에 새 문제가 없을 때만."""
        mine, other = self.mine, self.other
        segments = read_segments(mine, block_id, keeps_labels=True) or ()
        texts = tuple(changes[segment.name][1] if segment.name in changes else segment.text for segment in segments)
        plan = plan_texts(mine, other, block_id, texts, known=self.known)
        if plan is None or plan.problem is not None:
            return None
        before, after = self.codes.get(block_id, set()), _list_codes(plan.side, other).get(block_id, set())
        asked = {ask.code for ask, _, _ in changes.values()}
        if after - before or after & asked or any(_still_says(ask, mine.lang, text) for ask, text, _ in changes.values()):
            return None
        [(_, _, item), *_] = changes.values()
        return Fix(
            block_id, mine.lang, mine.blocks[block_id].text_hash, other.blocks[block_id].text_hash, _read_note(item.get("note_ko"), "ko"), _read_note(item.get("note_en"), "en"),
            before=tuple(segment.text for segment in segments), texts=texts,
        )


def _list_codes(mine: PairSide, other: PairSide) -> dict[str | None, set[str]]:
    """문단 → 두 언어 어느 쪽에든 선 짝 검사의 코드."""
    codes: dict[str | None, set[str]] = defaultdict(set)
    for side, partner in ((mine, other), (other, mine)):
        for issue in check_pairs(side, partner):
            codes[issue.block_id].add(issue.code)
    return codes


def _still_says(ask: FixAsk, lang: str, text: str) -> bool:
    """AI 의심은 글이 조금만 바뀌어도 사라져(해시에 붙어 있다) 짝 검사로는 모른다 — 다르다고 말한 그 낱말이 남아 있으면 고친 것이 아니다."""
    return ask.code == "ai_suspect" and bool(ask.differs[lang]) and find_word_span(ask.differs[lang], " ".join(text.split())) is not None


def _read_note(note: object, lang: str) -> str:
    text = clean_note(note)
    return text if _is_written_in(text, lang) else ""


def take_terms(data: Mapping[str, Any], pairs: Sequence[TermPair]) -> tuple[list[SplitTerm], dict[str, int]]:
    """(두 가지 넘게 옮긴 용어, 못 쓴 까닭별 수) — 한국어 용어가 짝 둘 이상에 서고, 영어 이름마다 그 용어가 든 짝의 영어에 정말 있는 것만. 그러고도 이름이 둘은 남아야 한다."""
    items = data.get("items")
    items = items if isinstance(items, list) else []
    terms: dict[str, SplitTerm] = {}
    for item in items[:MAX_READ_TERMS]:
        term = _find_split_term(item, pairs) if isinstance(item, Mapping) and len(terms) < MAX_TERMS else None
        if term is not None:
            terms.setdefault(term.ko, term)
    return list(terms.values()), {"unsupported": len(items) - len(terms)} if len(items) > len(terms) else {}


def _find_split_term(item: Mapping[str, Any], pairs: Sequence[TermPair]) -> SplitTerm | None:
    term, names = item.get("ko"), item.get("en")
    term = " ".join(term.split()) if isinstance(term, str) else ""
    if not is_term(term, "ko") or not isinstance(names, list):
        return None
    variants = {tuple(fold_words(name)): name for name in names[:MAX_VARIANTS] if isinstance(name, str) and is_term(" ".join(name.split()), "en")}
    longest_first = [name for _, name in sorted(variants.items(), key=lambda found: -len(found[0]))]
    stands = [pair for pair in pairs if find_term(pair.ko, term, "ko", is_whole=True)]
    places = [(name, TermPlace(pair.block_id, pair.en[slice(*span)])) for pair in stands for name, span in _find_names(pair.en, longest_first)]
    used = Counter(name for name, _ in places)
    if len({id(pair) for pair in stands}) < 2 or len(used) < 2:
        return None
    shown = {name: min((place.en for found, place in places if found == name), key=lambda text: text != text.lower()) for name in used}  # 문장 머리의 대문자가 아닌 꼴이 있으면 그것으로
    return SplitTerm(term, tuple(shown[name] for name, _ in used.most_common()), tuple(place for _, place in places)[:MAX_TERM_PLACES])


def _find_names(text: str, names: Sequence[str]) -> list[tuple[str, Span]]:
    """글에 든 이름마다 첫 자리 — 더 긴 이름 안에 든 것은 세지 않는다("cleaning solution" 속의 "solution")."""
    found: list[tuple[str, Span]] = []
    for name in names:
        span = next((span for span in find_term(text, name, "en", is_whole=True) if not any(start <= span[0] and span[1] <= end for _, (start, end) in found)), None)
        if span is not None:
            found.append((name, span))
    return sorted(found, key=lambda one: one[1])
