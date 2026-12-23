"""EQUIS 설정 — 켜짐 판정 · 빠진 env 이름 · 쓸 수 없는 값의 코드(값은 없다). 무엇이 틀려도 기동은 된다."""

import pytest

from app.settings import Settings

FULL = {"n8n_query_url": "http://n8n.test:5678/webhook/query", "equis_edw_table": "edw_test.EQUIS_TEST_TABLE", "equis_doc_url_base": "https://equis.test/"}


def make_settings(**overrides: str) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[call-arg]


def test_the_lookup_is_on_with_the_webhook_and_the_table() -> None:
    full = make_settings(**FULL)

    assert (full.is_equis_configured(), full.list_missing_equis_settings(), full.list_equis_problems()) == (True, [], [])
    assert full.read_equis_doc_url_base() == "https://equis.test"


def test_without_the_link_base_only_the_link_is_missing() -> None:
    blank, broken = make_settings(**{**FULL, "equis_doc_url_base": " "}), make_settings(**{**FULL, "equis_doc_url_base": "javascript:alert(1)//"})

    assert (blank.is_equis_configured(), blank.list_missing_equis_settings(), blank.list_equis_problems()) == (True, ["EQUIS_DOC_URL_BASE"], [])
    assert (broken.is_equis_configured(), broken.list_missing_equis_settings(), broken.list_equis_problems()) == (True, [], ["bad_doc_url"])
    assert blank.read_equis_doc_url_base() == broken.read_equis_doc_url_base() == ""


def test_nothing_set_means_off() -> None:
    assert make_settings().is_equis_configured() is False
    assert make_settings().list_missing_equis_settings() == ["N8N_QUERY_URL", "EQUIS_EDW_TABLE", "EQUIS_DOC_URL_BASE"]
    assert make_settings().list_equis_problems() == []


@pytest.mark.parametrize(
    ("name", "value", "problem"),
    [
        ("n8n_query_url", "n8n.test/webhook/query", "bad_query_url"),
        ("n8n_query_url", "file:///etc/passwd", "bad_query_url"),
        ("n8n_query_url", "http://[bad/webhook", "bad_query_url"),
        ("n8n_query_url", "http://n8n.test:port/webhook", "bad_query_url"),
        ("n8n_query_url", "http://<웹훅 주소>/webhook", "bad_query_url"),
        ("n8n_query_url", "http://user:pw@n8n.test/webhook", "bad_query_url"),
        ("equis_edw_table", "EQUIS_TEST_TABLE", "bad_table"),
        ("equis_edw_table", "edw_test.EQUIS TEST", "bad_table"),
        ("equis_edw_table", "edw_test.X]; DROP TABLE Y--", "bad_table"),
        ("equis_edw_table", "db.edw_test.EQUIS_TEST_TABLE", "bad_table"),
    ],
)
def test_an_unusable_value_turns_the_lookup_off_and_is_named_without_the_value(name: str, value: str, problem: str) -> None:
    settings = make_settings(**{**FULL, name: value})

    assert settings.is_equis_configured() is False
    assert (settings.list_missing_equis_settings(), settings.list_equis_problems()) == ([], [problem])
