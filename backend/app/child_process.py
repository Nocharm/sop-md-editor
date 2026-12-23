"""격리 자식(PDF 조판 · Word 읽기)과 주고받는 일에서 운영 체제마다 다른 것 — 파이프를 기한까지만 기다리기 · 끝내기 · 환경 · 남긴 파일 열기. 갈림은 여기 IS_WINDOWS 하나다.

기한 · 답의 크기 · 꼴의 판정은 두 부모(app/pdf/typst_process.py · app/word/worker.py)에 그대로 있고, 여기는 "몇 초 안에 온 조각"만 준다.
- 서버(리눅스)와 맥 — PosixPipes: 막히지 않는 파이프를 poll로 기다리고 프로세스 묶음째 죽인다. 자식이 죽는 것에도, 손자가 파이프를 놓는 것에도 기대지 않는다.
- 윈도우(개발 PC — Docker 없이 backend를 그대로 띄운다) — WindowsPipes: 파이프에 poll이 안 되고 묶음도 없다. 막힐 수 있는 읽기 · 쓰기는 스레드가 하고 부모는 큐에서 기한까지만
  기다린다. 그 자식만 죽이고(우리 자식은 손자를 만들지 않는다) 메모리 한도는 없다.
윈도우에 없는 이름은 이 파일과 두 자식의 본체(app/pdf/typst_child.py · app/word/child.py)에만 둔다 — tests/test_windows.py가 소스를 본다.
"""

import os
import queue
import select
import signal
import stat
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Mapping
from contextlib import suppress
from pathlib import Path
from typing import IO, Any

IS_WINDOWS = os.name == "nt"  # 시험이 이것을 바꿔 맥 · 리눅스에서도 윈도우 길을 돌린다
EXIT_GRACE_SECONDS = 5  # 죽인 자식을 거두는 데 기다리는 시간
PIPE_CLOSE_SECONDS = 2  # 윈도우 — 자식을 죽인 뒤 파이프를 쥔 것이 모두 가기를 기다리는 시간. 보통 몇 ms이고, 넘으면 남겨 두고 간다
WINDOWS_ENV_KEEP = ("SYSTEMROOT",)  # 없으면 윈도우의 파이썬이 난수를 얻지 못해 뜨다가 죽는다(소켓도 안 된다) — 경로 하나라 시크릿이 아니다


def add_system_environment(environment: Mapping[str, str]) -> dict[str, str]:
    """자식에게 줄 환경 — 윈도우에서만 꼭 있어야 뜨는 것을 우리 환경에서 더한다. 서버 · 맥은 받은 그대로."""
    names = WINDOWS_ENV_KEEP if IS_WINDOWS else ()
    return {**{name: os.environ[name] for name in names if name in os.environ}, **environment}


def open_work_folder(prefix: str) -> tempfile.TemporaryDirectory[str]:
    """자식과 나눠 쓰는 임시 폴더. 윈도우는 남이 열어 둔 파일을 지워 주지 않아(백신이 방금 쓴 PDF를 훑는 동안) 지우기가 실패할 수 있다 — 이미 나온 결과까지 잃지 않게 남겨 두고 간다."""
    return tempfile.TemporaryDirectory(prefix=prefix, ignore_cleanup_errors=IS_WINDOWS)


def open_left_file(path: Path) -> int:
    """자식이 남긴 파일의 기술자 — 링크는 따라가지 않고(OSError), 파이프를 남겼어도 여는 데서 매달리지 않는다. 보통 파일인지 · 크기는 부르는 쪽이 연 뒤에 본다."""
    if not IS_WINDOWS:
        return os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    if not stat.S_ISREG(os.lstat(path).st_mode):  # 그런 깃발이 없어 먼저 보고 연다 — 자식은 이미 갔으니 그사이에 바뀌지 않는다
        raise OSError("not a plain file")
    return os.open(path, os.O_RDONLY)


class PosixPipes:
    """막히지 않는 파이프 + poll — 서버와 맥."""

    last_look_seconds = 0.0  # poll은 파이프에 든 것을 바로 안다

    def __init__(self, process: subprocess.Popen[bytes]) -> None:
        self.process = process
        for stream in (process.stdin, process.stdout):
            if stream is not None:
                os.set_blocking(stream.fileno(), False)

    def read(self, limit: int, seconds: float) -> bytes | None:
        """seconds 안에 온 조각(limit까지) — 아직 없으면 None, 닫혔으면 빈 바이트(POLLHUP도 여기로 온다)."""
        assert self.process.stdout is not None  # noqa: S101 -- PIPE로 띄웠다
        fd = self.process.stdout.fileno()
        if not _wait_for(fd, select.POLLIN, seconds):
            return None
        try:
            return os.read(fd, limit)
        except BlockingIOError:
            return None

    def write(self, data: memoryview, seconds: float) -> int:
        """seconds 안에 보낸 바이트 수 — 아직이면 0(다음에 같은 것을 다시 준다). 받는 쪽이 닫았으면 OSError."""
        assert self.process.stdin is not None  # noqa: S101
        fd = self.process.stdin.fileno()
        if not _wait_for(fd, select.POLLOUT, seconds):
            return 0
        try:
            return os.write(fd, data)
        except BlockingIOError:
            return 0

    def stop(self) -> None:
        """프로세스 묶음째 죽이고 거둔다 — 어떤 길로 끝나든(성공 포함) 손자가 남지 않게. 자식이 이미 갔어도 묶음에 남은 손자는 죽인다."""
        try:
            os.killpg(self.process.pid, signal.SIGKILL)  # start_new_session이라 묶음 번호 = 자식 pid
        except (ProcessLookupError, PermissionError):
            pass  # 묶음이 이미 비었다(맥은 거두지 않은 자식만 남은 묶음에 EPERM)
        _reap(self.process)
        for stream in (self.process.stdin, self.process.stdout):
            if stream is not None:
                with suppress(OSError):  # 이미 닫힌 파이프
                    stream.close()


class WindowsPipes:
    """막힐 수 있는 부름은 스레드가, 기다림은 큐에서 — 윈도우 개발 PC. 부르는 꼴과 뜻은 PosixPipes와 같다."""

    last_look_seconds = 1.0  # 자식이 간 뒤 파이프에 남은 것이 스레드를 거쳐 오는 시간 — 손자가 파이프를 쥐고 있을 때만 다 쓴다

    def __init__(self, process: subprocess.Popen[bytes]) -> None:
        assert process.stdout is not None  # noqa: S101 -- PIPE로 띄웠다
        self.process = process
        self._reader = _PipeThread(process.stdout, os.read)
        self._writer = None if process.stdin is None else _PipeThread(process.stdin, os.write)

    def read(self, limit: int, seconds: float) -> bytes | None:
        return self._reader.call(limit, seconds)

    def write(self, data: memoryview, seconds: float) -> int:
        assert self._writer is not None  # noqa: S101
        return self._writer.call(data, seconds) or 0

    def stop(self) -> None:
        """그 자식을 죽이고 거둔다. venv의 python.exe는 진짜 파이썬을 또 띄우는 껍데기라, 껍데기가 죽으면 윈도우가 이어서 진짜를 죽인다(작업 개체) — 조금 뒤다.
        파이프가 닫히는 것이 그것까지 갔다는 표시라 잠깐 기다린다: 살아 있는 프로세스가 쥔 임시 폴더는 지워지지 않는다."""
        self.process.kill()
        _reap(self.process)
        deadline = time.monotonic() + PIPE_CLOSE_SECONDS
        with suppress(OSError):  # 버리는 읽기 — 못 읽는 파이프는 닫힌 파이프다
            while time.monotonic() < deadline and self.read(1 << 16, deadline - time.monotonic()):
                pass
        self._reader.close()
        if self._writer is not None:
            self._writer.close()


class _PipeThread:
    """막힐 수 있는 부름을 한 번에 하나씩 대신 하는 스레드 — 시킨 만큼만 읽고 쓰니 부모에 쌓이는 것이 조각 하나를 넘지 않는다.
    파이프는 이 스레드가 닫는다: 윈도우에서는 남이 읽는 중인 파이프를 닫으면 그 읽기가 끝날 때까지 닫는 쪽도 막힌다."""

    def __init__(self, stream: IO[bytes], function: Callable[[int, Any], Any]) -> None:
        self._orders: queue.SimpleQueue[Any] = queue.SimpleQueue()
        self._results: queue.SimpleQueue[Any] = queue.SimpleQueue()
        self._is_busy = False
        threading.Thread(target=self._run, args=(stream, function), name="child-pipe", daemon=True).start()  # daemon — 막힌 채 남아도 앱은 꺼진다

    def call(self, argument: Any, seconds: float) -> Any:
        """부름의 결과 — seconds 안에 안 끝나면 None이고 부름은 이어진다: 다음 call은 새로 시키지 않고 그 결과를 기다린다. 부름이 낸 오류는 여기서 난다."""
        if not self._is_busy:
            self._orders.put(argument)
            self._is_busy = True
        try:
            result = self._results.get(timeout=max(seconds, 0))
        except queue.Empty:
            return None
        self._is_busy = False
        if isinstance(result, Exception):
            raise result
        return result

    def close(self) -> None:
        """하던 부름이 끝나는 대로 파이프를 닫고 끝난다 — 기다리지 않는다."""
        self._orders.put(None)

    def _run(self, stream: IO[bytes], function: Callable[[int, Any], Any]) -> None:
        with stream:
            while (argument := self._orders.get()) is not None:
                try:
                    result = function(stream.fileno(), argument)
                except (OSError, MemoryError) as error:
                    result = error
                self._results.put(result)


ChildPipes = PosixPipes | WindowsPipes


def open_pipes(process: subprocess.Popen[bytes]) -> ChildPipes:
    """막 띄운 자식(stdout은 PIPE, stdin은 PIPE이거나 없음)과 주고받는 손잡이 — 어떤 길로 끝나든 stop()을 부른다."""
    return WindowsPipes(process) if IS_WINDOWS else PosixPipes(process)


def _wait_for(fd: int, event: int, seconds: float) -> bool:
    """기술자가 준비됐는가 — poll이라 기술자 번호가 1024를 넘어도 된다(select는 넘으면 ValueError)."""
    poller = select.poll()
    poller.register(fd, event)
    return bool(poller.poll(max(0, int(seconds * 1000))))


def _reap(process: subprocess.Popen[bytes]) -> None:
    try:
        process.wait(timeout=EXIT_GRACE_SECONDS)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
