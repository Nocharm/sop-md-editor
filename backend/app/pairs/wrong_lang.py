"""그 언어로 쓰이지 않은 글 알아내기(D82 pair_wrong_lang) — 영어 사본을 만든 뒤 원래 언어(한국어)를 고치면 영어 쪽에 남은 옛 한국어는
"글이 같음"에도 안 걸리고 번역도 안 된 채 얼린다(D23). 글자만 보는 규칙이라 AI 없이 돈다. 순수 — stdlib만.
호출하는 쪽이 "두 글이 서로 다른" 짝에만 부른다(글이 똑같으면 pair_same_text가 맡는다)."""

import re

_HANGUL_CHARS = "가-힣ㄱ-ㅎㅏ-ㅣ"  # 완성형 음절 · 자모 — 옛 한글 자모는 쓰지 않는다
_HANGUL_WORD_RE = re.compile(f"[{_HANGUL_CHARS}]{{2,}}")  # 한글 낱말 — 한 글자("을")는 낱말로 안 친다
_HANGUL_RE = re.compile(f"[{_HANGUL_CHARS}]")
_LETTER_RE = re.compile(r"[^\W\d_]")
_LATIN_WORD_RE = re.compile(r"[A-Za-z]{2,}")
MIN_LATIN_WORDS = 3  # 한국어 쪽에 한글 없이 이만큼 이상의 영어 낱말이 있으면 번역이 안 된 글 — 올리면 짧은 글을 놓치고, 내리면 장비 · 약어 이름이 걸린다
MIN_TABLE_HANGUL_SHARE = 0.5  # 영어 쪽 표는 글자의 이 몫을 넘게 한글일 때만 — 두 언어를 함께 적은 표(용어 | Term)는 한글이 절반을 넘지 않는다


def is_wrong_lang_text(text: str, lang: str, *, is_table: bool = False) -> bool:
    """이 글이 `lang`(en · ko)으로 쓰이지 않은 듯한가. en: 한글 낱말이 있음(표는 글자의 절반 넘게 한글일 때만).
    ko: 한글이 하나도 없는데 소문자가 든 영어 낱말이 `MIN_LATIN_WORDS` 이상 — SOP · QA · GMP 같은 약어 · 문서 번호는 낱말로 안 센다."""
    if lang == "en":
        if not _HANGUL_WORD_RE.search(text):
            return False
        return not is_table or _get_hangul_share(text) > MIN_TABLE_HANGUL_SHARE
    if lang == "ko":
        if _HANGUL_RE.search(text):
            return False
        words = [word for word in _LATIN_WORD_RE.findall(text) if not word.isupper()]
        return len(words) >= MIN_LATIN_WORDS
    return False


def _get_hangul_share(text: str) -> float:
    letters = len(_LETTER_RE.findall(text))
    return len(_HANGUL_RE.findall(text)) / letters if letters else 0.0
