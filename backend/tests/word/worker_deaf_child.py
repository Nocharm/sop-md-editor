"""요청을 읽지 않고 멈추는 자식 — 부모의 보내기가 막힌다."""

import time


def main() -> None:
    while True:
        time.sleep(60)
