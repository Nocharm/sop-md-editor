"""그 언어로 쓰이지 않은 글 알아내기(D82 pair_wrong_lang) — 영어 사본을 만든 뒤 원래 언어(한국어)를 고치면 영어 쪽에 남은 옛 한국어는
"글이 같음"에도 안 걸리고 번역도 안 된 채 얼린다(D23). 글자만 보는 규칙이라 AI 없이 돈다. 순수 — stdlib만.
호출하는 쪽이 "두 글이 서로 다른" 짝에만 부른다(글이 똑같으면 pair_same_text가 맡는다)."""

import re
import unicodedata
from collections.abc import Sequence

_HANGUL_CHARS = "가-힣ㄱ-ㅎㅏ-ㅣ"  # 완성형 음절 · 자모 — 옛 한글 자모는 쓰지 않는다
_HANGUL_WORD_RE = re.compile(f"[{_HANGUL_CHARS}]{{2,}}")  # 한글 낱말 — 한 글자("을")는 낱말로 안 친다
_HANGUL_RE = re.compile(f"[{_HANGUL_CHARS}]")
_LATIN_RE = re.compile("[A-Za-z]")
_LATIN_WORD_RE = re.compile(r"[A-Za-z]{2,}")
_ENGLISH_WORD_RE = re.compile(r"(?<![A-Za-z])[A-Z]?[a-z]{2,}(?![A-Za-z])")  # 보통 영어 낱말 꼴 — mM · pH · NaCl · HCl 같은 단위와 화학식은 이 꼴이 아니다
_CAPS_WORD_RE = re.compile(r"(?<![A-Za-z])[A-Z]{6,}(?![A-Za-z])")  # 모두 대문자로 쓴 낱말(WARNING) — 여섯 글자부터: 그보다 짧으면 대개 약어다(HPLC · ELISA)
_UNIT_WORDS = frozenset("ml ul mg ug ng kg min mins hr hrs sec secs rpm psi psig bar kpa mpa mm cm nm um ph ppm ppb cfu mol".split())  # 낱말로 세지 않는 단위
MIN_LATIN_WORDS = 3  # 한국어 쪽에 한글 없이 이만큼 이상의 영어 낱말이 있으면 번역이 안 된 글 — 올리면 짧은 글을 놓치고, 내리면 장비 · 약어 이름이 걸린다


def has_untranslated_row(rows: Sequence[str]) -> bool:
    """영어 쪽 표 — 한글 낱말이 있는데 영어 낱말(단위 빼고, 약어 포함)이 하나도 없는 줄이 있는가. 표 전체의 한글 몫으로 보면 장비 · 시약 · 문서
    번호가 많은 표가 통째로 번역 안 된 채 지나갔고, 두 언어를 함께 적은 표(용어 | Term)는 줄마다 영어 낱말이 있어 걸리지 않는다."""
    return any(_HANGUL_WORD_RE.search(row) and not _has_latin_word(row) for row in map(_compose, rows))


def _has_latin_word(text: str) -> bool:
    return any(word.lower() not in _UNIT_WORDS for word in _LATIN_WORD_RE.findall(text))


def _compose(text: str) -> str:
    """자모로 풀린 한글(맥에서 온 글)을 음절로 — 풀린 채면 한글로 안 보인다."""
    return text if text.isascii() else unicodedata.normalize("NFC", text)


def _list_english_words(text: str) -> list[str]:
    return [word for word in _ENGLISH_WORD_RE.findall(text) if word.lower() not in _UNIT_WORDS]


def is_mostly_wrong_lang(text: str, lang: str) -> bool:
    """글자의 절반 넘게 다른 언어인가(D78) — 한글 글자와 보통 꼴 영어 낱말의 글자를 견준다. 약어 · 단위 · 화학식은 두 언어가 그대로 같이 써서 어느 쪽으로도 세지 않는다
    (세면 "SOP-QA-001에 따라 HPLC를 세척한다"가 반쯤 옮긴 글로 보인다)."""
    text = _compose(text)
    hangul, english = len(_HANGUL_RE.findall(text)), sum(map(len, _list_english_words(text)))
    return hangul > english if lang == "en" else english > hangul


def has_translatable_text(text: str, lang: str) -> bool:
    """`lang`으로 옮길 글자가 있는가 — en: 한글이 있음. ko: 한글이 없고 보통 꼴이나 여섯 글자 넘는 대문자 영어 낱말이 있음. "10" · "mg" · "N/A" · "HPLC" ·
    "SOP-QA-001"은 두 언어가 같다."""
    text = _compose(text)
    if lang == "en":
        return _HANGUL_RE.search(text) is not None
    return _HANGUL_RE.search(text) is None and (bool(_list_english_words(text)) or _CAPS_WORD_RE.search(text) is not None)


def has_letters(text: str, lang: str) -> bool:
    """`lang`의 글자가 하나라도 있는가 — en은 로마자, ko는 한글."""
    return (_LATIN_RE if lang == "en" else _HANGUL_RE).search(_compose(text)) is not None


def is_wrong_lang_text(text: str, lang: str) -> bool:
    """이 글이 `lang`(en · ko)으로 쓰이지 않은 듯한가(영어 쪽 표는 has_untranslated_row로). en: 한글 낱말이 있음, 또는 한글은 한 글자뿐인데 로마자가
    없음("예" · "끝" — 흐름도의 짧은 글). ko: 한글이 하나도 없는데 보통 영어 낱말이 `MIN_LATIN_WORDS` 이상 — SOP · QA · GMP 같은 약어, 문서 번호, 단위,
    화학식은 낱말로 안 센다."""
    text = _compose(text)
    if lang == "en":
        return _HANGUL_WORD_RE.search(text) is not None or (_HANGUL_RE.search(text) is not None and _LATIN_RE.search(text) is None)
    if lang == "ko":
        if _HANGUL_RE.search(text):
            return False
        return len(_list_english_words(text)) >= MIN_LATIN_WORDS
    return False
