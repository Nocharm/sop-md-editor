"""격리 읽기 — 자식 프로세스의 시간 초과 · 죽음 · 예외 · 결과 크기 · 출력 차단 · 되살리기 허용 목록."""

import asyncio
import multiprocessing
import sys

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


def test_rejection_travels_with_code_what_and_limit() -> None:
    outcome = run(targets.reject_too_large)

    assert (outcome.outcome, outcome.code, outcome.what, outcome.limit) == ("rejected", "too_large", "file", 123)


def test_result_over_the_cap_is_a_failure_not_a_transfer() -> None:
    outcome = run(targets.return_big, max_result_bytes=1000)

    assert (outcome.outcome, outcome.code, outcome.limit) == ("failed", worker.RESULT_TOO_LARGE, 1000)
    assert outcome.value is None


def test_values_outside_app_word_are_not_brought_back() -> None:
    outcome = run(targets.return_outsider)

    assert (outcome.outcome, outcome.code, outcome.error_class) == ("failed", worker.PARSE_ERROR, "UnpicklingError")


def test_target_receives_data_and_limits() -> None:
    outcome = run(targets.return_length, b"abc", limits=None)

    assert (outcome.outcome, outcome.value) == ("ok", 3 + WordLimits().max_zip_entries)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="RLIMIT_AS는 리눅스에서만 건다")
def test_memory_limit_turns_a_huge_allocation_into_out_of_memory() -> None:
    outcome = run(targets.allocate_a_lot, memory_mib=256)

    assert (outcome.outcome, outcome.code) == ("failed", worker.OUT_OF_MEMORY)


def test_default_target_reads_the_tree_and_matches_the_in_process_read() -> None:
    data = f.build_docx(f.p("가") + f"<w:p>{f.make_drawing_run('a.png')}</w:p>", media={"a.png": f.TINY_PNG})

    outcome = worker.run_word_worker_sync(data)

    assert outcome.outcome == "ok"
    assert outcome.value == read_word(data)
    assert multiprocessing.active_children() == []


def test_default_target_reports_a_refused_file_as_rejected() -> None:
    outcome = worker.run_word_worker_sync(b"not a zip")

    assert (outcome.outcome, outcome.code) == ("rejected", "not_zip")


def test_all_seven_shapes_come_back_through_the_child() -> None:
    for name, data in build_shapes().items():
        outcome = worker.run_word_worker_sync(data)

        assert outcome.outcome == "ok", name
        assert outcome.value == read_word(data), name


def test_async_wrapper_runs_in_a_thread() -> None:
    outcome = asyncio.run(worker.run_word_worker(b"%PDF-1.4"))

    assert (outcome.outcome, outcome.code) == ("rejected", "pdf")
