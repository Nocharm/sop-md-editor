"""backend 프로세스를 같은 사용자의 다른 프로세스가 못 들여다보게 — 리눅스에서만 효과가 있다(prctl)."""

import subprocess
import sys

import pytest

from app.word import process_guard

CHILD = (
    "import sys, time; sys.path.insert(0, sys.argv[1]); "
    "from app.word.process_guard import make_process_undumpable; "
    "print(make_process_undumpable() if sys.argv[2] == 'guard' else 'skipped', flush=True); "
    "time.sleep(30)"
)


def start(mode: str) -> tuple[subprocess.Popen[str], str]:
    root = str(__import__("pathlib").Path(process_guard.__file__).resolve().parents[2])
    process = subprocess.Popen([sys.executable, "-c", CHILD, root, mode], stdout=subprocess.PIPE, text=True)  # noqa: S603 -- 시험용
    assert process.stdout is not None
    return process, process.stdout.readline().strip()


def test_off_linux_the_guard_does_nothing_and_says_so() -> None:
    if sys.platform.startswith("linux"):
        pytest.skip("리눅스는 아래 시험이 본다")

    assert process_guard.make_process_undumpable() is False


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="prctl · /proc/<pid>/environ은 리눅스에만 있다")
def test_another_process_of_the_same_user_cannot_read_environ_of_a_guarded_process() -> None:
    open_one, said_open = start("skip")
    guarded, said_guarded = start("guard")
    try:
        assert (said_open, said_guarded) == ("skipped", "True")
        with open(f"/proc/{open_one.pid}/environ", "rb") as handle:
            assert handle.read() is not None  # 보호하지 않은 쪽은 읽힌다(대조군)
        with pytest.raises(PermissionError):
            open(f"/proc/{guarded.pid}/environ", "rb").read()  # noqa: SIM115 -- 열기에서 막힌다
    finally:
        open_one.kill()
        guarded.kill()
        open_one.wait()
        guarded.wait()
