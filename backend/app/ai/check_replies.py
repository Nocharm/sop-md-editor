"""번역 확인의 답 보기(D80 · D83) — 열쇠마다 판정 한 줄을 읽고, 모델이 말한 다른 낱말이 그 글에 정말 있는지 보고, 까닭을 글로만 남긴다. 답은 남이 쓴 글로 본다: HTML · 링크 ·
보이지 않는 글자를 걸러 화면이 글로 그려도 되게 한다. 순수 — stdlib와 상수만."""

import re
import unicodedata
from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import Any

from app.text_input import has_unstorable_char

PAIR_VERDICTS = ("ok", "meaning", "missing")  # 번역 확인의 판정 — ok도 남겨 두어야 같은 글을 다시 묻지 않는다(표 ai_pair_checks의 CHECK도 이 값)
MAX_NOTE_CHARS = 300  # 까닭 한 문장의 상한 — 모델의 답을 그대로 담지 않고 이만큼에서 자른다
MAX_WORD_CHARS = 200  # 다른 낱말의 상한
_TAG_RE = re.compile(r"</?[A-Za-z!?][^<>]{0,200}>")  # 닫힌 태그만 — "<LOD"처럼 닫히지 않은 꺾쇠는 글이다. 반복에 상한을 둬 긴 답에서도 선형이다
_MARKDOWN_LINK_RE = re.compile(r"!?\[([^\[\]]{0,200})\]\([^()]{0,500}\)")  # [글](주소) → 글
_URL_RE = re.compile(r"(?:[A-Za-z][A-Za-z0-9+.-]{0,20}://|www\.)\S{1,500}", re.IGNORECASE)
_HIDDEN_CATEGORIES = frozenset({"Cc", "Cf", "Zl", "Zp"})  # 제어 글자 · 폭 없는 글자 · 글 방향을 뒤집는 글자 · 줄과 문단 가름


@dataclass(frozen=True)
class ReadVerdict:
    """한 짝의 쓸 수 있는 판정 — verdict가 ok면 나머지는 빈 글."""

    verdict: str
    en: str = ""
    ko: str = ""
    note_en: str = ""
    note_ko: str = ""


def read_check_items(data: Mapping[str, Any], keys: AbstractSet[str]) -> dict[str, Mapping[str, Any]] | None:
    """{"items": [{"key", "verdict", …}]} → 열쇠마다 항목. 보내지 않은 열쇠 · 같은 열쇠 둘 · 객체가 아닌 항목이 하나라도 있으면 None이다 — 항목을 빠뜨리고 다시 매긴 답이라 맞는
    열쇠의 판정도 믿을 수 없고, 부르는 쪽이 모두 다시 묻는다. 빠진 열쇠는 문제가 아니다(그 짝은 안 본 채로 남는다)."""
    items = data.get("items")
    found: dict[str, Mapping[str, Any]] = {}
    for item in items if isinstance(items, list) else []:
        key = item.get("key") if isinstance(item, dict) else None
        key = key.strip().lower() if isinstance(key, str) else None
        if key not in keys or key in found:
            return None
        found[key] = item
    return found


def read_verdict(item: Mapping[str, Any], en: str, ko: str) -> ReadVerdict | None:
    """항목 하나 — 판정이 ok · meaning · missing이 아니면 None(안 본 채로). en · ko는 모델에 보낸 두 글 — 말한 낱말이 거기 없으면 낱말만 버린다. 판정이 ok면 낱말 · 까닭은 읽지 않는다."""
    verdict = item.get("verdict")
    verdict = verdict.strip().lower() if isinstance(verdict, str) else None
    if verdict not in PAIR_VERDICTS:
        return None
    if verdict == "ok":
        return ReadVerdict("ok")
    return ReadVerdict(verdict, find_word(item.get("en"), en), find_word(item.get("ko"), ko), clean_note(item.get("note_en")), clean_note(item.get("note_ko")))


def find_word(word: object, shown: str) -> str:
    """모델이 그 글에서 따왔다는 낱말 — 빈칸을 모아 견줘 정말 있을 때만 쓴다(없으면 빈 글). 길이 상한을 넘는 것 · 저장할 수 없는 글자가 든 것도 버린다.
    영문자 · 숫자로 시작하거나 끝나는 낱말은 그 앞뒤가 영문자 · 숫자(또는 수 안의 소수점)로 이어진 곳에서는 찾은 것으로 안 본다 — "±0.5%"에서 "5%"가 나온 것이 아니다.
    한글은 조사가 붙으니 이어짐을 따지지 않는다."""
    if not isinstance(word, str) or has_unstorable_char(word):
        return ""
    cleaned = " ".join(word.split())
    if not cleaned or len(cleaned) > MAX_WORD_CHARS:
        return ""
    return cleaned if find_word_span(cleaned, " ".join(shown.split())) is not None else ""


def find_word_span(word: str, text: str) -> tuple[int, int] | None:
    """빈칸을 모은 낱말이 빈칸을 모은 글의 어디에 처음 서는지 — 더 긴 영문자 · 숫자 덩이의 한가운데는 아니다. 점검 보고서가 이것으로 칠한다."""
    at = -1
    while (at := text.find(word, at + 1)) != -1:
        if not _is_attached(text, at, at + len(word)):
            return at, at + len(word)
    return None


def _is_attached(text: str, start: int, end: int) -> bool:
    """찾은 자리가 더 긴 영문자 · 숫자 덩이의 한가운데인가."""
    first, last = text[start], text[end - 1]
    if _is_ascii_alnum(first) and start > 0:
        before = text[start - 1]
        if _is_ascii_alnum(before) or (before in ".," and start > 1 and text[start - 2].isdigit() and first.isdigit()):
            return True
    return _is_ascii_alnum(last) and end < len(text) and _is_ascii_alnum(text[end])


def _is_ascii_alnum(char: str) -> bool:
    return char.isascii() and char.isalnum()


def find_shifted(items: Mapping[str, Mapping[str, Any]], texts: Mapping[str, tuple[str, str]], *, has_missing: bool) -> bool:
    """판정이 한 칸 밀린 답인가 — 의심 항목이 말한 낱말이 하나도 제 짝의 글(texts[열쇠] = (영어, 한국어))에 없고, (빠진 열쇠가 있거나 그 낱말이 같은 물음의 다른 짝 글에 있으면) 밀린 것으로 본다.
    하나를 빠뜨리고 판정을 한 칸씩 앞당겨 적은 답이 이렇게 보인다. 낱말 없이 의심만 말한 항목은 따지지 않는다(그것만으로는 어긋났는지 모른다)."""
    for key, item in items.items():
        verdict = item.get("verdict")
        if not isinstance(verdict, str) or verdict.strip().lower() not in ("meaning", "missing"):
            continue
        said = [(item.get(field), at) for at, field in enumerate(("en", "ko")) if isinstance(item.get(field), str) and item[field].strip()]
        if not said or any(find_word(word, texts[key][at]) for word, at in said):
            continue
        if has_missing or any(find_word(word, other[at]) for other_key, other in texts.items() if other_key != key for word, at in said):
            return True
    return False


def clean_note(note: object) -> str:
    """까닭 한 문장을 글로만 — 긴 답은 먼저 자르고(정규식이 긴 글에서 느려지지 않게), 닫힌 HTML 태그 · 링크 · 주소 · 보이지 않는 글자를 걷고 빈칸을 모은 뒤 길이 상한에서 자른다.
    저장할 수 없는 글자(짝 없는 서로게이트 · NUL)가 든 글은 통째로 버린다."""
    if not isinstance(note, str):
        return ""
    note = note[: MAX_NOTE_CHARS * 4]  # 걷고 나면 줄어드니 상한의 몇 배까지는 읽는다
    if has_unstorable_char(note):
        return ""
    text = _URL_RE.sub(" ", _MARKDOWN_LINK_RE.sub(r"\1", _TAG_RE.sub(" ", note)))
    text = "".join(" " if unicodedata.category(char) in _HIDDEN_CATEGORIES else char for char in text)
    return " ".join(text.split())[:MAX_NOTE_CHARS]
