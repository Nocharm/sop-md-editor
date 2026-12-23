"""EQUIS 시험 고정물 — 조회를 켜고 가짜 웹훅을 끼운다. 받아 둔 줄과 묻고 있는 번호는 시험마다 비운다."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from app.equis import client as equis_client
from app.equis import service
from app.settings import settings
from tests.documents import run_async
from tests.equis import DOC_URL_BASE, QUERY_URL, SCHEMA, TABLE, FakeEquis, clear_lookups


@pytest.fixture
def webhook(monkeypatch: pytest.MonkeyPatch) -> FakeEquis:
    """켠 설정 + 가짜 웹훅 — DB는 쓰지 않는다."""
    fake = FakeEquis()
    monkeypatch.setattr(equis_client, "_urlopen", fake)
    monkeypatch.setattr(settings, "n8n_query_url", QUERY_URL)
    monkeypatch.setattr(settings, "equis_edw_table", f"{SCHEMA}.{TABLE}")
    monkeypatch.setattr(settings, "equis_doc_url_base", DOC_URL_BASE)
    return fake


@pytest.fixture
def equis(client: TestClient, webhook: FakeEquis) -> Iterator[FakeEquis]:
    run_async(client, clear_lookups)
    yield webhook
    if webhook.gate is not None:
        webhook.gate.set()
    run_async(client, service.stop_lookups)
    run_async(client, clear_lookups)


@pytest.fixture
def equis_off(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("n8n_query_url", "equis_edw_table", "equis_doc_url_base"):
        monkeypatch.setattr(settings, name, "")
