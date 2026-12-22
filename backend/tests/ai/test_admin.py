"""관리자 AI API — GET 상태 · POST 시험(진짜 클라이언트 + 가짜 AI 서버) · 권한 · 틀린 설정으로도 앱이 뜸 · 응답에 주소 · 토큰이 없음."""

import threading
from collections.abc import Callable, Iterator

import pytest
from fastapi.testclient import TestClient

from app import main
from app.ai import llm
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

    assert data == {"is_on": False, "problems": [], "models": [], "days": 30, "uses": []}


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
    assert (model["name"], model["last_failed_at"], model["last_code"]) == ("fake", None, None) and model["last_ok_at"] is not None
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
    assert (model["last_ok_at"], model["last_code"]) == (None, "server_error") and model["last_failed_at"] is not None
    assert status["uses"][0]["failed"] == {"server_error": 1}


def test_a_slow_model_times_out(client: TestClient, sysadmin: None, fake_ai: Callable[[str], object], monkeypatch: pytest.MonkeyPatch) -> None:
    server = fake_ai("slow")
    server.slow_seconds = 3.0  # type: ignore[attr-defined]
    monkeypatch.setattr(settings, "ai_timeout_seconds", 1)

    tested = client.post("/api/admin/ai/test", json={"model": None}, headers=ADMIN).json()

    assert (tested["ok"], tested["code"]) == (False, "timeout") and 900 <= tested["latency_ms"] < 2800


def test_a_busy_gateway_slot_is_reported_as_busy(client: TestClient, sysadmin: None, fake_ai: Callable[[str], object], monkeypatch: pytest.MonkeyPatch) -> None:
    fake_ai("normal")
    monkeypatch.setattr(llm, "_in_flight", 2)  # 자리가 모두 찼다

    tested = client.post("/api/admin/ai/test", json={"model": None}, headers=ADMIN).json()

    assert (tested["ok"], tested["code"]) == (False, "busy")
    monkeypatch.setattr(llm, "_in_flight", 0)
