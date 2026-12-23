"""점검 보고서의 AI 도움에 보내는 것(설계 §15 S16) — 어디에 할 일이 몰려 있는지, 두 글이 어긋난 조각과 같은 장의 근거(correct.md), 용어를 볼 짧은 짝(terms.md). 칸 이름은 두 프롬프트와 같아야 한다
(tests/ai/test_help_payloads.py가 대조한다). 순수 — stdlib · 순수한 app.pairs · 보고서의 꼴만."""

import re
from collections import Counter, defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import zip_longest
from typing import Any

from app.ai.check_replies import find_word_span
from app.ai.segments import Segment, blank_opaque, is_same_shape, match_segments, read_segments
from app.checks.report_schemas import ReportItemOut, RevisionReportOut
from app.pairs.check import EMPTY_VALUE, PairBlock, PairSide
from app.pairs.excerpts import are_paired, find_text_gaps, list_parts, read_value_excerpts
from app.pairs.facts import fold_words
from app.pairs.units import read_unit_spans
from app.pairs.wrong_lang import has_letters

ASK_KINDS = {"pair_numbers": "number", "pair_units": "unit", "ai_suspect": "meaning"}  # 보고서의 코드 → 프롬프트의 kind
MAX_ASKS = 24  # 한 번에 물을 자리 — 답이 자리마다 글 하나와 까닭 둘이라 길어진다
MAX_ASK_CHARS = 12_000  # 그 글과 근거의 글자 수 합
MAX_PIECE_CHARS = 800  # 고칠 조각 하나 — 통째로 돌려받으니 길면 모델이 딴 곳까지 고친다
MAX_EVIDENCE = 3  # 자리마다 근거의 수
MAX_EVIDENCE_CHARS = 120  # 근거 하나, 언어마다
MAX_CHAPTERS = 30
MAX_GROUP_CLAUSES = 3  # 문제의 종류마다 많이 모인 조항
MAX_TERMS_CHARS = 8_000  # 용어를 볼 짝들의 글자 수 합
MAX_TERM_TEXT_CHARS = 200  # 짧은 글만 — 용어는 제목 · 단계 · 표의 칸에 있고, 긴 글 하나가 다른 짝 열의 자리를 쓴다
MAX_WORD_PAIRS = 6  # 낱말 하나를 보려고 싣는 짝의 수

# 모델에 알리는 문제의 이름 — 없는 코드는 밑줄을 뗀 코드 그대로
PROBLEM_NAMES = {
    "pair_numbers": "numbers differ", "pair_units": "units differ", "pair_same_text": "not translated yet", "pair_wrong_lang": "not translated yet",
    "pair_header_lang": "title or department not translated", "pair_front_matter": "document header differs between the languages", "pair_order": "paragraphs in another order", "pair_links": "links that only one language has",
    "ai_draft": "suggested translation that nobody confirmed", "ai_suspect": "the meaning may differ", "section_missing": "chapter of the template is missing",
    "section_extra": "chapter that is not in the template", "typed_numbers": "clause numbers typed by hand", "import_not_confirmed": "text from Word not compared with the Word file",
    "link_target_missing": "link to a paragraph that is not in the document", "freeze_doc_no": "no document number", "freeze_rev": "no revision number", "rev_not_changed": "same revision number as before",
}
LANG_NAMES = {"en": "English", "ko": "Korean"}

_HANGUL_WORD_RE = re.compile("[가-힣]{2,}")
_PARTICLE_RE = re.compile("(?:에서|에게|으로|까지|부터|보다|마다|처럼|이나|이며|이고|[을를이가은는의에로와과도만나들])$")
_COMMON_WORDS = frozenset("a an the of to and or in on at by for from with as is are be it that this not no if when before after until into than then".split())  # 어느 짝에나 있어 같은 말로 옮겼는지 보이지 않는다

Values = set[tuple[str, str | None]]  # (수, 단위 묶음)


@dataclass(frozen=True)
class HelpContext:
    """판 하나의 두 언어와, 문단마다 든 장 · 조항."""

    sides: Mapping[str, PairSide]
    doc_type: str
    chapters: Mapping[str, str | None]  # 문단 → 든 장, 행의 차례
    clauses: Mapping[str, str]  # 문단 → "5.1.2 필터 설치 / Filter installation"
    numbers: Mapping[str, str]  # 문단 → 조항 번호


@dataclass(frozen=True)
class FixAsk:
    """두 언어의 같은 자리에 있는 조각 하나 — 어느 쪽이 틀렸는지 모델에 묻는다."""

    block_id: str
    code: str
    name: str  # 두 언어에서 짝을 짓는 이름(Segment.name)
    pieces: Mapping[str, Segment]
    differs: Mapping[str, str]  # 언어 → 어긋난 말, 없으면 빈 글
    clause: str
    reason: str = ""
    evidence: tuple[Mapping[str, str], ...] = ()

    @property
    def chars(self) -> int:
        return sum(len(piece.text) for piece in self.pieces.values()) + sum(len(text) for one in self.evidence for text in one.values())


@dataclass(frozen=True)
class TermPair:
    block_id: str
    ko: str
    en: str


# --- 고칠 자리 -------------------------------------------------------------------------------------------------------------------------


def list_fix_asks(report: RevisionReportOut, context: HelpContext) -> list[FixAsk]:
    """보고서의 항목에서 물을 자리를 — 종류를 번갈아 고르고(숫자가 많은 문서에서 의심이 밀려나지 않게) 한 조각은 한 번만. 조각으로 뗄 수 없거나, 어느 조각이 어긋났는지 모르거나, 너무 긴 것은 묻지 않는다."""
    groups = [[(group.code, item) for item in group.items] for group in report.groups if group.code in ASK_KINDS]
    asks: dict[tuple[str, str], FixAsk] = {}
    chars = 0
    for code, item in (found for row in zip_longest(*groups) for found in row if found is not None):
        for ask in _read_asks(code, item, context):
            if (ask.block_id, ask.name) not in asks and len(asks) < MAX_ASKS and chars + ask.chars <= MAX_ASK_CHARS:
                asks[(ask.block_id, ask.name)] = ask
                chars += ask.chars
    return list(asks.values())


def _read_asks(code: str, item: ReportItemOut, context: HelpContext) -> Iterable[FixAsk]:
    if item.block_id is None:
        return
    pairs = [(en, ko) for en, ko in _pair_pieces(context.sides, item.block_id) if max(len(en.text), len(ko.text)) <= MAX_PIECE_CHARS]
    if code == "ai_suspect":
        words = {lang: "" if word == EMPTY_VALUE else str(word) for lang, word in (("en", item.args["mine"]), ("ko", item.args["other"]))}
        pairs = pairs if len(pairs) == 1 else [pair for pair in pairs if any(words.values()) and _has_words(pair, words)][:1]
        found = [(en, ko, words, {(span.value, span.label) for word in words.values() for span in read_unit_spans(word)}) for en, ko in pairs]
    else:
        found = [(en, ko, differs, values) for en, ko in pairs for differs, values in [_read_gaps(code, {"en": en.text, "ko": ko.text}, context.sides)] if any(differs.values())]
    for en, ko, differs, values in found:
        reason = item.suspect.note_en if item.suspect is not None else ""
        evidence = _find_evidence(context, item.block_id, values) if values else ()
        yield FixAsk(item.block_id, code, en.name, {"en": en, "ko": ko}, differs, context.clauses.get(item.block_id, ""), reason, tuple(evidence))


def _pair_pieces(sides: Mapping[str, PairSide], block_id: str) -> list[tuple[Segment, Segment]]:
    """두 언어의 같은 자리의 조각들 — 하나씩 맞지 않으면(모양이 다른 표) 빈 것."""
    en, ko = (read_segments(sides[lang], block_id, keeps_labels=True) if block_id in sides[lang].blocks else None for lang in ("en", "ko"))
    return list(zip(en, match_segments(ko, en), strict=True)) if en is not None and ko is not None and is_same_shape(en, ko) else []


def _has_words(pair: tuple[Segment, Segment], words: Mapping[str, str]) -> bool:
    texts = {"en": pair[0].text, "ko": pair[1].text}
    return all(find_word_span(word, " ".join(texts[lang].split())) is not None for lang, word in words.items() if word)


def _read_gaps(code: str, pieces: Mapping[str, str], sides: Mapping[str, PairSide]) -> tuple[dict[str, str], Values]:
    """(언어 → 어긋난 말들, 그 값들). 아이콘 · 주소 속의 수와 링크의 조항 번호는 글의 수가 아니다."""
    texts = {lang: blank_opaque(piece, sides[lang].numbers) for lang, piece in pieces.items()}
    differs: dict[str, str] = {}
    values: Values = set()
    for (lang, text), gaps in zip(texts.items(), find_text_gaps(code, texts["en"], texts["ko"]), strict=True):
        spans = [span for span in read_unit_spans(text) if any(span.start < end and start < span.end for start, end in gaps)]
        differs[lang] = ", ".join(text[span.start : span.end] for span in spans)
        values |= {(span.value, span.label) for span in spans}
    return differs, values


def _find_evidence(context: HelpContext, block_id: str, values: Values) -> Iterable[Mapping[str, str]]:
    """같은 장에서 그 값이 선 다른 문단 — 표의 줄까지. 확인하지 않은 AI 초안은 근거가 아니다."""
    count = 0
    for other, chapter in context.chapters.items():
        if other == block_id or chapter != context.chapters.get(block_id) or not any(_has_value(block, values) for block in _list_settled(context.sides, other)):
            continue
        texts = read_value_excerpts(context.sides, other, values, limit=MAX_EVIDENCE_CHARS)
        yield {"clause": context.clauses.get(other, ""), **{lang: texts[lang].text if lang in texts and not context.sides[lang].blocks[other].ref.is_draft else "" for lang in ("en", "ko")}}
        count += 1
        if count == MAX_EVIDENCE:
            return


def _list_settled(sides: Mapping[str, PairSide], block_id: str) -> list[PairBlock]:
    return [side.blocks[block_id] for side in sides.values() if block_id in side.blocks and not side.blocks[block_id].ref.is_draft]


def _has_value(block: PairBlock, values: Collection[tuple[str, str | None]]) -> bool:
    """단위까지 같은 값이 있나 — "30분"의 근거로 "30 mL"를 싣지 않는다. 단위가 없는 값은 단위 없이 적힌 것만."""
    for text in block.texts.values():
        for value, label in values:
            if label is not None and label in text.units.get(value, ()):
                return True
            if label is None and value not in text.units and any(str(int(number)) == value if number.is_integer() else repr(number) == value for number in text.numbers):
                return True
    return False


def build_correct_payload(report: RevisionReportOut, context: HelpContext, keyed: Mapping[str, FixAsk]) -> dict[str, Any]:
    """correct.md에 보낼 것 — 수들과 많이 모인 조항, 그리고 열쇠를 붙인 자리들."""
    counts = report.counts
    chapters = [
        {"number": row.number, "ko": row.names.get("ko", ""), "en": row.names.get("en", ""), "block": row.block, "warn": row.warn, "suspect": row.suspect}
        for row in report.chapters
        if row.id is not None and row.block + row.warn + row.suspect > 0
    ]
    return {
        "doc_type": context.doc_type,
        "counts": {"block": counts.block, "warn": counts.warn, "suspect": counts.suspect, "total": counts.block + counts.warn + counts.suspect},
        "chapters": chapters[:MAX_CHAPTERS],
        "groups": _list_groups(report, context),
        "items": [
            {
                "key": key, "kind": ASK_KINDS[ask.code], "clause": ask.clause, "en": ask.pieces["en"].text, "ko": ask.pieces["ko"].text,
                "differs_en": ask.differs["en"], "differs_ko": ask.differs["ko"], "reason": ask.reason, "evidence": [dict(one) for one in ask.evidence],
            }
            for key, ask in keyed.items()
        ],
    }


def _list_groups(report: RevisionReportOut, context: HelpContext) -> list[dict[str, Any]]:
    """문제의 종류마다 — 번역이 없는 문단은 어느 언어에 없는지로 가른다(그것이 할 일을 정한다)."""
    rows: list[dict[str, Any]] = []
    for group in report.groups:
        by_lang: dict[str | None, list[ReportItemOut]] = defaultdict(list)
        for item in group.items:
            by_lang[item.lang if group.code == "pair_missing" else None].append(item)
        for lang, items in by_lang.items():
            name = f"paragraph missing in {LANG_NAMES[lang]}" if lang is not None else PROBLEM_NAMES.get(group.code, group.code.replace("_", " "))
            clauses = Counter(context.clauses.get(item.block_id or "", "") for item in items)
            top = [{"clause": clause, "count": count} for clause, count in clauses.most_common() if clause][:MAX_GROUP_CLAUSES]
            rows.append({"kind": name, "severity": group.severity, "count": group.count if len(by_lang) == 1 else len(items), "clauses": top})
    return rows


# --- 용어를 볼 짝 ----------------------------------------------------------------------------------------------------------------------


def list_term_pairs(sides: Mapping[str, PairSide]) -> list[TermPair]:
    """두 언어로 옮겨진 글의 짝 모두, 문서의 차례 — 표는 칸마다, 흐름도는 상자마다. 용어가 정말 그 글에 있는지와 어디에 있는지를 이것으로 본다."""
    en, ko = sides["en"], sides["ko"]
    pairs: list[TermPair] = []
    for block_id, block in en.blocks.items():
        partner = ko.blocks.get(block_id)
        if partner is None or block.kind == "code" or not are_paired(block, partner):
            continue
        texts = {part.name: part.text for part in list_parts(ko, partner)}
        for part in list_parts(en, block):
            korean = texts.get(part.name, "")
            if has_letters(korean, "ko") and has_letters(part.text, "en") and part.text != korean:
                pairs.append(TermPair(block_id, korean, part.text))
    return pairs


def pick_term_pairs(pairs: Sequence[TermPair]) -> list[TermPair]:
    """물을 짝(문서의 차례) — 긴 문서는 다 싣지 못하니 옮긴 말이 갈린 듯한 낱말이 든 것부터: 여러 짝에 나오는데, 그 한국어들에 함께 든 낱말보다 영어들에 함께 든 낱말이 적은 것. 남는 자리는 앞에서부터
    채운다."""
    short = [pair for pair in pairs if len(pair.ko) <= MAX_TERM_TEXT_CHARS and len(pair.en) <= MAX_TERM_TEXT_CHARS]
    korean = [{_strip_particles(word) for word in _HANGUL_WORD_RE.findall(pair.ko) if not word.endswith("다")} for pair in short]  # "-다"로 끝나는 것은 동작이다
    english = [set(fold_words(pair.en)) - _COMMON_WORDS for pair in short]
    places: dict[str, list[int]] = defaultdict(list)
    for at, words in enumerate(korean):
        for word in words:
            places[word].append(at)
    split = [found for found in places.values() if len(found) > 1 and _count_shared(english, found) < _count_shared(korean, found)]
    split.sort(key=lambda found: (-_measure_two_words([english[at] for at in found]), -len(found), found))
    wanted = dict.fromkeys([*(at for found in split for at in found[:MAX_WORD_PAIRS]), *range(len(short))])
    picked: list[int] = []
    chars = 0
    for at in wanted:
        size = len(short[at].ko) + len(short[at].en)
        if chars + size <= MAX_TERMS_CHARS:
            picked.append(at)
            chars += size
    return [short[at] for at in sorted(picked)]


def _count_shared(words: Sequence[set[str]], places: Sequence[int]) -> int:
    return len(set.intersection(*(words[at] for at in places)))


def _measure_two_words(texts: Sequence[set[str]]) -> float:
    """가장 흔한 낱말과, 그것이 없는 글에서 가장 흔한 낱말이 덮는 몫 — 한 용어를 두 가지로 옮겼으면 거의 다이고(media 셋 · medium 둘), "경우" 같은 말이면 낮다."""
    [(first, count)] = Counter(word for text in texts for word in text).most_common(1) or [("", 0)]
    second = Counter(word for text in texts if first not in text for word in text).most_common(1)
    return (count + (second[0][1] if second else 0)) / len(texts)


def _strip_particles(word: str) -> str:
    """끝의 조사를 둘까지 — 두 글자는 남긴다("온도"의 도는 조사가 아니다)."""
    for _ in range(2):
        found = _PARTICLE_RE.search(word)
        if found is None or found.start() < 2:
            break
        word = word[: found.start()]
    return word


def build_terms_payload(context: HelpContext, pairs: Sequence[TermPair]) -> dict[str, Any]:
    return {"doc_type": context.doc_type, "pairs": [{"ko": pair.ko, "en": pair.en} for pair in pairs]}
