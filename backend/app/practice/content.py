"""연습 문서의 글 — 온전한 두 언어 글(texts/*.md) 하나에, 작성자 연습이면 장면마다 할 일을 심는다. 순수: DB 없음.

장면과 여기 심은 것은 짝이다(화면 쪽은 frontend/src/lib/tutorial-scenes.ts) — 하나를 바꾸면 그 장면의 카드도 본다. 심은 것이 검사에 무엇으로 잡히는지는 tests/practice/test_content.py가 진짜 검사로 본다."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.dialect import DRAFT_MARK
from app.documents.models import Lang

PracticeRole = Literal["author", "reviewer"]

_TEXTS_DIR = Path(__file__).resolve().parent / "texts"
DRAFT_BLOCKS = ("b-rdy2", "b-zer2", "b-out3")  # 다른 언어에 넣어 두는 제안된 번역 — 자동 번역이 꺼져 있어도 확인하는 장면이 된다


@dataclass(frozen=True)
class SeededThread:
    """작성자 연습에 미리 와 있는 의견 하나 — 주로 쓰는 언어의 글에 단다."""

    block_id: str
    quote: str
    body: str
    suggestion: str | None = None  # 있으면 수정 제안


# 언어 → (바꿀 글, 심은 글). 주로 쓰는 언어에
_EMPTY_CHAPTER: dict[Lang, tuple[str, str]] = {  # 안내 글이 보이는 빈 장 — 다른 언어에서도 함께 비운다
    "ko": ("저울 사용 교육을 마친 사람만 점검한다. {#b-gen2}\n\n", ""),
    "en": ("Only people trained on the balance do the check. {#b-gen2}\n\n", ""),
}
_TYPED_NUMBER: dict[Lang, tuple[str, str]] = {  # 직접 입력한 번호 — 미리보기에 번호가 두 번 보인다
    "ko": ("## 기준을 벗어난 저울", "## 5.4 기준을 벗어난 저울"),
    "en": ("## Balance outside the limit", "## 5.4 Balance outside the limit"),
}
_WRONG_NUMBER: dict[Lang, tuple[str, str]] = {  # 다른 언어에 — 두 언어의 수가 다르다
    "ko": ("분석용 저울 4대", "분석용 저울 5대"),
    "en": ("the 4 analytical balances", "the 5 analytical balances"),
}
_THREADS: dict[Lang, tuple[SeededThread, ...]] = {
    "ko": (
        SeededThread("b-rdy3", "저울 접시를 닦는다.", "무엇으로 닦는지 필요합니다.", "저울 접시를 부드러운 솔로 닦는다."),
        SeededThread("b-wgt2", "세 번", "세 번의 측정값을 모두 기록하나요?"),
    ),
    "en": (
        SeededThread("b-rdy3", "Clean the pan.", "Please say what to clean it with.", "Clean the pan with a soft brush."),
        SeededThread("b-wgt2", "three times", "Do we record all three readings?"),
    ),
}
_ROUND_MESSAGES: dict[Lang, str] = {
    "ko": "연습용 검토 요청입니다. 5장 절차를 확인해 주세요.",
    "en": "This is a practice review request. Please check chapter 5, Procedures.",
}


def build_texts(role: PracticeRole, lang: Lang) -> dict[Lang, str]:
    """언어 → 원문. lang은 주로 쓰는 언어(화면 언어) — 검토자 연습은 고칠 것이 없는 온전한 글이다."""
    other: Lang = "en" if lang == "ko" else "ko"
    texts: dict[Lang, str] = {each: (_TEXTS_DIR / f"{each}.md").read_text(encoding="utf-8") for each in ("ko", "en")}
    if role == "reviewer":
        return texts
    texts[lang] = _plant(texts[lang], _EMPTY_CHAPTER[lang], _TYPED_NUMBER[lang])
    drafts = [(f"{{#{block_id}}}", f"{{#{block_id}{DRAFT_MARK}}}") for block_id in DRAFT_BLOCKS]
    texts[other] = _plant(texts[other], _EMPTY_CHAPTER[other], _WRONG_NUMBER[other], *drafts)
    return texts


def list_seeded_threads(lang: Lang) -> tuple[SeededThread, ...]:
    return _THREADS[lang]


def get_round_message(lang: Lang) -> str:
    return _ROUND_MESSAGES[lang]


def _plant(text: str, *changes: tuple[str, str]) -> str:
    for old, new in changes:
        if text.count(old) != 1:  # 글만 고치고 심는 것을 잊으면 그 장면이 말없이 비게 된다
            raise ValueError(f"the practice text has {text.count(old)} places for {old!r}, expected 1")
        text = text.replace(old, new)
    return text
