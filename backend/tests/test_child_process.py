"""자식과 주고받는 두 길(app/child_process.py) — 기한에 돌아오는지, 늦게 온 것을 잃지 않는지, 끝낸 뒤 아무것도 남기지 않는지. 못된 자식의 답은 두 부모의 시험이 본다."""

import hashlib
import io
import os
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from contextlib import nullcontext
from pathlib import Path

import pytest

from app import child_process
from app.child_process import WindowsPipes, add_system_environment, open_pipes, open_work_folder

DEAF_CHILD = "import time; time.sleep(60)"


def start(code: str) -> subprocess.Popen[bytes]:
    return subprocess.Popen([sys.executable, "-I", "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True, bufsize=0)


def becomes_true(check: Callable[[], bool], seconds: float = 5) -> bool:
    deadline = time.monotonic() + seconds
    while not check():
        if time.monotonic() > deadline:
            return False
        time.sleep(0.01)
    return True


@pytest.mark.usefixtures("child_way")
def test_a_read_comes_back_in_time_and_what_comes_later_is_not_lost() -> None:
    pipes = open_pipes(start("import os; os.read(0, 1); os.write(1, b'late')"))
    try:
        started = time.monotonic()
        assert pipes.read(100, 0.1) is None and time.monotonic() - started < 5
        assert pipes.write(memoryview(b"x"), 10) == 1
        assert pipes.read(100, 10) == b"late"
        assert pipes.read(100, 10) == b""  # 자식이 닫았다
    finally:
        pipes.stop()


@pytest.mark.usefixtures("child_way")
def test_a_slow_child_gets_every_byte_once_and_waiting_does_not_take_more_than_asked() -> None:
    """기다리다 돌아온 읽기 · 쓰기를 다시 부르는 동안 — 같은 조각을 두 번 보내거나, 다음 칸의 바이트를 앞당겨 읽지 않는다."""
    request = os.urandom(3 << 20)
    child = f"import hashlib, os, sys, time; time.sleep(0.4); data = sys.stdin.buffer.read({len(request)}); time.sleep(0.3); os.write(1, b'ab' + hashlib.sha256(data).digest())"
    pipes = open_pipes(start(child))
    try:
        view = memoryview(request)
        while view:
            view = view[pipes.write(view[:65536], 0.05) :]
        while (head := pipes.read(2, 0.05)) is None:
            pass
        assert (head, pipes.read(32, 10)) == (b"ab", hashlib.sha256(request).digest())
    finally:
        pipes.stop()


@pytest.mark.skipif(os.name == "nt", reason="윈도우 venv의 python.exe(껍데기)가 stdin을 함께 쥐고 있어 닫히지 않는다")
@pytest.mark.usefixtures("child_way")
def test_writing_to_a_child_that_closed_its_side_is_an_error_not_a_wait() -> None:
    pipes = open_pipes(start("import os; os.close(0); os.write(1, b'closed'); import time; time.sleep(60)"))
    try:
        assert pipes.read(100, 10) == b"closed"
        with pytest.raises(OSError):
            pipes.write(memoryview(b"x"), 10)
    finally:
        pipes.stop()


@pytest.mark.usefixtures("child_way")
def test_stopping_in_the_middle_of_a_blocked_read_and_write_leaves_nothing() -> None:
    before = set(threading.enumerate())
    process = start(DEAF_CHILD)
    pipes = open_pipes(process)
    data, sent, started = memoryview(bytes(1 << 20)), 0, time.monotonic()
    while count := pipes.write(data[sent:], 0.1):  # 파이프가 찰 때까지 — 자식은 읽지 않는다
        sent += count
    assert pipes.read(100, 0.1) is None

    pipes.stop()

    assert sent < len(data) and time.monotonic() - started < 5
    assert process.returncode is not None  # 거뒀다
    assert process.stdin is not None and process.stdout is not None
    assert becomes_true(lambda: process.stdin.closed and process.stdout.closed)  # type: ignore[union-attr]
    assert becomes_true(lambda: set(threading.enumerate()) <= before)


@pytest.mark.parametrize("child_way", ["windows"], indirect=True)
def test_on_windows_a_pipe_is_closed_only_by_the_thread_that_reads_it(child_way: str) -> None:
    """남이 읽는 중인 파이프를 닫으면 그 읽기가 끝날 때까지 닫는 쪽이 막힌다(윈도우의 C 런타임) — 손자가 쥔 파이프면 요청이 영영 선다. 맥에서는 막히지 않으니 누가 닫는지를 본다."""
    closed_by: list[str] = []

    class WatchedPipe(io.FileIO):
        def close(self) -> None:
            if not self.closed:
                closed_by.append(threading.current_thread().name)
            super().close()

    process = start(DEAF_CHILD)
    assert process.stdout is not None
    original, process.stdout = process.stdout, WatchedPipe(os.dup(process.stdout.fileno()), "rb")  # type: ignore[assignment]
    original.close()
    pipes = open_pipes(process)
    assert isinstance(pipes, WindowsPipes) and pipes.read(100, 0.1) is None

    pipes.stop()

    assert becomes_true(lambda: closed_by == ["child-pipe"])


@pytest.mark.parametrize("child_way", ["windows"], indirect=True)
def test_on_windows_stopping_waits_for_the_real_python_behind_the_venv_launcher(child_way: str, tmp_path: Path) -> None:
    """윈도우 venv의 python.exe는 진짜 파이썬을 또 띄우는 껍데기다 — 껍데기만 거두고 돌아오면 아직 살아 있는 진짜가 임시 폴더를 쥐고 있어 지워지지 않는다."""
    last = "import sys, time; time.sleep(0.6); open(sys.argv[1], 'w').close()"  # 껍데기보다 늦게 가는 진짜 — 파이프를 쥔 채로
    process = start(f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-I', '-c', {last!r}, {str(tmp_path / 'gone')!r}], stdout=1); print('up', flush=True); time.sleep(60)")
    pipes = open_pipes(process)
    assert (pipes.read(100, 10) or b"").strip() == b"up"

    pipes.stop()

    assert (tmp_path / "gone").exists()


def test_only_what_the_system_needs_is_added_to_the_environment(child_way: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMTP_PASSWORD", "hunter2")
    if os.name != "nt":
        monkeypatch.setenv("SYSTEMROOT", "C:/Windows")

    added = {"SYSTEMROOT": os.environ["SYSTEMROOT"]} if child_way == "windows" else {}
    assert add_system_environment({"LANG": "C"}) == {"LANG": "C", **added}


def test_a_file_a_virus_scanner_holds_does_not_cost_the_result_on_windows(tmp_path: Path, child_way: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """임시 폴더를 못 지워도 이미 나온 PDF는 준다 — 윈도우에서만. 서버에서 못 지우는 것은 지금처럼 오류다."""
    unlink = os.unlink

    def refuse_busy(path: str, **options: int | None) -> None:
        if os.path.basename(path) == "busy.pdf":
            raise PermissionError(13, "held by another process")
        unlink(path, **options)  # type: ignore[arg-type]

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(os, "unlink", refuse_busy)
    with nullcontext() if child_way == "windows" else pytest.raises(PermissionError), open_work_folder("sop-test-") as folder:
        Path(folder, "busy.pdf").write_bytes(b"x")

    assert Path(folder, "busy.pdf").exists()


@pytest.mark.skipif(os.name == "nt", reason="윈도우의 길은 poll을 쓰지 않는다")
def test_waiting_works_for_descriptors_above_1024() -> None:
    import resource
    import select

    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    if hard != resource.RLIM_INFINITY and hard < 1500:
        pytest.skip("기술자 한도가 낮다")
    resource.setrlimit(resource.RLIMIT_NOFILE, (max(soft, 2048), hard))
    reader, writer = os.pipe()
    high = os.dup2(reader, 1500)
    try:
        assert child_process._wait_for(high, select.POLLIN, 0.01) is False
        os.write(writer, b"x")
        assert child_process._wait_for(high, select.POLLIN, 1) is True
    finally:
        for fd in (high, reader, writer):
            os.close(fd)
        resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))
