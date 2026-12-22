"""메일 설정 — 켜짐 판정 · 빠진 env 이름 목록(값은 없다) · 빈 글이 와도 int · bool 기본값."""

import pytest

from app.settings import Settings


def make_settings(**overrides: str) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[call-arg]


def test_mail_is_off_until_host_from_domain_and_public_url_are_all_set() -> None:
    assert make_settings().is_mail_configured() is False
    assert make_settings().list_missing_mail_settings() == ["SMTP_HOST", "MAIL_FROM", "MAIL_DOMAIN", "APP_PUBLIC_URL"]
    partial = make_settings(smtp_host="relay.test", mail_from="a@b.test")
    assert partial.list_missing_mail_settings() == ["MAIL_DOMAIN", "APP_PUBLIC_URL"]
    full = make_settings(smtp_host="relay.test", mail_from="a@b.test", mail_domain="b.test", app_public_url="http://x.test")
    assert (full.is_mail_configured(), full.list_missing_mail_settings()) == (True, [])


def test_blank_values_count_as_missing_and_no_value_is_listed() -> None:
    settings = make_settings(smtp_host="  ", mail_from="secret-sender@b.test", mail_domain="b.test", app_public_url="http://x.test", smtp_password="pw-do-not-list")

    assert settings.list_missing_mail_settings() == ["SMTP_HOST"]
    assert all(name.isupper() and "@" not in name for name in settings.list_missing_mail_settings())


def test_defaults_match_the_compose_fallbacks() -> None:
    settings = make_settings()
    assert (settings.smtp_port, settings.smtp_starttls, settings.review_digest_minutes) == (25, False, 30)


def test_an_empty_env_value_for_the_int_would_not_boot_which_is_why_compose_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMTP_PORT", "")
    with pytest.raises(ValueError, match="smtp_port"):
        Settings(_env_file=None)  # type: ignore[call-arg]
