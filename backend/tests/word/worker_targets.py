"""자식 프로세스 시험 대상 — spawn 자식이 새 인터프리터에서 import하므로 모듈 최상위 함수로 둔다(합성 글만 쓴다)."""

import os
import sys
import time
from fractions import Fraction
from typing import NoReturn

from app.word.types import WordLimits, WordRejected

SECRET = "Synthetic secret sentence from the document"


def sleep_forever(data: bytes, limits: WordLimits) -> NoReturn:
    """시간 초과 흉내 — 부모가 끝낼 때까지 돌려주지 않는다."""
    while True:
        time.sleep(60)


def exit_hard(data: bytes, limits: WordLimits) -> NoReturn:
    """결과 없이 죽는 자식 흉내 — 메모리 상한에 걸린 abort · OOM kill과 같은 모양이다."""
    os._exit(3)


def raise_with_text(data: bytes, limits: WordLimits) -> NoReturn:
    """메시지에 문서 글이 든 예외 흉내 — 부모에는 클래스 이름만 넘어와야 한다."""
    raise ValueError(SECRET)


def chatter_then_raise(data: bytes, limits: WordLimits) -> NoReturn:
    """stdout · stderr · 파이썬 로깅에 문서 글을 쏟고 죽는다 — 어느 것도 부모 출력에 나오면 안 된다."""
    import logging

    print(SECRET, file=sys.stderr)
    print(SECRET)
    os.write(2, SECRET.encode())  # 파이썬 밖(C 라이브러리)의 출력과 같은 길
    logging.getLogger("x").critical(SECRET)
    raise RuntimeError(SECRET)


def reject_too_large(data: bytes, limits: WordLimits) -> NoReturn:
    raise WordRejected("too_large", "file", 123)


def return_big(data: bytes, limits: WordLimits) -> bytes:
    return b"x" * 200_000


def return_outsider(data: bytes, limits: WordLimits) -> object:
    """app.word 밖의 클래스를 돌려준다 — 부모는 되살리지 않는다."""
    return Fraction(1, 3)


def return_length(data: bytes, limits: WordLimits) -> int:
    return len(data) + limits.max_zip_entries


def allocate_a_lot(data: bytes, limits: WordLimits) -> int:
    """리눅스 RLIMIT_AS 시험 — 상한(256 MiB)보다 큰 덩어리를 잡는다."""
    return len(bytearray(1024 * 1024 * 1024))
