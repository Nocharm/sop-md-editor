"""격리 읽기 — 자식의 시간 초과 · 죽음 · 예외 · 결과 크기 · 출력 차단 · 환경 비우기 · 기한(보내기 · 받기) · 되살리기 허용 목록."""

import asyncio
import multiprocessing
import pickle
import sys
import time
from pathlib import Path

import pytest

from app.word import worker
from app.word.reader import read_word
from app.word.types import WordLimits
from tests.word import docx_factory as f
from tests.word import worker_targets as targets
from tests.word.shapes import build_shapes

NOTHING = b""


def run(target, data: bytes = NOTHING, **options):  # type: ignore[no-untyped-def]
    return worker.run_word_worker_sync(data, target=target, **options)


def test_timeout_is_a_failure_and_leaves_no_child() -> None:
    outcome = run(targets.sleep_forever, timeout_s=1)

    assert (outcome.outcome, outcome.code, outcome.value) == ("failed", worker.TIMEOUT, None)
    assert multiprocessing.active_children() == []


def test_child_death_without_a_result_is_crashed() -> None:
    outcome = run(targets.exit_hard, timeout_s=30)

    assert (outcome.outcome, outcome.code) == ("failed", worker.CRASHED)
    assert multiprocessing.active_children() == []


def test_child_exception_keeps_only_the_class_name() -> None:
    outcome = run(targets.raise_with_text)

    assert (outcome.outcome, outcome.code, outcome.error_class) == ("failed", worker.PARSE_ERROR, "ValueError")
    assert "secret" not in repr(outcome)  # 예외 메시지는 문서 글을 담을 수 있다


def test_nothing_the_child_prints_reaches_the_parent_output(capfd: pytest.CaptureFixture[str]) -> None:
    outcome = run(targets.chatter_then_raise)

    captured = capfd.readouterr()
    assert (outcome.code, outcome.error_class) == (worker.PARSE_ERROR, "RuntimeError")
    assert targets.SECRET not in captured.out + captured.err
    assert "secret" not in repr(outcome)


def test_the_child_environment_is_emptied(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMDE_FAKE_DB_PASSWORD", "hunter2")
    monkeypatch.setenv("SMTP_PASSWORD", "hunter3")

    outcome = run(targets.return_env_names)

    assert outcome.outcome == "ok"
    names = set(outcome.value)  # type: ignore[arg-type]
    assert names.isdisjoint({"SMDE_FAKE_DB_PASSWORD", "SMTP_PASSWORD", "HOME", "USER"})
    assert names <= set(worker.CHILD_ENV_KEEP)


def test_rejection_travels_with_code_what_and_limit() -> None:
    outcome = run(targets.reject_too_large)

    assert (outcome.outcome, outcome.code, outcome.what, outcome.limit) == ("rejected", "too_large", "file", 123)


def test_structure_over_the_cap_is_a_failure_not_a_transfer() -> None:
    outcome = run(targets.return_big, max_structure_bytes=1000)

    assert (outcome.outcome, outcome.code, outcome.what, outcome.limit) == ("failed", worker.RESULT_TOO_LARGE, "structure", 1000)
    assert outcome.value is None


def test_file_over_the_limit_is_refused_before_a_child_starts() -> None:
    outcome = worker.run_word_worker_sync(b"x" * 11, WordLimits(max_file_bytes=10))

    assert (outcome.outcome, outcome.code, outcome.what, outcome.limit) == ("rejected", "too_large", "file", 10)
    assert multiprocessing.active_children() == []


def test_target_receives_data_and_limits() -> None:
    outcome = run(targets.return_length, b"abc")

    assert (outcome.outcome, outcome.value) == ("ok", 3 + WordLimits().max_zip_entries)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="RLIMIT_AS는 리눅스에서만 건다")
def test_memory_limit_turns_a_huge_allocation_into_out_of_memory() -> None:
    outcome = run(targets.allocate_a_lot, memory_mib=256)

    assert (outcome.outcome, outcome.code) == ("failed", worker.OUT_OF_MEMORY)


def test_default_target_reads_the_tree_and_matches_the_in_process_read() -> None:
    data = f.build_docx(f.p("가") + f"<w:p>{f.make_drawing_run('a.png')}</w:p>", media={"a.png": f.TINY_PNG})

    outcome = worker.run_word_worker_sync(data)

    assert outcome.outcome == "ok"
    assert outcome.value == read_word(data)  # 그림 바이트는 구조와 따로 와서 다시 붙는다
    assert outcome.value.images[0].data == f.TINY_PNG  # type: ignore[attr-defined]
    assert multiprocessing.active_children() == []


def test_default_target_reports_a_refused_file_as_rejected() -> None:
    outcome = worker.run_word_worker_sync(b"not a zip")

    assert (outcome.outcome, outcome.code) == ("rejected", "not_zip")


def test_the_child_refuses_a_tree_with_too_many_nodes_before_pickling_it() -> None:
    data = f.build_docx("".join(f.p(str(n)) for n in range(40)))

    outcome = worker.run_word_worker_sync(data, WordLimits(max_tree_nodes=30))

    assert (outcome.outcome, outcome.code, outcome.what, outcome.limit) == ("rejected", "too_large", "nodes", 30)


def test_all_seven_shapes_come_back_through_the_child() -> None:
    for name, data in build_shapes().items():
        outcome = worker.run_word_worker_sync(data)

        assert outcome.outcome == "ok", name
        assert outcome.value == read_word(data), name


def test_async_wrapper_runs_in_a_thread() -> None:
    outcome = asyncio.run(worker.run_word_worker(b"%PDF-1.4"))

    assert (outcome.outcome, outcome.code) == ("rejected", "pdf")


# --- 기한: 시작부터 끝까지 한 타이머가 덮는다 ---

BIG = b"x" * (5 * 1024 * 1024)  # 파이프 버퍼(64 KiB)보다 훨씬 크다 — 자식이 안 읽으면 보내기가 막힌다


def timed(entry, data: bytes = BIG, timeout_s: float = 2):  # type: ignore[no-untyped-def]
    started = time.monotonic()
    outcome = worker.run_word_worker_sync(data, target=targets.return_length, timeout_s=timeout_s, _child_entry=entry)
    return outcome, time.monotonic() - started


def test_a_child_that_dies_before_reading_a_big_file_does_not_hang_the_parent() -> None:
    outcome, took = timed(targets.die_before_reading)

    assert (outcome.outcome, outcome.code) == ("failed", worker.CRASHED)
    assert took < 10
    assert multiprocessing.active_children() == []


def test_a_child_that_never_reads_the_file_is_killed_at_the_deadline() -> None:
    outcome, took = timed(targets.never_read_the_file)

    assert (outcome.outcome, outcome.code) == ("failed", worker.TIMEOUT)
    assert 1.5 < took < 12
    assert multiprocessing.active_children() == []


def test_a_child_that_stalls_between_reply_messages_is_killed_at_the_deadline() -> None:
    outcome, took = timed(targets.stall_after_the_header, data=b"abc")

    assert (outcome.outcome, outcome.code) == ("failed", worker.TIMEOUT)
    assert took < 12
    assert multiprocessing.active_children() == []


def test_a_child_that_stalls_inside_a_message_is_killed_at_the_deadline() -> None:
    outcome, took = timed(targets.stall_in_the_header, data=b"abc")

    assert (outcome.outcome, outcome.code) == ("failed", worker.TIMEOUT)
    assert took < 12
    assert multiprocessing.active_children() == []


# --- 되살리기 허용 목록 ---


def test_a_hostile_header_cannot_run_a_function_in_the_parent(tmp_path: Path) -> None:
    marker = tmp_path / "pwned.txt"

    outcome = worker.run_word_worker_sync(str(marker).encode(), target=targets.return_length, _child_entry=targets.send_hostile_header)

    assert (outcome.outcome, outcome.code) == ("failed", worker.PARSE_ERROR)
    assert not marker.exists()  # 부모에서 os.system이 돌지 않았다


def short(text: str) -> bytes:
    raw = text.encode()
    return b"\x8c" + bytes([len(raw)]) + raw


@pytest.mark.parametrize(
    ("module", "name"),
    [
        ("app.word.types", "dataclasses.os.system"),  # 점 든 이름으로 속성을 따라가 import된 모듈의 함수에 닿는다
        ("app.word.types", "dataclass"),  # 가져다 쓴 함수 — 그 모듈이 정의한 클래스가 아니다
        ("app.word.types", "dataclasses"),  # 가져다 쓴 모듈
        ("app.word.worker", "read_word"),  # 허용하지 않은 모듈
        ("app.word.worker", "os.system"),
        ("os", "system"),
        ("builtins", "eval"),
    ],
)
def test_the_unpickler_allows_only_classes_named_literally_in_allowed_modules(module: str, name: str) -> None:
    payload = b"\x80\x04" + short(module) + short(name) + b"\x93."

    with pytest.raises(pickle.UnpicklingError):
        worker._load_restricted(payload, worker.DEFAULT_ALLOWED_MODULES)


def test_the_unpickler_still_builds_the_tree_types_and_extra_modules_come_from_the_caller() -> None:
    tree = read_word(f.build_docx(f.p("가")))
    data = pickle.dumps(tree)

    assert worker._load_restricted(data, worker.DEFAULT_ALLOWED_MODULES) == tree
    with pytest.raises(pickle.UnpicklingError):
        worker._load_restricted(data, ("app.word.worker",))  # 허용 목록은 호출자가 정한다 — W2가 제 결과형 모듈을 더한다
    assert worker._load_restricted(pickle.dumps(frozenset({1})), ()) == frozenset({1})
