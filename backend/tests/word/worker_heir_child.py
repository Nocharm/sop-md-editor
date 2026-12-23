"""요청을 읽기도 전에 죽으면서 요청 파이프를 손자에게 남기는 자식 — 아무도 읽지 않는데 닫히지도 않는다. 손자는 잠시 뒤 스스로 간다."""

import os
import subprocess
import sys


def main() -> None:
    subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(15)"], stdout=subprocess.DEVNULL)
    os._exit(3)
