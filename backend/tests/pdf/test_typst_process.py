"""Typst 자식 — 글감마다의 답, 죽거나 매달린 자식, 앱 안에서 Typst를 들이지 않는 것. 모두 서버의 길과 윈도우 개발 PC의 길로 두 번 돈다(child_way)."""

import ast
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app.pdf import typst_process
from app.pdf.typst_process import CRASHED, KILLED, TIMEOUT, TypstFailed, compile_pdf, run_typst
from tests.images import make_png
from tests.word.test_worker import is_cleaned_up

pytestmark = pytest.mark.usefixtures("child_way")

APP_DIR = Path(__file__).resolve().parents[2] / "app"
posix_only = pytest.mark.skipif(os.name == "nt", reason="윈도우에는 신호 · 이름 있는 파이프가 없고 링크는 관리자만 만든다")
# 못된 자식 — 글감 이름대로 군다. 진짜 자식과 같은 자리에 인자를 받는다(폴더는 둘째, 이름은 여덟째부터)
BAD_CHILD = """
import os, signal, subprocess, sys, time
sys.stdout.reconfigure(newline="\\n")
for name in sys.argv[8:]:
    output = os.path.join(sys.argv[2], name + ".pdf")
    if name == "flood.typ":
        while True:
            os.write(1, b"x" * 65536)
    if name == "fork.typ":
        with open(os.path.join(sys.argv[2], "pid"), "w") as file:
            file.write(str(subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(30)"], stdout=sys.stdout).pid))
    if name == "pipe.typ":
        os.mkfifo(output)
    if name == "link.typ":
        os.symlink("/etc/hosts", output)
    if name == "sparse.typ":
        with open(output, "wb") as file:
            file.truncate(3 << 30)
    if name == "kill.typ":
        os.kill(os.getpid(), signal.SIGKILL)
    if name == "exit.typ":
        sys.exit(1)
    if name == "sleep.typ":
        time.sleep(30)
    if name == "talk.typ":
        print("error near secret text", flush=True)
        continue
    print("ok", flush=True)
"""


def write_sources(root: Path, **texts: str) -> list[str]:
    names = [f"{name}.typ" for name in texts]
    for name, text in zip(names, texts.values(), strict=True):
        (root / name).write_text(text, encoding="utf-8")
    return names


def read_peak_mib() -> float:
    """이 프로세스가 가장 많이 쓴 메모리 — 윈도우에는 resource가 없어 늘 0이다."""
    if os.name == "nt":
        return 0.0
    import resource

    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1 << 20 if sys.platform == "darwin" else 1 << 10)  # 맥은 바이트, 리눅스는 KiB


def test_each_source_gets_its_own_answer(tmp_path: Path) -> None:
    names = write_sources(tmp_path, first="하나", broken="#nothing-here", last="셋")

    reasons = run_typst(tmp_path, names, keep_output=True)

    assert reasons == [None, "TypstError", None]  # 깨진 글감 하나가 나머지를 막지 않는다
    assert [(tmp_path / f"{name}.pdf").exists() for name in names] == [True, False, True]


def test_a_failure_carries_no_text_of_the_document(tmp_path: Path) -> None:
    (name,) = write_sources(tmp_path, secret='#panic("비밀 원문 글")')

    with pytest.raises(TypstFailed) as caught:
        compile_pdf(tmp_path, name)

    assert (str(caught.value), caught.value.reason) == ("TypstError", "TypstError")
    assert caught.value.__cause__ is None


def test_children_at_the_same_time_do_not_mix_their_answers(tmp_path: Path) -> None:
    def compile_one(number: int) -> list[str | None]:
        root = tmp_path / str(number)
        root.mkdir()
        return run_typst(root, write_sources(root, good=f"글 {number}", bad="#nothing-here", last="끝"), keep_output=number % 2 == 0)

    with ThreadPoolExecutor(6) as threads:
        assert list(threads.map(compile_one, range(12))) == [[None, "TypstError", None]] * 12


@pytest.mark.parametrize(("name", "reason"), [pytest.param("kill.typ", KILLED, marks=posix_only), ("exit.typ", CRASHED), ("talk.typ", CRASHED)])
def test_a_dead_child_costs_one_source_and_the_rest_go_on(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, reason: str) -> None:
    monkeypatch.setattr(typst_process, "_CHILD_CODE", BAD_CHILD)

    assert run_typst(tmp_path, ["a.typ", name, "b.typ", "c.typ"], keep_output=False) == [None, reason, None, None]


def test_a_stuck_child_ends_at_the_deadline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(typst_process, "_CHILD_CODE", BAD_CHILD)
    started = time.monotonic()

    reasons = run_typst(tmp_path, ["a.typ", "sleep.typ", "b.typ"], keep_output=False, timeout_s=1.0)

    assert reasons == [None, TIMEOUT, TIMEOUT]  # 기한은 부름 하나의 것 — 남은 글감마다 다시 기다리지 않는다
    assert time.monotonic() - started < 5


def test_the_child_sees_none_of_our_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMTP_PASSWORD", "x")
    monkeypatch.setattr(typst_process, "_CHILD_CODE", "import os; os.write(1, (b'leaked' if 'SMTP_PASSWORD' in os.environ else b'ok') + bytes([10]))")

    assert run_typst(tmp_path, ["a.typ"], keep_output=False) == [None]


def test_only_the_child_module_imports_typst() -> None:
    """앱이 Typst를 들여 조판하면 푼 그림이 앱에 남는다 — 조판은 typst_process로만."""
    users = set()
    for path in APP_DIR.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = [alias.name for alias in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            if any(name.split(".")[0] == "typst" for name in names):
                users.add(path.relative_to(APP_DIR).as_posix())

    assert users == {"pdf/typst_child.py"}


@pytest.mark.skipif(sys.platform != "linux", reason="RLIMIT_AS is not enforced on macOS")
def test_a_picture_that_needs_too_much_memory_kills_only_the_child(tmp_path: Path) -> None:
    (tmp_path / "big.png").write_bytes(make_png(7000, 7000))  # 49 MP — 이 그림 하나에 280~320 MiB가 든다(2026-12-23 실측), 글만이면 90 MiB
    names = write_sources(tmp_path, small="하나", big='#image("big.png", width: 1cm)')

    reasons = run_typst(tmp_path, names, keep_output=False, memory_mib=180)

    assert reasons[0] is None
    assert reasons[1] is not None and TypstFailed(reasons[1]).is_too_heavy


def test_a_child_that_never_stops_talking_is_cut_off(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """답을 끝없이 받으면 부모가 1초에 1 GiB씩 는다 — 자식은 올린 그림을 푸는 프로세스라 믿지 않는다."""
    monkeypatch.setattr(typst_process, "_CHILD_CODE", BAD_CHILD)
    before = read_peak_mib()

    assert run_typst(tmp_path, ["flood.typ", "a.typ"], keep_output=False, timeout_s=20.0) == [CRASHED, None]

    assert read_peak_mib() - before < 50


def test_a_grandchild_holding_the_pipe_neither_delays_the_answer_nor_outlives_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, child_way: str) -> None:
    monkeypatch.setattr(typst_process, "_CHILD_CODE", BAD_CHILD)
    started = time.monotonic()

    assert run_typst(tmp_path, ["fork.typ"], keep_output=False, timeout_s=20.0) == [None]

    assert time.monotonic() - started < 5
    assert is_cleaned_up(child_way, int((tmp_path / "pid").read_text(encoding="ascii")))


@pytest.mark.parametrize("name", [pytest.param("pipe.typ", marks=posix_only), pytest.param("link.typ", marks=posix_only), "sparse.typ", "a.typ"])
def test_only_a_plain_file_of_a_sane_size_is_taken_as_the_pdf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """됐다고 답하고 다른 것을 남긴 자식 — 파이프를 열면 앱의 스레드가 영영 멈추고, 큰 파일은 통째로 읽힌다. a.typ은 아무것도 남기지 않는다."""
    monkeypatch.setattr(typst_process, "_CHILD_CODE", BAD_CHILD)
    started = time.monotonic()

    with pytest.raises(TypstFailed) as caught:
        compile_pdf(tmp_path, name, timeout_s=20.0)

    assert caught.value.reason == CRASHED and time.monotonic() - started < 5


@pytest.mark.skipif(sys.platform != "linux", reason="needs /proc")
def test_the_child_is_the_first_to_go_when_memory_runs_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """진짜 자식의 main을 가짜 typst로 돌려, 조판하는 순간의 점수를 PDF 자리에 적게 한다."""
    fake = "import sys, types; sys.modules['typst'] = types.SimpleNamespace(compile=lambda *a, **k: open('/proc/self/oom_score_adj', 'rb').read()); "
    monkeypatch.setattr(typst_process, "_CHILD_CODE", fake + typst_process._CHILD_CODE)

    assert compile_pdf(tmp_path, "a.typ").strip() == b"1000"
