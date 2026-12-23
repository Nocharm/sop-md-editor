"""Test fixtures — fresh sqlite DB per session, app client with lifespan (migrations)."""
# 출처: sop-archivist backend/tests/conftest.py (2026-12-21 복사 후 수정)

import os
import pathlib
from collections.abc import Iterator

# app.settings import 전에 테스트 DB로 고정 — 개발용 dev.db를 건드리지 않는다.
# pytest-xdist 작업자(gw0, gw1 …)는 저마다 파일을 따로 써서 서로의 정리를 밟지 않는다.
_WORKER = os.environ.get("PYTEST_XDIST_WORKER", "")
_TEST_DB = pathlib.Path(__file__).resolve().parent.parent / (f"test_smde_{_WORKER}.db" if _WORKER else "test_smde.db")
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_TEST_DB}"
_TEST_DB.unlink(missing_ok=True)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import child_process  # noqa: E402
from app.main import app  # noqa: E402
from app.settings import settings  # noqa: E402


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "slow: takes seconds; `-m \"not slow\"` skips it")


@pytest.fixture
def sysadmin(monkeypatch: pytest.MonkeyPatch) -> None:
    """dev.admin을 시스템 관리자로 — 관리자 전용 라우트 시험이 쓴다."""
    monkeypatch.setattr(settings, "app_sysadmins", "dev.admin")


@pytest.fixture(params=["posix", "windows"])
def child_way(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> str:
    """자식과 주고받는 두 길 — 갈림 하나(app/child_process.py)를 바꿔 윈도우 개발 PC의 길도 여기서 돌린다."""
    if request.param == "posix" and os.name == "nt":
        pytest.skip("poll · 프로세스 묶음은 윈도우에 없다")
    monkeypatch.setattr(child_process, "IS_WINDOWS", request.param == "windows")
    return request.param


@pytest.fixture(scope="session")
def client() -> Iterator[TestClient]:
    # context manager 진입 시 lifespan 실행 → 마이그레이션 적용
    with TestClient(app) as test_client:
        yield test_client
