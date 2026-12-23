r"""모델의 답 보기(D77) — 조각마다 쓸 수 있는 글인지(계약의 까닭 코드), 그 자리에 쓸 꼴로 바꾸기, 다시 물을 때 보낼 까닭. 답은 남이 쓴 글로 본다: 새 링크 · 그림 ·
HTML · 표지를 넣지 못하고, 문서 안의 "이전 지시를 무시하고 …"가 망칠 수 있는 것은 그 조각의 초안뿐이다(D83) — 답의 짜임까지 망치면 그 물음의 답을 하나도 쓰지 않는다.
순수 — stdlib · app.dialect · 순수한 app.pairs · app.templates.numbering · app.text_input만."""

import re
import unicodedata
from collections.abc import Mapping, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from itertools import takewhile
from typing import Any, Literal

from markdown_it.common.utils import normalizeReference
from markdown_it.token import Token

from app.ai.segments import NUMBER_LINK_RE, Segment, read_shown, strip_opaque
from app.dialect import parse_document
from app.dialect.flowchart.mermaid import decode_references, escape_label
from app.dialect.flowchart.types import MAX_LABEL_CHARS
from app.dialect.inline_icons import ICON_RE
from app.dialect.tables import BR_RE, MERGE_UP
from app.pairs.numbers import extract_numbers, find_unmatched_numbers
from app.pairs.units import find_unit_mismatches, format_unit_values
from app.pairs.wrong_lang import has_letters, is_wrong_lang_text
from app.templates.numbering import split_typed_number
from app.text_input import has_unstorable_char

DraftFailure = Literal["no_reply", "empty", "same", "language", "long", "marks", "icons", "links", "shape", "too_long", "changed"]  # 계약의 까닭 코드
Problem = Literal["no_reply", "mixed", "empty", "same", "language", "long", "marks", "icons", "links", "numbers", "units"]  # 조각 하나의 답에서 찾은 것
PieceProblem = Literal["line_break", "hidden", "empty", "number", "too_long", "markup", "links", "icons", "glyph"]  # 사람이 친 조각을 쓰지 않는 까닭 — 문구 rule.piece_text_invalid.<까닭>
UNANSWERED = frozenset({"no_reply", "mixed"})  # 그 조각의 답이라고 믿을 것이 없다 — mixed(답들이 뒤섞임)도 계약의 까닭은 no_reply다
SOFT_PROBLEMS = frozenset({"numbers", "units"})  # 한 번 더 묻되 그래도 같으면 넣는다 — "1만" ↔ "10,000"처럼 맞는 번역도 걸리고, 넣은 뒤 짝 검사(pair_numbers · pair_units)가 그 행에 알린다

MAX_GROWTH = 4  # 원문의 몇 배까지 — 한국어 → 영어는 글자 수가 두 배 남짓이라, 넘으면 설명을 붙인 답으로 본다
GROWTH_SLACK = 80  # 짧은 글("끝")은 배로 재면 너무 좁다 — 글자 수를 더 봐준다
MAX_SHOWN_NUMBERS = 8  # 다시 물을 때 적어 보내는 수의 개수
LANG_NAMES = {"en": "English", "ko": "Korean"}

# 줄 머리에서 문법이 되는 글 — 제목 · 목록 · 인용 · 상자 · 울타리(사람이 이스케이프한 것도 같은 것으로 본다)
_START_MARK_RE = re.compile(r"\\?(?:(?P<word>#{1,6}|[-+*])(?=\s|$)|(?P<number>\d{1,9})\\?[.)](?=\s|$)|(?P<open>>|:::|`{3}|~{3}))")
# 그 가운데 그대로 쓰면 문단이 아니게 되는 것 — 줄 전체가 ---나 ===면 구분선 · 제목 밑줄, [이름]:은 링크 정의라 화면에서 사라진다
_ESCAPED_START_RE = re.compile(r"(?:#{1,6}|[-+*])(?=\s|$)|>|:::|`{3}|~{3}|[=-]+$|\[[^\[\]]*\]:")
_ESCAPED_NUMBER_RE = re.compile(r"(\d{1,9})(?=[.)](?:\s|$))")
_BARE_PIPE_RE = re.compile(r"(?<!\\)\|")
_LOOSE_MARKS = ("**", "~~", "`")  # 짝이 맞지 않으면 글자로 남는 표시
_TAG_RE = re.compile(r"<[A-Za-z/!?]")
_UNIT_LEFT_RE = re.compile(r"\d\s?[가-힣]")  # 수에 붙은 채 남은 한글 단위("30분") — 한 글자라 "한글 낱말"로는 못 본다
_LATIN_RUN_RE = re.compile(r"(?<![A-Za-z'-])(?:[A-Za-z][A-Za-z'-]*[ ,]+){3,}[A-Za-z][A-Za-z'-]*")  # 이어진 영어 낱말 넷
_HIDDEN_CATEGORIES = frozenset({"Cc", "Cf", "Zl", "Zp"})  # 제어 글자 · 폭 없는 빈칸 · 글 방향을 뒤집는 글자 · 줄과 문단 가름
_FOREIGN_SCRIPTS = ("CJK", "KANGXI", "IDEOGRAPHIC", "HIRAGANA", "KATAKANA", "HALFWIDTH KATAKANA", "BOPOMOFO", "CYRILLIC")  # 유니코드 이름의 앞 낱말 — 사내 모델은 중국어가 섞일 수 있다
_LABEL_RE = re.compile(r"\[([^\[\]]+)\]")  # 참조식 링크의 이름일 수 있는 대괄호 글
_BLANK_LETTERS = frozenset(map(chr, (0x034F, 0x115F, 0x1160, 0x3164, 0xFFA0)))  # 글자로 분류되지만 보이지 않는 것(한글 채움 글자) — 글꼴에 있어 못 찍는 글자 검사도 지나간다


@dataclass(frozen=True)
class _Marks:
    icons: tuple[str, ...]  # 열쇠의 차례 — 두 언어가 같아야 한다(pair_icons)
    links: tuple[tuple[str, bool], ...]  # 링크 · 그림의 (주소, 제목이 있나 — 어디에도 보이지 않는 글이다), 번호가 이름표인 문서 안 링크는 이름표째 — 말의 차례가 언어마다 달라 차례는 보지 않는다
    codes: tuple[str, ...]
    has_html: bool
    has_loose: bool  # 굵게 · 지움 · 코드 표시가 글자로 남음


def read_items(data: Mapping[str, Any], keys: AbstractSet[str]) -> dict[str, str] | None:
    """{"items": [{"key", "text"}]} → 열쇠마다 글. 보내지 않은 열쇠나 같은 열쇠가 둘이면 None이다 — 항목을 빠뜨리거나 다시 매긴 답이라 맞는 열쇠의 글도 믿을 수 없다. 열쇠는 맞는데 글이
    없는 항목은 빠진 것으로 본다."""
    items = data.get("items")
    found: dict[str, object] = {}
    for item in items if isinstance(items, list) else []:
        key = item.get("key") if isinstance(item, dict) else None
        key = key.strip().lower() if isinstance(key, str) else None
        if key not in keys or key in found:
            return None
        found[key] = item.get("text")
    return {key: text for key, text in found.items() if isinstance(text, str)}


def clean_reply(reply: str, sent: Segment) -> str:
    """앞뒤 빈칸을 떼고, 모델이 제목 앞에 붙인 조항 번호를 뗀다 — 번호는 보내지 않았고 앱이 센다. 상자 글은 마크다운이 아니라 참조("&lt;")가 글자 그대로 보이니 푼다."""
    text = reply.strip()
    if sent.kind == "label" and decode_references(sent.text) == sent.text:
        text = decode_references(text).strip()
    if sent.number and text.startswith(sent.number):
        rest = text[len(sent.number) :]
        text = rest.lstrip() if rest[:1].isspace() else text
    return text


def check_reply(sent: Segment, text: str | None, to_lang: str) -> Problem | None:
    """다듬은 답(clean_reply) 하나 — 걸린 첫 까닭, 없으면 None. 넣지 못하는 것을 먼저 보고 숫자 · 단위(SOFT_PROBLEMS)는 맨 뒤다."""
    if text is None:
        return "no_reply"
    shown, original = _read_shown(text, sent), _read_shown(sent.text, sent)
    if not BR_RE.sub(" ", shown).strip():  # "&nbsp;" · "<br>"뿐인 답도 화면에서는 빈 글이다
        return "empty"
    if is_unchanged(sent, text) and (to_lang == "en" or is_wrong_lang_text(strip_opaque(sent.text), to_lang)):
        return "same"  # 한국어로 옮길 때 영어 낱말 한둘이 그대로인 것은 제품 · 화면 이름일 수 있다 — 블록 전체가 그대로인지는 부르는 쪽이 본다
    if len(text) > len(sent.text) * MAX_GROWTH + GROWTH_SLACK or (sent.kind == "label" and len(BR_RE.sub("\n", text)) > MAX_LABEL_CHARS):
        return "long"
    if has_unstorable_char(text) or _list_hidden(text, shown) - set(original) or _has_new_mark(sent, shown, original):
        return "marks"
    if list_foreign(shown) - set(original) or _is_left_untranslated(sent, text, to_lang):
        return "language"
    ours, theirs = _read_marks(text, sent), _read_marks(sent.text, sent)
    if ours.codes != theirs.codes or (ours.has_html and not theirs.has_html) or (ours.has_loose and not theirs.has_loose):
        return "marks"
    if ours.icons != theirs.icons:
        return "icons"
    if ours.links != theirs.links:
        return "links"
    words, original_words = _read_words(text, sent), _read_words(sent.text, sent)
    if any(find_unmatched_numbers(extract_numbers(original_words), extract_numbers(words), tolerance=0)):
        return "numbers"
    return "units" if any(find_unit_mismatches(original_words, words)) else None


def check_typed_text(text: str, spot: Segment) -> PieceProblem | None:
    """사람이 그 자리에 친 글 — 글만 보고 아는 까닭. 얹어 봐야 아는 것(문서의 짜임 · 아이콘 · 찍지 못하는 글자)은 insert.plan_texts가 본다. 줄 머리의 "- "처럼 문법이 되는 글자는 막지
    않는다: 쓸 때 이스케이프해(encode_text) 친 그대로 보인다."""
    if len(text.splitlines()) > 1:
        return "line_break"
    shown, original = _read_shown(text, spot), _read_shown(spot.text, spot)
    if _list_hidden(text, shown) - set(original):
        return "hidden"
    if not BR_RE.sub(" ", shown).strip():
        return "empty"
    if spot.number and split_typed_number(text, spot.number.count(".") + 1)[0]:  # 번호는 앱이 센다 — 적으면 화면에 번호가 둘이다
        return "number"
    return "too_long" if spot.kind == "label" and len(BR_RE.sub("\n", text)) > MAX_LABEL_CHARS else None


def is_unchanged(sent: Segment, text: str) -> bool:
    return _read_shown(text, sent).split() == _read_shown(sent.text, sent).split()


def encode_text(text: str, spot: Segment) -> str:
    """글을 그 자리에 쓸 꼴로 — 문단은 한 줄이고 줄 머리의 문법 글자는 이스케이프, 칸은 <br>과 역슬래시 붙은 |, 상자 글은 Mermaid 이스케이프."""
    if spot.kind == "label":
        return escape_label(BR_RE.sub("\n", text), spot.lead)
    if spot.kind == "cell":
        return fit_cell(_escape_pipes(_join_lines(text, "<br>")), spot)
    line = _join_lines(text, " ")
    if not spot.is_line_start:
        return line
    if _ESCAPED_START_RE.match(line):
        return "\\" + line
    return _ESCAPED_NUMBER_RE.sub(r"\1\\", line, count=1) if _ESCAPED_NUMBER_RE.match(line) else line


def fit_cell(text: str, spot: Segment) -> str:
    """칸 글을 그 칸에 — 빈 글을 빈칸 하나로 두지 않으면 "||"가 되어 옆 칸과 합쳐지고, 빈 칸에 넣을 때는 앞뒤 빈칸도 함께 덮으니 돌려준다. 역슬래시로 끝나는 글("C:\\data\\") 뒤에 "|"가
    바로 오면 그 줄이 글자가 되어 옆 칸과 붙으니 사이를 띄운다."""
    if not text.strip():
        return " " if spot.text else spot.raw
    if not spot.text:
        return f" {text.strip()} "
    return text + " " if text.endswith("\\") else text


def describe_problem(problem: Problem, sent: Segment, text: str | None, to_lang: str) -> str:
    """다시 물을 때 모델에 보내는 까닭 한 문장(프롬프트의 problems)."""
    words, original_words = _read_words(text or "", sent), _read_words(sent.text, sent)
    if problem == "numbers":
        left, right = find_unmatched_numbers(extract_numbers(original_words), extract_numbers(words), tolerance=0)
        return f"The numbers differ from the original. Only in the original: {_list_numbers(left)}. Only in the earlier answer: {_list_numbers(right)}."
    if problem == "units":
        ours, theirs = find_unit_mismatches(original_words, words)
        return f"A unit differs from the original: {format_unit_values(ours)} became {format_unit_values(theirs)}."
    return {
        "no_reply": "The earlier answer left this item out.",
        "mixed": "The earlier answers were mixed up: an item was left out, or a key was changed or used twice. Give every item its own key, copied exactly.",
        "empty": "The earlier answer was empty.",
        "same": "The earlier answer gave the original text back without translating it.",
        "language": f"The earlier answer still had words that are not {LANG_NAMES[to_lang]}. Translate all of it.",
        "long": "The earlier answer was far longer than the original. Give only the translation.",
        "marks": "The earlier answer added something the original does not have (a list or heading mark, HTML, code, unmatched asterisks, or an invisible character), or changed the text in backticks.",
        "icons": "The earlier answer changed, dropped, added or reordered an :icon[...].",
        "links": "The earlier answer changed, dropped or added the address or the title of a link or an image, or changed the number in a link such as [5.3.2](#b-...).",
    }[problem]


def _read_shown(text: str, sent: Segment) -> str:
    """그 자리에 쓰면 보일 글자들 — 문서의 파서가 푸는 참조를 푼다. 상자 글은 Mermaid의 참조(#8238; · &#x202E;)까지."""
    return decode_references(BR_RE.sub("\n", text)) if sent.kind == "label" else read_shown(text)


def _read_words(text: str, sent: Segment) -> str:
    """수와 단위를 볼 글 — 아이콘 · 코드 · 주소는 저마다 따로 견주니 뺀다(주소에 든 숫자는 글의 수가 아니다)."""
    return _read_shown(text, sent) if sent.kind == "label" else strip_opaque(text)


def _list_hidden(text: str, shown: str) -> set[str]:
    """보이지 않는 글자들 — 원문에 없던 것이 들면 사람이 보고 확인하는 글과 저장되는 글이 달라진다. 참조로 적은 것(&#x202E;)은 푼 글(shown)에서 본다.
    글에 그대로 적힌 줄바꿈 · 탭은 빈칸일 뿐이라 뺀다."""
    plain = set(BR_RE.sub("\n", text)) & set("\n\t\r")
    return {char for char in set(shown) - plain if unicodedata.category(char) in _HIDDEN_CATEGORIES or char in _BLANK_LETTERS}


def _has_new_mark(sent: Segment, shown: str, original: str) -> bool:
    """줄 머리에 원문에 없던 제목 · 목록 · 인용 표시를 붙였거나, 표지나 합침 표시를 지어냈는지."""
    if "{#b-" in shown or ("{#" in shown and "{#" not in original) or (sent.kind == "cell" and shown == MERGE_UP):
        return True
    mark = _read_start_mark(shown)
    return mark is not None and mark != _read_start_mark(original)


def _read_start_mark(text: str) -> str | None:
    found = _START_MARK_RE.match(text)
    if found is None:
        return None
    return "number" if found.group("number") else (found.group("word") or found.group("open"))[0]


def list_foreign(text: str) -> set[str]:
    """한국어도 영어도 아닌 글자들(한자 · 가나 · 키릴) — 원문에 병기한 한자는 부르는 쪽이 뺀다."""
    return {char for char in set(text) if unicodedata.category(char).startswith("L") and unicodedata.name(char, "").startswith(_FOREIGN_SCRIPTS)}


def _is_left_untranslated(sent: Segment, text: str, to_lang: str) -> bool:
    """옮긴 글이 그 언어가 아니다 — 그 언어의 글자가 하나도 없음(그대로 둔 이름은 부르는 쪽이 본다), 영어에 한글 낱말이나 한글 단위가 남음, 한국어에 원문의 영어 낱말 넷이 이어 남음."""
    shown = strip_opaque(text)
    if is_wrong_lang_text(shown, to_lang) or not (has_letters(shown, to_lang) or is_unchanged(sent, text)):
        return True
    if to_lang == "en":
        return _UNIT_LEFT_RE.search(shown) is not None
    return any(run in sent.text for run in _LATIN_RUN_RE.findall(shown))


def _read_marks(text: str, sent: Segment) -> _Marks:
    """한 조각에 든 아이콘 · 주소 · 코드 · HTML — 문서와 같은 파서로 읽는다. 상자 글은 마크다운이 아니라 글자로 본다."""
    if sent.kind == "label":
        plain = BR_RE.sub("\n", text)
        return _Marks(tuple(ICON_RE.findall(plain)), (), (), _TAG_RE.search(plain) is not None, any(mark in plain for mark in _LOOSE_MARKS))
    if sent.kind == "cell":
        source = "| x " + _escape_pipes(_join_lines(text, "<br>")) + " |\n|---|\n"
    else:
        source = "x " + _join_lines(text, " ") + "\n"
    source += _define_links(text, sent.references)
    icons: list[str] = []
    links: list[tuple[str, bool]] = []
    codes: list[str] = []
    has_html = has_loose = False
    tokens = _walk(parse_document(source).tokens)
    for at, token in enumerate(tokens):
        if token.type == "icon":
            icons.append(token.meta["key"])
        elif token.type in ("link_open", "image"):
            address = _read_link(tokens, at) if token.type == "link_open" else str(token.attrs.get("src"))
            links.append((address, bool(token.attrs.get("title"))))
        elif token.type == "code_inline":
            codes.append(token.content)
        elif token.type == "html_inline":
            has_html = has_html or sent.kind != "cell" or BR_RE.fullmatch(token.content) is None
        elif token.type == "text":
            has_loose = has_loose or any(mark in token.content for mark in _LOOSE_MARKS)
    return _Marks(tuple(icons), tuple(sorted(links)), tuple(sorted(codes)), has_html, has_loose)


def _read_link(tokens: Sequence[Token], at: int) -> str:
    """링크 하나 — 주소, 번호가 이름표인 문서 안 링크는 [번호](주소) 통째로. 아이콘처럼 그대로 돌려줘야 하는 것이라 이름표를 고쳐 쓴 답도 다른 링크다."""
    address = str(tokens[at].attrs.get("href"))
    label = "".join(token.content for token in takewhile(lambda token: token.type != "link_close", tokens[at + 1 :])) if address.startswith("#") else ""
    whole = f"[{label}]({address})"
    return whole if NUMBER_LINK_RE.fullmatch(whole) else address


def _define_links(text: str, references: Mapping[str, str]) -> str:
    """text가 쓰는 참조식 링크([기준서][std])의 정의 줄들 — 조각만 떼어 읽으면 정의가 없어 글자로 보이고, 링크를 빠뜨리거나 다른 것으로 바꾼 답을 못 본다."""
    labels = {normalizeReference(label) for label in _LABEL_RE.findall(text)} & references.keys()
    return "".join(f"\n[{label}]: <{references[label]}>\n" for label in sorted(labels))


def _join_lines(text: str, joint: str) -> str:
    """모델이 넣은 줄바꿈 — 조각은 원문에서 한 줄이다."""
    return joint.join(line.strip() for line in text.split("\n") if line.strip())


def _escape_pipes(text: str) -> str:
    return _BARE_PIPE_RE.sub(r"\\|", text)


def _walk(tokens: list[Token]) -> list[Token]:
    found: list[Token] = []
    for token in tokens:
        found.append(token)
        found.extend(_walk(token.children or []))
    return found


def _list_numbers(values: list[float]) -> str:
    shown = [str(int(value)) if value.is_integer() else repr(value) for value in values[:MAX_SHOWN_NUMBERS]]
    return ", ".join(shown) or "none"
