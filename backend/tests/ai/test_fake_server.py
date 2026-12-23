"""가짜 AI(scripts/fake_ai_server.py) — 진짜 클라이언트로 받아 보고, task별 답 · 장면(503 · 느림 · 울타리 · 숫자 빠뜨림 · 잘림 · null)을 돌리는 중에 바꾼다."""

import asyncio
import json
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator

import pytest

from app.ai.client import AiCallError, AiEndpoint, call_chat
from app.ai.llm import read_complete_items, read_json_object, wrap_data
from scripts.fake_ai_server import DEFAULT_PORT, build_server, translate_text

Starter = Callable[[str], str]


@pytest.fixture
def fake_ai() -> Iterator[Starter]:
    servers = []

    def start(mode: str = "normal") -> str:
        server = build_server(0, mode)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_port}"

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def ask(base: str, task: str, payload: dict) -> object:
    messages = [{"role": "system", "content": "sys"}, {"role": "user", "content": wrap_data({"task": task, **payload})}]
    return asyncio.run(call_chat(AiEndpoint("fake", f"{base}/v1", "fake"), messages, max_tokens=100, timeout=5))


def set_mode(base: str, mode: str, **extra: object) -> int:
    request = urllib.request.Request(f"{base}/_mode", json.dumps({"mode": mode, **extra}).encode(), method="POST")
    try:
        with urllib.request.urlopen(request, timeout=5) as response:  # noqa: S310 -- 127.0.0.1의 시험 서버
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code


def translate(base: str, *texts: str) -> list[str]:
    reply = ask(base, "translate", {"items": [{"key": f"k{i:02}", "kind": "text", "text": text} for i, text in enumerate(texts)]})
    data = read_json_object(reply.content, ("items",))  # type: ignore[attr-defined]
    assert data is not None and [item["key"] for item in data["items"]] == [f"k{i:02}" for i in range(len(texts))]  # 열쇠는 받은 그대로
    return [item["text"] for item in data["items"]]


def test_translation_swaps_known_korean_words_and_keeps_numbers_icons_and_english(fake_ai: Starter) -> None:
    base = fake_ai()

    out = translate(base, "30분 동안 :icon[goggles] 보안경을 착용한다.", "절차", "Already English 5 mg", "모르는낱말")

    assert out[0].startswith("30 minutes ") and ":icon[goggles]" in out[0] and "safety goggles" in out[0] and "Wear" in out[0]
    assert out[1:] == ["Procedures", "Already English 5 mg", "모르는낱말"]  # 모르는 한글은 그대로 남는다(검사가 잡을 자리)


def test_units_change_only_right_after_a_number() -> None:
    assert translate_text("2시간 뒤 3분 안에 10초") == "2 hours 뒤 3 minutes within 10 seconds"
    assert "분" in translate_text("분류")  # 숫자 없이 붙은 한글 낱말은 단위가 아니다


def test_the_check_task_flags_pairs_whose_numbers_differ(fake_ai: Starter) -> None:
    reply = ask(fake_ai(), "check", {"pairs": [{"key": "k47", "kind": "text", "en": "within 30 minutes", "ko": "30분 안에"}, {"key": "r08", "kind": "text", "en": "within 30 hours", "ko": "30분 안에"}]})

    items = read_json_object(reply.content, ("items",))["items"]  # type: ignore[attr-defined]
    assert items[0] == {"key": "k47", "verdict": "ok"}
    assert (items[1]["key"], items[1]["verdict"], items[1]["note_en"] != "", items[1]["note_ko"] != "") == ("r08", "meaning", True, True)


def test_the_correct_task_puts_the_korean_value_into_the_english_and_names_the_busiest_chapter(fake_ai: Starter) -> None:
    items = [
        {"key": "k47", "kind": "number", "en": "Install it within 30 minutes.", "ko": "20분 안에 설치한다.", "differs_en": "30 minutes", "differs_ko": "20분"},
        {"key": "r08", "kind": "unit", "en": "Dry it for 24 minutes.", "ko": "24시간 말린다.", "differs_en": "24 minutes", "differs_ko": "24시간"},
        {"key": "m11", "kind": "meaning", "en": "Turn it on.", "ko": "끈다.", "differs_en": "on", "differs_ko": "끈다"},
    ]
    chapters = [{"number": "1", "ko": "목적", "en": "Purpose", "block": 0, "warn": 3}, {"number": "5", "ko": "절차", "en": "Procedures", "block": 2, "warn": 0}]

    data = read_json_object(ask(fake_ai(), "correct", {"items": items, "chapters": chapters}).content, ("summary", "items"))  # type: ignore[attr-defined]

    assert data is not None and [(item["key"], item["side"], item["text"]) for item in data["items"]] == [
        ("k47", "en", "Install it within 20 minutes."), ("r08", "en", "Dry it for 24 hours."), ("m11", "none", ""),
    ]
    assert data["summary"] == {"ko": "5장 절차에 할 일이 가장 많습니다.", "en": "Most of the work is in chapter 5, Procedures."}


def test_the_terms_task_finds_a_term_with_two_names(fake_ai: Starter) -> None:
    pairs = [{"ko": "배지를 거른다", "en": "Filter the media"}, {"ko": "배지를 버린다", "en": "Discard the medium"}, {"ko": "세척액", "en": "Cleaning solution"}]

    found = [read_json_object(ask(fake_ai(), "terms", {"pairs": sent}).content, ("items",)) for sent in (pairs, pairs[1:])]  # type: ignore[attr-defined]

    assert found == [{"items": [{"ko": "배지", "en": ["media", "medium"]}]}, {"items": []}]


def test_ping_and_unknown_tasks(fake_ai: Starter) -> None:
    base = fake_ai()

    assert json.loads(ask(base, "ping", {}).content) == {"items": [{"n": 1, "text": "ok"}]}  # type: ignore[attr-defined]
    with pytest.raises(AiCallError) as caught:
        ask(base, "poetry", {})
    assert caught.value.code == "client_error"  # 400


def test_switching_the_mode_while_running(fake_ai: Starter) -> None:
    base = fake_ai()
    assert translate(base, "절차") == ["Procedures"]

    assert set_mode(base, "503") == 200
    with pytest.raises(AiCallError) as caught:
        translate(base, "절차")
    assert caught.value.code == "server_error"

    assert set_mode(base, "normal") == 200
    assert translate(base, "절차") == ["Procedures"]
    assert set_mode(base, "bogus") == 400


def test_drop_number_removes_the_digits_from_the_translation(fake_ai: Starter) -> None:
    base = fake_ai("drop-number")

    assert translate(base, "30분 안에 1.5 mg") == [" minutes within  mg"]


def test_fence_mode_wraps_the_answer_in_thinking_a_code_fence_and_chatter(fake_ai: Starter) -> None:
    reply = ask(fake_ai("fence"), "translate", {"items": [{"key": "k47", "text": "절차"}]})

    assert reply.content.startswith("Thinking") and "```json" in reply.content and reply.content.endswith("Hope it helps.")  # type: ignore[attr-defined]
    assert read_json_object(reply.content, ("items",)) == {"items": [{"key": "k47", "text": "Procedures"}]}  # type: ignore[attr-defined]


def test_cut_mode_stops_halfway_with_finish_reason_length(fake_ai: Starter) -> None:
    reply = ask(fake_ai("cut"), "translate", {"items": [{"key": f"k{i:02}", "text": f"절차 {i}"} for i in range(1, 7)]})

    assert reply.is_cut  # type: ignore[attr-defined]
    kept = read_complete_items(reply.content)  # type: ignore[attr-defined]
    assert 0 < len(kept) < 6 and kept[0] == {"key": "k01", "text": "Procedures 1"}


def test_null_mode_answers_with_null_content(fake_ai: Starter) -> None:
    reply = ask(fake_ai("null"), "ping", {})

    assert reply.content == ""  # type: ignore[attr-defined]


def test_slow_mode_waits_the_given_seconds_and_the_client_times_out(fake_ai: Starter) -> None:
    base = fake_ai()
    set_mode(base, "slow", seconds=1.5)
    messages = [{"role": "user", "content": wrap_data({"task": "ping"})}]
    started = time.monotonic()

    with pytest.raises(AiCallError) as caught:
        asyncio.run(call_chat(AiEndpoint("fake", f"{base}/v1", "fake"), messages, max_tokens=10, timeout=0.3))

    assert caught.value.code == "timeout" and time.monotonic() - started < 1.4


def test_the_default_port_is_9789() -> None:
    assert DEFAULT_PORT == 9789
