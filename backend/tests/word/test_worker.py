"""격리 읽기 — 피클 없이 JSON · 그림 덩이만 건너오는지, 기한이 어떤 자식에게도 통하는지, 환경 · 출력 · 프로세스 정리. 모두 서버의 길과 윈도우 개발 PC의 길로 두 번 돈다(child_way)."""

import asyncio
import inspect
import logging
import os
import re
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from app import child_process
from app.word import convert as convert_module
from app.word import worker
from app.word.draft import ImportDraft
from app.word.types import WordLimits
from app.word.view_copy import build_view_copy
from tests.word import worker_targets as targets
from tests.word.shapes import build_shapes
from tests.word.view_samples import build_everything

pytestmark = pytest.mark.usefixtures("child_way")

TARGETS = "tests.word.worker_targets"
CHILDREN = "tests.word.worker_children"
BIG = b"x" * (5 * 1024 * 1024)  # 파이프 버퍼(64 KiB)보다 훨씬 크다 — 자식이 안 읽으면 보내기가 막힌다


def run(name: str, data: bytes = b"abc", **options):  # type: ignore[no-untyped-def]
    return worker.run_word_worker_sync(data, _target=(TARGETS, name), **options)


def run_child(mode: str, data: bytes = b"x", path: str = "", module: str = CHILDREN, **options):  # type: ignore[no-untyped-def]
    return worker.run_word_worker_sync(data, file_name=path, layout=mode, _child_module=module, **options)


def is_gone(pid: int, seconds: float = 5) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.05)
    return False


def is_cleaned_up(child_way: str, *pids: int) -> bool:
    """자식과 손자가 모두 갔는지 — 윈도우에는 묶음이 없어 손자는 남고(우리 자식은 손자를 만들지 않는다), 시험이 치운다."""
    if child_way == "posix":
        return all(is_gone(pid) for pid in pids)
    *_, grandchild = pids
    os.kill(grandchild, signal.SIGTERM)
    return os.name == "nt" or all(is_gone(pid) for pid in pids[:-1])  # 진짜 윈도우의 os.kill(pid, 0)은 살아 있는지 묻는 것이 아니라 Ctrl+C를 보낸다


def normalize_ids(text: str) -> str:
    return re.sub(r"b-\w+", "b", text)


# --- 부르는 길 ---


def test_the_service_entry_points_cannot_name_another_target() -> None:
    names = set(inspect.signature(worker.run_word_worker_sync).parameters)

    assert names.isdisjoint({"target", "splitter", "allowed_modules", "child_module"})
    assert inspect.signature(worker.run_word_worker_sync).parameters["_target"].default == ("app.word.convert", "convert_word")


def test_the_draft_comes_back_over_json_and_blobs_equal_to_the_in_process_one() -> None:
    for name, data in build_shapes().items():
        outcome = worker.run_word_worker_sync(data, file_name=name)

        assert (outcome.outcome, outcome.error_class) == ("ok", None), name
        draft = outcome.value
        assert isinstance(draft, ImportDraft)
        expected = convert_module.convert_word(data, file_name=name)
        assert [(source.lang, normalize_ids(source.text)) for source in draft.sources] == [(source.lang, normalize_ids(source.text)) for source in expected.sources], name
        assert (draft.layout, draft.layout_origin, draft.counts, draft.meta, draft.icons) == (expected.layout, "read", expected.counts, expected.meta, expected.icons), name
        assert [(i.code, i.level, i.lang, i.text, i.count) for i in draft.report] == [(i.code, i.level, i.lang, i.text, i.count) for i in expected.report], name
        assert [(i.sha256, i.data, i.width_mm) for i in draft.images] == [(i.sha256, i.data, i.width_mm) for i in expected.images], name


def test_two_languages_and_the_layout_a_person_picked_reach_the_child_and_back() -> None:
    """배치를 고쳐 다시 읽는 길 — 두 원문, 언어마다의 머리 칸, 보고 줄의 언어가 JSON을 지나도 남는다."""
    data = build_shapes()["SHAPE_1_band_step_ko_then_en.docx"]

    read, pinned = (worker.run_word_worker_sync(data, layout=layout).value for layout in (None, "ko_only"))

    assert read is not None and pinned is not None
    assert (read.layout, read.layout_origin, [source.lang for source in read.sources]) == ("sets_ko_en", "read", ["en", "ko"])
    assert (pinned.layout, pinned.layout_origin, [source.lang for source in pinned.sources]) == ("ko_only", "pinned", ["ko"])
    assert [field.lang for field in read.meta] == ["en"] * 5 + ["ko"] * 5
    assert {item.lang for item in read.report if item.block_id} == {"en", "ko"}


def test_korean_names_and_a_foreign_working_directory_reach_the_child(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    foreign = tmp_path / "작업 폴더 ✓"
    foreign.mkdir()
    monkeypatch.chdir(foreign)
    monkeypatch.setenv("LANG", "C")  # 로케일이 UTF-8이 아니어도(컨테이너 기본) 한글이 깨지지 않는다
    monkeypatch.delenv("LC_ALL", raising=False)

    outcome = worker.run_word_worker_sync(
        b"abc", file_name="한글 SOP ✓.docx", layout="ko_only", icons={"가나": "w-1"}, steps={"SOP": "plain"}, _target=(TARGETS, "echo_name")
    )

    assert (outcome.outcome, outcome.error_class) == ("ok", None)
    assert outcome.value.counts == ((f"한글 SOP ✓.docx|ko_only|{['가나']}|{({'SOP': 'plain'})}|3", 1),)  # type: ignore[union-attr]


def test_children_at_the_same_time_each_answer_their_own_request() -> None:
    def ask(number: int) -> str:
        outcome = run("echo_name", bytes(200_000 + number), file_name=f"문서 {number}", layout="ko_only")
        return outcome.value.counts[0][0]  # type: ignore[no-any-return]

    with ThreadPoolExecutor(6) as threads:
        assert list(threads.map(ask, range(12))) == [f"문서 {number}|ko_only|[]|{{}}|{200_000 + number}" for number in range(12)]


def test_async_wrapper_runs_in_a_thread() -> None:
    outcome = asyncio.run(worker.run_word_worker(b"%PDF-1.4"))

    assert (outcome.outcome, outcome.code) == ("rejected", "pdf")


# --- 실패 · 거절 ---


def test_timeout_is_a_failure_and_leaves_no_child() -> None:
    started = time.monotonic()
    outcome = run("sleep_forever", timeout_s=2)

    assert (outcome.outcome, outcome.code, outcome.value) == ("failed", worker.TIMEOUT, None)
    assert time.monotonic() - started < 12


def test_child_death_without_a_result_is_crashed() -> None:
    outcome = run("exit_hard", timeout_s=30)

    assert (outcome.outcome, outcome.code) == ("failed", worker.CRASHED)


def test_child_exception_keeps_only_the_class_name() -> None:
    outcome = run("raise_with_text")

    assert (outcome.outcome, outcome.code, outcome.error_class) == ("failed", worker.PARSE_ERROR, "ValueError")
    assert "secret" not in repr(outcome)  # 예외 메시지는 문서 글을 담을 수 있다


def test_nothing_the_child_prints_or_logs_reaches_the_parent(capfd: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        outcome = run("chatter_then_raise")

    captured = capfd.readouterr()
    assert (outcome.code, outcome.error_class) == (worker.PARSE_ERROR, "RuntimeError")
    assert targets.SECRET not in captured.out + captured.err + caplog.text
    assert "secret" not in repr(outcome)


def test_rejection_travels_with_code_what_and_limit() -> None:
    outcome = run("reject_too_large")

    assert (outcome.outcome, outcome.code, outcome.what, outcome.limit) == ("rejected", "too_large", "file", 123)


def test_file_over_the_limit_is_refused_before_a_child_starts() -> None:
    outcome = worker.run_word_worker_sync(b"x" * 11, WordLimits(max_file_bytes=10))

    assert (outcome.outcome, outcome.code, outcome.what, outcome.limit) == ("rejected", "too_large", "file", 10)


def test_the_child_refuses_a_tree_with_too_many_nodes() -> None:
    from tests.word import docx_factory as f

    data = f.build_docx("".join(f.p(str(n)) for n in range(40)))

    outcome = worker.run_word_worker_sync(data, WordLimits(max_tree_nodes=30))

    assert (outcome.outcome, outcome.code, outcome.what, outcome.limit) == ("rejected", "too_large", "nodes", 30)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="RLIMIT_AS는 리눅스에서만 건다")
def test_memory_limit_turns_a_huge_allocation_into_out_of_memory() -> None:
    outcome = run("allocate_a_lot", memory_mib=256)

    assert (outcome.outcome, outcome.code) == ("failed", worker.OUT_OF_MEMORY)


# --- 환경 ---

SECRETS = {"SMDE_FAKE_DB_PASSWORD": "hunter2", "SMTP_PASSWORD": "hunter3", "KEYCLOAK_CLIENT_SECRET": "hunter4", "N8N_HR_TOKEN": "hunter5"}


def test_the_child_starts_with_a_clean_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, child_way: str) -> None:
    for name, value in SECRETS.items():
        monkeypatch.setenv(name, value)
    if os.name != "nt":
        monkeypatch.setenv("SYSTEMROOT", "C:/Windows")
    monkeypatch.chdir(tmp_path)

    outcome = run("dump_environment")

    assert (outcome.outcome, outcome.error_class) == ("ok", None)
    seen = outcome.value.sources[0].text
    assert not any(secret in seen for secret in SECRETS.values()) and not any(name in seen for name in SECRETS)
    names = set(re.search(r"os.environ=(.*)", seen).group(1).split(","))  # type: ignore[union-attr]
    system = {"SYSTEMROOT"} if child_way == "windows" else set()  # 없으면 윈도우의 파이썬이 뜨지 못한다
    assert system <= names <= set(worker.CHILD_ENV_KEEP) | set(worker.CHILD_ENV_FIXED) | system | {"__CF_USER_TEXT_ENCODING"}  # 마지막은 맥 런타임이 스스로 더한다
    assert "flags=1" in seen  # sys.flags.isolated — -I: 현재 폴더 · PYTHONPATH · 사용자 사이트를 sys.path에 넣지 않는다
    assert f"cwd={Path(worker._backend_root())}" in seen and str(tmp_path) not in seen.split("path0=")[1]


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="/proc/<pid>/environ은 리눅스에만 있다")
def test_the_first_environment_of_the_child_has_no_secret_either(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name, value in SECRETS.items():
        monkeypatch.setenv(name, value)

    seen = run("dump_environment").value.sources[0].text

    assert "proc=" in seen  # 처음 환경(/proc/self/environ)이 실제로 읽혔다
    assert not any(secret in seen for secret in SECRETS.values())


# --- 기한과 프로세스 정리 ---


def test_a_child_that_dies_before_reading_a_big_file_does_not_hang_the_parent() -> None:
    started = time.monotonic()
    outcome = run_child("", BIG, module="tests.word.worker_dead_child", timeout_s=5)

    assert (outcome.outcome, outcome.code) == ("failed", worker.CRASHED)
    assert time.monotonic() - started < 12


def test_a_dead_child_whose_heir_holds_the_request_is_crashed_without_waiting() -> None:
    started = time.monotonic()
    outcome = run_child("", BIG, module="tests.word.worker_heir_child", timeout_s=30)

    assert (outcome.outcome, outcome.code) == ("failed", worker.CRASHED)
    assert time.monotonic() - started < 10


def test_a_child_that_never_reads_the_file_is_killed_at_the_deadline() -> None:
    started = time.monotonic()
    outcome = run_child("", BIG, module="tests.word.worker_deaf_child", timeout_s=2)

    assert (outcome.outcome, outcome.code) == ("failed", worker.TIMEOUT)
    assert 1.5 < time.monotonic() - started < 12


@pytest.mark.parametrize("mode", ["never_answer", "stall_after_head", "stall_inside_meta", "lie_bigger_blob"])
def test_a_child_that_stalls_anywhere_is_cut_at_the_deadline(mode: str) -> None:
    started = time.monotonic()
    outcome = run_child(mode, timeout_s=2)

    assert (outcome.outcome, outcome.code) == ("failed", worker.TIMEOUT)
    assert time.monotonic() - started < 12


def test_a_child_that_exits_without_answering_is_crashed_not_timed_out() -> None:
    started = time.monotonic()
    outcome = run_child("exit_without_answer", timeout_s=30)

    assert (outcome.outcome, outcome.code) == ("failed", worker.CRASHED)
    assert time.monotonic() - started < 10


def test_a_grandchild_holding_the_pipe_does_not_delay_a_finished_answer(tmp_path: Path, child_way: str) -> None:
    pids = tmp_path / "pids.txt"
    started = time.monotonic()

    outcome = run_child("grandchild_then_answer", path=str(pids), timeout_s=30)

    assert (outcome.outcome, outcome.error_class) == ("ok", None)
    assert time.monotonic() - started < 10  # EOF를 기다리지 않는다 — 손자가 파이프를 쥐고 있다
    child_pid, grandchild_pid = map(int, pids.read_text(encoding="utf-8").split())
    assert is_cleaned_up(child_way, child_pid, grandchild_pid)  # 묶음째 죽였다


def test_a_grandchild_holding_the_pipe_does_not_hide_a_dead_child(tmp_path: Path, child_way: str) -> None:
    pids = tmp_path / "pids.txt"
    started = time.monotonic()

    outcome = run_child("grandchild_then_die_silently", path=str(pids), timeout_s=30)

    assert (outcome.outcome, outcome.code) == ("failed", worker.CRASHED)
    assert time.monotonic() - started < 10
    assert is_cleaned_up(child_way, *map(int, pids.read_text(encoding="utf-8").split()))


def test_a_hung_child_with_a_grandchild_is_killed_as_a_group_at_the_deadline(tmp_path: Path, child_way: str) -> None:
    pids = tmp_path / "pids.txt"
    started = time.monotonic()

    outcome = run_child("grandchild_then_hang", path=str(pids), timeout_s=2)

    assert (outcome.outcome, outcome.code) == ("failed", worker.TIMEOUT)
    assert time.monotonic() - started < 12
    child_pid, grandchild_pid = map(int, pids.read_text(encoding="utf-8").split())
    assert is_cleaned_up(child_way, child_pid, grandchild_pid)


# --- 답을 믿지 않는다 ---


@pytest.mark.parametrize(
    "mode",
    [
        "negative_size", "bool_size", "float_size", "million_blobs_in_head", "three_thousand_images", "count_differs", "not_json", "deep_json",
        "bad_magic", "bad_status", "wrong_shape", "surrogate_text", "refusal_with_garbage",
    ],
)
def test_a_reply_with_a_wrong_shape_is_a_parse_error(mode: str) -> None:
    outcome = run_child(mode, timeout_s=20)

    assert (outcome.outcome, outcome.code) == ("failed", worker.PARSE_ERROR), mode
    assert outcome.value is None


def test_a_head_that_lies_about_the_meta_size_is_refused_without_waiting() -> None:
    started = time.monotonic()
    outcome = run_child("huge_meta_head", timeout_s=20)

    assert (outcome.outcome, outcome.code, outcome.what) == ("failed", worker.RESULT_TOO_LARGE, "meta")
    assert time.monotonic() - started < 10


def test_picture_sizes_are_taken_off_the_remaining_limit_one_by_one() -> None:
    outcome = run_child("two_blobs_over_limit", limits=WordLimits(max_image_bytes=1000), timeout_s=20)

    assert (outcome.outcome, outcome.code, outcome.what, outcome.limit) == ("failed", worker.RESULT_TOO_LARGE, "images", 1000)


def test_a_declared_picture_size_over_the_limit_is_not_waited_for() -> None:
    started = time.monotonic()
    outcome = run_child("lie_bigger_blob", limits=WordLimits(max_image_bytes=1000), timeout_s=20)

    assert (outcome.outcome, outcome.code) == ("failed", worker.RESULT_TOO_LARGE)
    assert time.monotonic() - started < 10


def test_a_picture_the_child_cuts_short_is_crashed() -> None:
    outcome = run_child("blob_shorter_than_declared", timeout_s=20)

    assert (outcome.outcome, outcome.code) == ("failed", worker.CRASHED)


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="/proc/self/oom_score_adj는 리눅스에만 있다")
def test_the_kernel_takes_the_child_before_the_app_when_memory_runs_out() -> None:
    outcome = run("read_oom_score")

    assert (outcome.outcome, outcome.error_class) == ("ok", None)
    assert dict(outcome.value.counts) == {"n": 1000}  # type: ignore[union-attr]


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="RLIMIT_NPROC · RLIMIT_FSIZE는 리눅스에서만 건다")
def test_after_reading_the_request_the_child_can_neither_fork_nor_write_files() -> None:
    outcome = run("try_forbidden_things")

    assert (outcome.outcome, outcome.error_class) == ("ok", None)
    # root에게는 RLIMIT_NPROC가 걸리지 않는다(커널) — 서버 컨테이너는 appuser로 돈다(backend/Dockerfile)
    assert dict(outcome.value.counts) == {"fork_blocked": int(os.geteuid() != 0), "write_blocked": 1}  # type: ignore[union-attr]
    # 파이프 쓰기는 된다 — 위에서 답이 돌아왔다


def test_a_long_title_passes_the_wire() -> None:
    outcome = run("long_title")

    assert (outcome.outcome, outcome.error_class) == ("ok", None)
    assert len(outcome.value.meta[0].value) == len("긴 제목 " * 5000)  # type: ignore[union-attr]


def test_the_shape_of_the_json_is_checked_before_any_picture_is_waited_for() -> None:
    started = time.monotonic()
    outcome = run_child("bad_shape_with_big_blob_promise", timeout_s=20)

    assert (outcome.outcome, outcome.code) == ("failed", worker.PARSE_ERROR)
    assert time.monotonic() - started < 10  # 1.5억 바이트를 약속했지만 그림을 받으러 가지 않았다


def test_the_parent_measures_the_picture_hash_itself() -> None:
    outcome = run_child("sha_lies", timeout_s=20)

    assert (outcome.outcome, outcome.code) == ("failed", worker.PARSE_ERROR)


def test_control_characters_in_a_refusal_code_are_a_parse_error() -> None:
    outcome = run_child("control_char_refusal", timeout_s=20)

    assert (outcome.outcome, outcome.code) == ("failed", worker.PARSE_ERROR)
    assert "FORGED" not in repr(outcome)


# --- 보기용 사본(W7) — 같은 자식 · 같은 한도, 답은 바이트 하나 ---


def run_view_child(mode: str, **options):  # type: ignore[no-untyped-def]
    return worker.run_view_worker_sync(b"x", _target=(CHILDREN, mode), _child_module=CHILDREN, **options)


def test_the_view_entry_points_cannot_name_another_target() -> None:
    parameters = inspect.signature(worker.run_view_worker_sync).parameters

    assert {name for name in parameters if not name.startswith("_")} == {"data", "limits", "is_plain", "timeout_s", "memory_mib"}
    assert parameters["_target"].default == ("app.word.view_copy", "build_view_copy")
    assert set(inspect.signature(worker.run_view_worker).parameters) == {"data", "limits", "is_plain"}


def test_the_view_copy_comes_back_equal_to_the_in_process_one() -> None:
    for name, data in build_shapes().items():
        outcome = worker.run_view_worker_sync(data)

        assert (outcome.outcome, outcome.error_class) == ("ok", None), name
        assert outcome.value == build_view_copy(data), name
    data = build_everything()  # 수식과 스타일이 들어, 덜 꾸민 사본은 다르다
    plain = asyncio.run(worker.run_view_worker(data, is_plain=True)).value
    assert plain == build_view_copy(data, is_plain=True) != build_view_copy(data)


def test_a_file_we_do_not_take_is_refused_the_same_way_for_the_view() -> None:
    outcome = asyncio.run(worker.run_view_worker(b"%PDF-1.4"))

    assert (outcome.outcome, outcome.code) == ("rejected", "pdf")
    assert worker.run_view_worker_sync(b"x" * 11, WordLimits(max_file_bytes=10)).what == "file"


def test_a_failure_while_making_the_view_keeps_only_the_class_name() -> None:
    outcome = worker.run_view_worker_sync(b"abc", _target=(TARGETS, "raise_with_text"))

    assert (outcome.outcome, outcome.code, outcome.error_class) == ("failed", worker.PARSE_ERROR, "ValueError")
    assert "secret" not in repr(outcome)


def test_a_view_over_the_limit_stops_inside_the_child() -> None:
    outcome = worker.run_view_worker_sync(b"abc", WordLimits(max_file_bytes=1000), _target=(TARGETS, "view_too_big"))

    assert (outcome.outcome, outcome.code, outcome.what, outcome.limit) == ("failed", worker.RESULT_TOO_LARGE, "view", 2000)


@pytest.mark.parametrize("mode", ["view_no_blob", "view_two_blobs", "view_empty", "view_negative", "view_bool", "view_extra_key", "view_draft_instead", "not_json"])
def test_a_view_reply_with_a_wrong_shape_is_a_parse_error(mode: str) -> None:
    outcome = run_view_child(mode, timeout_s=20)

    assert (outcome.outcome, outcome.code, outcome.value) == ("failed", worker.PARSE_ERROR, None), mode


@pytest.mark.parametrize(("mode", "what", "limit"), [("view_lies_bigger", "view", 2000), ("view_long_meta", "meta", worker.MAX_VIEW_META_BYTES)])
def test_a_view_that_promises_too_much_is_refused_without_waiting(mode: str, what: str, limit: int) -> None:
    started = time.monotonic()
    outcome = run_view_child(mode, limits=WordLimits(max_file_bytes=1000), timeout_s=20)

    assert (outcome.outcome, outcome.code, outcome.what, outcome.limit) == ("failed", worker.RESULT_TOO_LARGE, what, limit)
    assert time.monotonic() - started < 10


def test_a_view_cut_short_is_crashed_and_a_silent_child_is_timed_out() -> None:
    assert run_view_child("view_short", timeout_s=20).code == worker.CRASHED
    assert run_view_child("never_answer", timeout_s=2).code == worker.TIMEOUT


def test_a_view_reply_is_not_taken_for_a_draft() -> None:
    assert run_view_child("view_ok", timeout_s=20).value == b"abc"
    assert run_child("view_ok", timeout_s=20).code == worker.PARSE_ERROR


# --- 기다림의 부품 ---


@contextmanager
def open_fake_pipes(reader: int, *, exit_code: int | None = None) -> Iterator[child_process.ChildPipes]:
    """띄운 자식 대신 파이프 하나 — _read_exact가 보는 것만 갖췄다."""
    stdout = os.fdopen(reader, "rb", buffering=0)
    pipes = child_process.open_pipes(cast("subprocess.Popen[bytes]", SimpleNamespace(stdin=None, stdout=stdout, poll=lambda: exit_code)))
    yield pipes
    if isinstance(pipes, child_process.WindowsPipes):
        pipes._reader.close()  # 파이프는 읽는 스레드가 닫는다
    else:
        stdout.close()


def test_reading_one_byte_at_a_time_does_not_cost_an_object_per_byte() -> None:
    import threading
    import tracemalloc

    size = 300_000
    reader, writer = os.pipe()

    def drip() -> None:
        for _ in range(size):
            os.write(writer, b"x")
        os.close(writer)

    thread = threading.Thread(target=drip)
    with open_fake_pipes(reader) as pipes:
        tracemalloc.start()
        thread.start()
        data = worker._read_exact(pipes, size, time.monotonic() + 60)
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        thread.join()

    assert data == b"x" * size
    assert peak < size * 8  # 목록에 모으면 조각마다 개체(약 34바이트)가 들어 30배쯤이다


def test_an_answer_left_by_a_child_that_is_already_gone_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    """자식이 답을 쓰고 바로 갔다 — 갔다는 것을 먼저 알아채도 파이프에 남은 답을 버리고 crashed라 하지 않는다."""
    monkeypatch.setattr(worker, "POLL_SECONDS", 0.0)
    reader, writer = os.pipe()
    os.write(writer, b"answer")

    with open_fake_pipes(reader, exit_code=0) as pipes:
        assert worker._read_exact(pipes, 6, time.monotonic() + 60) == b"answer"
    os.close(writer)
