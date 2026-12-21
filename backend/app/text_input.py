"""API 경계의 글 입력 — DB에 담지 못하는 글자(NUL · 짝 없는 서로게이트)는 422로 막고, 원문 한도를 둔다."""
# 출처: sop-archivist backend/app/sop/schemas.py · app/sop/segment.py has_unstorable_char (2026-12-21 복사 후 수정)

import re
from typing import Annotated

from pydantic import AfterValidator

MAX_SOURCE_CHARS = 500_000  # 원문 한 벌의 글자 수 한도(D19) — 100쪽 SOP ≈ 200,000자의 2.5배, 줄이면 긴 문서 저장이 422

# Postgres text에 못 넣는 글자 — NUL, 그리고 UTF-8로 인코딩되지 않아 드라이버 오류에 글이 통째로 실리는 서로게이트.
# 파이썬 str 안의 서로게이트는 언제나 짝이 없다(JSON의 짝 이스케이프는 읽을 때 한 글자로 합쳐진다).
_UNSTORABLE_RE = re.compile("[\x00\ud800-\udfff]")


def has_unstorable_char(text: str) -> bool:
    return _UNSTORABLE_RE.search(text) is not None


def _reject_unstorable(value: str) -> str:
    # 메시지에 값을 싣지 않는다 — 422 본문과 로그로 원문이 되돌아가지 않게
    if has_unstorable_char(value):
        raise ValueError("text must not contain NUL or surrogate characters")
    return value


StoredText = Annotated[str, AfterValidator(_reject_unstorable)]
