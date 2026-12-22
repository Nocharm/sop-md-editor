"""번역 확인의 답 보기(D80 · D83) — 열쇠마다 판정 한 줄을 읽고, 모델이 말한 다른 낱말이 그 글에 정말 있는지 보고, 까닭을 글로만 남긴다. 답은 남이 쓴 글로 본다: HTML · 링크 ·
보이지 않는 글자를 걸러 화면이 글로 그려도 되게 한다. 순수 — stdlib와 상수만."""

import re
import unicodedata
from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import Any

PAIR_VERDICTS = ("ok", "meaning", "missing")  # 번역 확인의 판정 — ok도 남겨 두어야 같은 글을 다시 묻지 않는다(표 ai_pair_checks의 CHECK도 이 값)
MAX_NOTE_CHARS = 300  # 까닭 한 문장의 상한 — 모델의 답을 그대로 담지 않고 이만큼에서 자른다
MAX_WORD_CHARS = 200  # 다른 낱말의 상한
_TAG_RE = re.compile(r"</?[A-Za-z!?][^>]*>?")  # 닫는 꺾쇠가 없는 끊긴 태그도 — "<a href=" 뒤를 글로 남기지 않는다
_MARKDOWN_LINK_RE = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")  # [글](주소) → 글
_URL_RE = re.compile(r"(?:[A-Za-z][A-Za-z0-9+.-]*://|www\.)\S+", re.IGNORECASE)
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
    """모델이 그 글에서 따왔다는 낱말 — 빈칸을 모아 견줘 정말 있을 때만 쓴다(없으면 빈 글). 길이 상한을 넘는 것도 버린다."""
    if not isinstance(word, str):
        return ""
    cleaned = " ".join(word.split())
    return cleaned if cleaned and len(cleaned) <= MAX_WORD_CHARS and cleaned in " ".join(shown.split()) else ""


def clean_note(note: object) -> str:
    """까닭 한 문장을 글로만 — HTML 태그 · 링크 · 주소 · 보이지 않는 글자를 걷고 빈칸을 모은 뒤 길이 상한에서 자른다."""
    if not isinstance(note, str):
        return ""
    text = _URL_RE.sub(" ", _MARKDOWN_LINK_RE.sub(r"\1", _TAG_RE.sub(" ", note)))
    text = "".join(" " if unicodedata.category(char) in _HIDDEN_CATEGORIES else char for char in text)
    return " ".join(text.split())[:MAX_NOTE_CHARS]
