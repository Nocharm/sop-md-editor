"""요청을 읽기도 전에 죽는 자식 — 부모가 큰 파일을 밀어 넣다 영영 막히면 안 된다."""

import os


def main() -> None:
    os._exit(3)
