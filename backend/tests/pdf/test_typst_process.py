"""Typst 자식 — 글감마다의 답, 죽거나 매달린 자식, 앱 안에서 Typst를 들이지 않는 것."""

import ast
import sys
import time
from pathlib import Path

import pytest

from app.pdf import typst_process
from app.pdf.typst_process import CRASHED, KILLED, TIMEOUT, TypstFailed, compile_pdf, run_typst
from tests.images import make_png

APP_DIR = Path(__file__).resolve().parents[2] / "app"
# 못된 자식 — 글감 이름대로 군다. 진짜 자식과 같은 자리에 인자를 받는다(이름은 여섯째부터)
BAD_CHILD = """
import os, signal, sys, time
for name in sys.argv[6:]:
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


@pytest.mark.parametrize(("name", "reason"), [("kill.typ", KILLED), ("exit.typ", CRASHED), ("talk.typ", CRASHED)])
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
    monkeypatch.setattr(typst_process, "_CHILD_CODE", "import os; print('SMTP_PASSWORD' in os.environ and 'leaked' or 'ok', flush=True)")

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
