"""자식 프로세스 시험 대상 — spawn 자식이 새 인터프리터에서 import하므로 모듈 최상위 함수로 둔다(합성 글만 쓴다)."""

import os
import pickle
import sys
import time
from fractions import Fraction
from multiprocessing.connection import Connection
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
    """허용 목록 밖의 클래스를 돌려준다 — 부모는 되살리지 않는다."""
    return Fraction(1, 3)


def return_length(data: bytes, limits: WordLimits) -> int:
    return len(data) + limits.max_zip_entries


def return_env_names(data: bytes, limits: WordLimits) -> list[str]:
    return sorted(os.environ)


def allocate_a_lot(data: bytes, limits: WordLimits) -> int:
    """리눅스 RLIMIT_AS 시험 — 상한(256 MiB)보다 큰 덩어리를 잡는다."""
    return len(bytearray(1024 * 1024 * 1024))


# --- 못된 자식 진입점(_child_entry로 갈아 끼운다) — 시그니처는 worker._serve_child와 같다 ---


def die_before_reading(data_receiver: Connection, sender: Connection, *rest: object) -> NoReturn:
    """파일을 읽기도 전에 죽는다 — 부모가 큰 파일을 밀어 넣다 영영 막히면 안 된다."""
    os._exit(3)


def never_read_the_file(data_receiver: Connection, sender: Connection, *rest: object) -> NoReturn:
    """살아 있지만 파일을 읽지 않는다 — 부모의 보내기가 막힌다."""
    while True:
        time.sleep(60)


def stall_after_the_header(data_receiver: Connection, sender: Connection, *rest: object) -> NoReturn:
    """머리와 구조는 보내고 그림 바이트를 약속만 한 채 멈춘다 — 부모의 받기가 막힌다."""
    data_receiver.recv_bytes()
    structure = pickle.dumps(None)
    sender.send_bytes(pickle.dumps(("ok", "", "", None, None, len(structure), [100])))
    sender.send_bytes(structure)
    while True:
        time.sleep(60)


def stall_in_the_header(data_receiver: Connection, sender: Connection, *rest: object) -> NoReturn:
    """머리를 절반만 쓰고 멈춘다 — poll은 참인데 recv가 영영 끝나지 않는 꼴."""
    data_receiver.recv_bytes()
    sender._send(b"\x00\x00\x03\xe8" + b"half")  # type: ignore[attr-defined] -- 길이 1000을 말하고 4바이트만
    while True:
        time.sleep(60)


def _glob(module: str, name: str) -> bytes:
    """프로토콜 4 STACK_GLOBAL — 점이 든 이름은 파이썬이 속성을 따라가며 푼다."""

    def short(text: str) -> bytes:
        raw = text.encode()
        return b"\x8c" + bytes([len(raw)]) + raw

    return short(module) + short(name) + b"\x93"


def send_hostile_header(data_receiver: Connection, sender: Connection, *rest: object) -> None:
    """부모가 허용 모듈의 점 든 이름으로 os.system을 부르게 만드는 머리를 보낸다(표지 파일 경로는 파일 안 글로)."""
    marker = data_receiver.recv_bytes().decode()
    command = f"echo parent-ran > {marker}"
    short = command.encode()
    payload = b"\x80\x04" + _glob("app.word.types", "dataclasses.os.system") + b"\x8c" + bytes([len(short)]) + short + b"\x85R."
    sender.send_bytes(payload)
    sender.close()
