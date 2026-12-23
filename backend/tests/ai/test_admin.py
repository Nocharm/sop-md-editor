"""관리자 AI API — GET 상태 · POST 시험(진짜 클라이언트 + 가짜 AI 서버) · 권한 · 틀린 설정으로도 앱이 뜸 · 응답에 주소 · 토큰이 없음."""

import json
import logging
import random
import threading
from collections.abc import Callable, Iterator
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import clock, main
from app.ai import client as ai_client
from app.ai.client import AiCallError
from app.ai import llm, usage
from app.ai.models import AiCall
from app.db import SessionLocal
from app.settings import settings
from scripts.fake_ai_server import build_server
from tests.documents import as_user, run_async
from tests.ai import read_calls

ADMIN = as_user("dev.admin")
TOKEN = "tok-synthetic-123"


@pytest.fixture
def fake_ai(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[[str], object]]:
    """AI를 켜고 가짜 AI 서버(장면 바꾸기)에 물린다 — 모델 이름 fake."""
    servers = []

    def start(mode: str = "normal") -> object:
        server = build_server(0, mode)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        servers.append(server)
        monkeypatch.setattr(settings, "ai_enabled", True)
        monkeypatch.setattr(settings, "ai_base_url", f"http://127.0.0.1:{server.server_port}/v1")
        monkeypatch.setattr(settings, "ai_model", "fake")
        monkeypatch.setattr(settings, "ai_api_token", TOKEN)
        return server

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


def test_non_admins_get_403_on_both_routes(client: TestClient, sysadmin: None) -> None:
    member = as_user("qa.member")

    assert client.get("/api/admin/ai", headers=member).status_code == 403
    assert client.post("/api/admin/ai/test", json={"model": None}, headers=member).status_code == 403


def test_the_status_while_off_is_empty_not_an_error(client: TestClient, sysadmin: None) -> None:
    data = client.get("/api/admin/ai", headers=ADMIN).json()

    assert data == {"is_on": False, "is_private_only": True, "problems": [], "models": [], "days": 30, "uses": []}


def test_the_test_button_while_off_says_off(client: TestClient, sysadmin: None) -> None:
    data = client.post("/api/admin/ai/test", json={"model": None}, headers=ADMIN).json()

    assert data == {"ok": False, "code": "off", "model": "", "latency_ms": 0}


@pytest.mark.parametrize(
    ("endpoints", "base_url", "model", "problems"),
    [("[{", "", "", ["bad_endpoints"]), ("", "gopher://x", "m", ["bad_url"]), ("", "http://gw.example/v1", "", ["no_model"])],
)
def test_a_wrong_setting_still_boots_the_app_and_shows_only_the_problem_name(
    monkeypatch: pytest.MonkeyPatch, endpoints: str, base_url: str, model: str, problems: list[str]
) -> None:
    for name, value in (("ai_enabled", True), ("ai_endpoints", endpoints), ("ai_base_url", base_url), ("ai_model", model), ("ai_api_token", TOKEN), ("app_sysadmins", "dev.admin")):
        monkeypatch.setattr(settings, name, value)

    with TestClient(main.app) as app_client:  # lifespan이 AI 설정에 걸려 죽지 않는다
        assert app_client.get("/api/health").status_code == 200
        data = app_client.get("/api/admin/ai", headers=ADMIN).json()
        tested = app_client.post("/api/admin/ai/test", json={"model": None}, headers=ADMIN).json()

    assert (data["is_on"], data["problems"], data["models"]) == (False, problems, [] if "bad_endpoints" in problems else data["models"])
    assert tested["code"] == "bad_config" and not tested["ok"]
    assert TOKEN not in str(data) and "gw.example" not in str(data)


def test_a_good_test_reports_ok_and_the_status_then_shows_the_model_and_usage(client: TestClient, sysadmin: None, fake_ai: Callable[[str], object]) -> None:
    fake_ai("normal")

    tested = client.post("/api/admin/ai/test", json={"model": None}, headers=ADMIN).json()
    status = client.get("/api/admin/ai", headers=ADMIN).json()

    assert (tested["ok"], tested["code"], tested["model"]) == (True, "ok", "fake") and isinstance(tested["latency_ms"], int)
    assert status["is_on"] is True and status["problems"] == [] and status["days"] == 30
    [model] = status["models"]
    assert (model["name"], model["state"], model["last_failed_at"], model["last_code"]) == ("fake", "ok", None, None) and model["last_ok_at"] is not None
    assert model["median_ms"] == run_async(client, read_calls)[0].duration_ms
    [use] = status["uses"]
    assert (use["feature"], use["calls"], use["items"], use["failed"]) == ("test", 1, 1, {}) and use["tokens"] > 0 and use["median_ms"] is not None
    assert [(row.feature, row.login_id, row.code) for row in run_async(client, read_calls)] == [("test", "dev.admin", "ok")]
    assert TOKEN not in str(status) and "127.0.0.1" not in str(status)


def test_the_test_names_the_model_when_given_and_rejects_an_unknown_one(client: TestClient, sysadmin: None, fake_ai: Callable[[str], object]) -> None:
    fake_ai("normal")

    named = client.post("/api/admin/ai/test", json={"model": "fake"}, headers=ADMIN).json()
    unknown = client.post("/api/admin/ai/test", json={"model": "nope"}, headers=ADMIN).json()

    assert (named["ok"], named["model"]) == (True, "fake")
    assert unknown == {"ok": False, "code": "unknown_model", "model": "nope", "latency_ms": 0}


def test_a_down_model_shows_the_failure_code_once_without_retrying(client: TestClient, sysadmin: None, fake_ai: Callable[[str], object]) -> None:
    fake_ai("503")

    tested = client.post("/api/admin/ai/test", json={"model": None}, headers=ADMIN).json()
    status = client.get("/api/admin/ai", headers=ADMIN).json()

    assert (tested["ok"], tested["code"]) == (False, "refused")
    [model] = status["models"]
    assert (model["state"], model["last_ok_at"], model["median_ms"], model["last_code"]) == ("failed", None, None, "server_error") and model["last_failed_at"] is not None
    assert status["uses"][0]["failed"] == {"server_error": 1}


def test_a_model_is_judged_by_its_latest_result_and_timed_by_its_answers(client: TestClient, sysadmin: None, fake_ai: Callable[[str], object], monkeypatch: pytest.MonkeyPatch) -> None:
    fake_ai("normal")
    monkeypatch.setattr(settings, "ai_allow_public_address", True)

    def read_status() -> tuple[bool, dict]:
        status = client.get("/api/admin/ai", headers=ADMIN).json()
        return status["is_private_only"], status["models"][0]

    async def add(*calls: tuple[str, int, int]) -> None:
        async with SessionLocal() as session:
            session.add_all(AiCall(login_id="a", feature="draft", model="fake", code=code, duration_ms=ms, created_at=clock.now() - timedelta(days=days)) for code, ms, days in calls)
            await session.commit()

    is_private_only, unused = read_status()
    run_async(client, lambda: add(("ok", 200, 3), ("ok", 400, 2), ("ok", 9000, 1), ("ok", 5, 40), ("timeout", 60000, 0)))  # 40일 앞의 것은 세지 않는다
    _, failed = read_status()
    run_async(client, lambda: add(("ok", 400, 0)))
    _, answered = read_status()

    assert (is_private_only, unused["state"], unused["median_ms"]) == (False, "unused", None)
    assert [(model["state"], model["median_ms"], model["last_code"]) for model in (failed, answered)] == [("failed", 400, "timeout"), ("ok", 400, "timeout")]
    assert run_async(client, lambda: usage.read_daily_calls(7)) == [0, 0, 0, 1, 1, 1, 2]


def test_a_slow_model_times_out(client: TestClient, sysadmin: None, fake_ai: Callable[[str], object], monkeypatch: pytest.MonkeyPatch) -> None:
    server = fake_ai("slow")
    server.slow_seconds = 3.0  # type: ignore[attr-defined]
    monkeypatch.setattr(settings, "ai_timeout_seconds", 1)

    tested = client.post("/api/admin/ai/test", json={"model": None}, headers=ADMIN).json()

    assert (tested["ok"], tested["code"]) == (False, "timeout") and 900 <= tested["latency_ms"] < 2800


def test_a_busy_gateway_slot_is_reported_as_busy(client: TestClient, sysadmin: None, fake_ai: Callable[[str], object], monkeypatch: pytest.MonkeyPatch) -> None:
    fake_ai("normal")
    monkeypatch.setattr(llm, "BUSY_WAIT_SECONDS", 0.2)
    monkeypatch.setattr(llm, "_in_flight", 2)  # 자리가 모두 찼다(기다려도 안 빈다)

    tested = client.post("/api/admin/ai/test", json={"model": None}, headers=ADMIN).json()

    assert (tested["ok"], tested["code"]) == (False, "busy")
    monkeypatch.setattr(llm, "_in_flight", 0)


# --- 틀린 설정은 500도 로그 속 주소 · 토큰도 되지 않는다 ---------------------------------------------------------------------------

SECRET = "SECRET-TOKEN-AAA"
GW = "http://127.0.0.1:9/v1"  # 닫힌 포트 — 밖으로 나가지 않는다
SHAPES: list[tuple[str, dict[str, str], str | None]] = [
    ("bracket host", {"ai_base_url": "http://[gw-host.example]/v1", "ai_model": "m"}, "bad_url"),
    ("open bracket", {"ai_base_url": "http://[gw-host/v1", "ai_model": "m"}, "bad_url"),
    ("blank url", {"ai_base_url": " ", "ai_model": "m"}, "bad_url"),
    ("two dots", {"ai_base_url": "http://gw..example/v1", "ai_model": "m"}, "bad_url"),
    ("text port", {"ai_base_url": "http://127.0.0.1:port/v1", "ai_model": "m"}, "bad_url"),
    ("port out of range", {"ai_base_url": "http://127.0.0.1:99999/v1", "ai_model": "m"}, "bad_url"),
    ("korean path", {"ai_base_url": GW + "/한글", "ai_model": "m"}, "bad_url"),
    ("models of objects", {"ai_endpoints": json.dumps([{"name": "a", "base_url": GW, "models": [{"id": "m1"}]}])}, "bad_endpoints"),
    ("model as list", {"ai_endpoints": json.dumps([{"name": "a", "base_url": GW, "model": ["m1"]}])}, "bad_endpoints"),
    ("same name and model twice", {"ai_endpoints": json.dumps([{"name": "a", "base_url": GW, "model": "m1"}, {"name": "a", "base_url": GW + "/x", "model": "m1"}])}, "bad_endpoints"),
    ("same name, other models", {"ai_endpoints": json.dumps([{"name": "a", "base_url": GW, "model": "m1"}, {"name": "a", "base_url": GW + "/x", "model": "m2"}])}, None),
    ("name not text", {"ai_endpoints": json.dumps([{"name": 5, "base_url": GW, "model": "m1"}])}, "bad_endpoints"),
    ("korean token", {"ai_base_url": GW, "ai_model": "m", "ai_api_token": "<토큰 — " + SECRET + ">"}, "bad_token"),
    ("token with newline", {"ai_base_url": GW, "ai_model": "m", "ai_api_token": SECRET + "\nBBB"}, "bad_token"),
    ("endpoint token with newline", {"ai_endpoints": json.dumps([{"name": "a", "base_url": GW, "model": "m1", "token": SECRET + "\nBBB"}])}, "bad_token"),
    ("token null is no token", {"ai_endpoints": json.dumps([{"name": "a", "base_url": GW, "model": "m1", "token": None}])}, None),
    ("public ip written in the url", {"ai_base_url": "http://8.8.8.8/v1", "ai_model": "m"}, "public_address"),
]


def read_config_into(monkeypatch: pytest.MonkeyPatch, values: dict[str, str]) -> None:
    for name in ("ai_base_url", "ai_api_token", "ai_model", "ai_endpoints"):
        monkeypatch.setattr(settings, name, values.get(name, ""))
    monkeypatch.setattr(settings, "ai_enabled", True)


@pytest.mark.parametrize(("title", "values", "problem"), SHAPES, ids=[shape[0] for shape in SHAPES])
def test_no_wrong_setting_makes_a_500_and_no_log_or_answer_carries_the_address_or_the_token(
    client: TestClient, sysadmin: None, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, title: str, values: dict[str, str], problem: str | None
) -> None:
    read_config_into(monkeypatch, values)
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(llm, "RETRY_PAUSE_SECONDS", 0.01)

    status = client.get("/api/admin/ai", headers=ADMIN)  # raise_server_exceptions 기본값 — 500이면 예외가 그대로 올라온다
    tested = client.post("/api/admin/ai/test", json={"model": None}, headers=ADMIN)

    assert (status.status_code, tested.status_code) == (200, 200), title
    assert status.json()["problems"] == ([problem] if problem else []), title
    assert (tested.json()["code"] == "bad_config") is (problem is not None), title
    logs = "\n".join(f"{record.getMessage()} {record.exc_text or ''}" for record in caplog.records if not record.name.startswith("aiosqlite"))
    for secret in (SECRET, "gw-host", "gw..example", "127.0.0.1:port", "8.8.8.8"):
        assert secret not in logs + status.text + tested.text, title


def test_a_malformed_setting_that_passes_the_checks_still_ends_as_a_code_not_a_crash(client: TestClient, sysadmin: None, monkeypatch: pytest.MonkeyPatch) -> None:
    read_config_into(monkeypatch, {"ai_base_url": GW, "ai_model": "m", "ai_api_token": SECRET})
    monkeypatch.setattr(llm, "RETRY_PAUSE_SECONDS", 0.01)

    tested = client.post("/api/admin/ai/test", json={"model": None}, headers=ADMIN).json()  # 닫힌 포트 — 접속 실패

    assert (tested["ok"], tested["code"]) == (False, "refused")


def test_random_garbage_settings_never_raise_and_name_only_known_problems() -> None:
    rng = random.Random(20261222)
    pieces = ["http://", "https://", "[", "]", "..", " ", "\n", "한글", ":", "99999", "@", "/", "gw", "8.8.8.8", "127.0.0.1", "::1", "{", '"', "null", "\x00", "%", "é"]
    allowed = {"bad_endpoints", "bad_url", "bad_token", "no_model", "public_address"}
    saved = (settings.ai_enabled, settings.ai_base_url, settings.ai_api_token, settings.ai_model, settings.ai_endpoints)
    settings.ai_enabled = True
    try:
        for _ in range(400):
            settings.ai_base_url = "".join(rng.choice(pieces) for _ in range(rng.randint(0, 7)))
            settings.ai_api_token = "".join(rng.choice(pieces) for _ in range(rng.randint(0, 4)))
            settings.ai_model = rng.choice(["", "m", "한글"])
            settings.ai_endpoints = rng.choice(["", "".join(rng.choice(pieces) for _ in range(rng.randint(0, 5))), json.dumps([{"name": rng.choice(pieces), "base_url": settings.ai_base_url, "model": rng.choice(["m", None, 5]), "token": rng.choice([None, "t", 5, "토"]), "models": rng.choice([[], ["x"], [1], "x", None])}])])
            config = llm.read_ai_config()
            assert set(config.problems) <= allowed
            for endpoint in config.endpoints:
                if ai_client.is_usable_url(endpoint.base_url):
                    conn, path = ai_client.open_connection(endpoint)
                    assert path.endswith("/chat/completions")
                    conn.close()
                else:
                    with pytest.raises(AiCallError) as caught:
                        ai_client.open_connection(endpoint)
                    assert caught.value.code == "config"
    finally:
        settings.ai_enabled, settings.ai_base_url, settings.ai_api_token, settings.ai_model, settings.ai_endpoints = saved


def test_a_public_address_found_while_connecting_is_reported_then_cleared_by_a_good_answer(
    client: TestClient, sysadmin: None, fake_ai: Callable[[str], object], monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_ai("normal")
    real = ai_client.is_public_address
    monkeypatch.setattr(ai_client, "is_public_address", lambda _address: True)  # 이름이 공인 IP로 풀린 것으로

    tested = client.post("/api/admin/ai/test", json={"model": None}, headers=ADMIN).json()
    status = client.get("/api/admin/ai", headers=ADMIN).json()

    assert (tested["ok"], tested["code"]) == (False, "public_address")
    assert status["problems"] == ["public_address"] and status["models"][0]["last_code"] == "public_address"
    monkeypatch.setattr(ai_client, "is_public_address", real)
    assert client.post("/api/admin/ai/test", json={"model": None}, headers=ADMIN).json()["ok"] is True
    assert client.get("/api/admin/ai", headers=ADMIN).json()["problems"] == []


def test_the_allow_flag_lets_a_public_looking_address_pass(client: TestClient, sysadmin: None, monkeypatch: pytest.MonkeyPatch) -> None:
    read_config_into(monkeypatch, {"ai_base_url": "http://8.8.8.8/v1", "ai_model": "m"})
    assert client.get("/api/admin/ai", headers=ADMIN).json()["problems"] == ["public_address"]

    monkeypatch.setattr(settings, "ai_allow_public_address", True)

    assert client.get("/api/admin/ai", headers=ADMIN).json()["problems"] == []
