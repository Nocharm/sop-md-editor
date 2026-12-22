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
    assert (settings.smtp_port, settings.smtp_security, settings.smtp_allow_plaintext_auth, settings.smtp_ca_file, settings.review_digest_minutes) == (
        25, "none", False, "", 30
    )


def test_an_empty_env_value_for_the_int_would_not_boot_which_is_why_compose_falls_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMTP_PORT", "")
    with pytest.raises(ValueError, match="smtp_port"):
        Settings(_env_file=None)  # type: ignore[call-arg]


FULL = {"smtp_host": "relay.test", "mail_from": "a@b.test", "mail_domain": "b.test", "app_public_url": "http://x.test"}


@pytest.mark.parametrize(
    ("overrides", "problem"),
    [
        ({"smtp_security": "ssl"}, "bad_security"),
        ({"smtp_username": "u", "smtp_password": "p"}, "plaintext_auth_not_allowed"),
        ({"smtp_username": "u", "smtp_security": "starttls"}, "password_missing"),
        ({"smtp_ca_file": "/no/such/ca.pem"}, "ca_file_unreadable"),
        ({"mail_from": "SOP Editor"}, "mail_from_invalid"),
        ({"mail_from": "a@b.test, c@d.test"}, "mail_from_invalid"),
        ({"mail_from": "SOP <a@b.test"}, "mail_from_invalid"),
    ],
)
def test_an_unusable_setting_turns_mail_off_and_is_named_without_its_value(overrides: dict[str, str], problem: str) -> None:
    settings = make_settings(**{**FULL, **overrides})

    assert problem in settings.list_mail_problems()
    assert settings.is_mail_configured() is False
    assert settings.list_missing_mail_settings() == []  # 비어 있는 것이 아니라 쓸 수 없는 것
    assert all(value not in problem for value in ("/no/such", "SOP", "relay"))


def test_a_complete_valid_setting_has_no_problem(tmp_path: pytest.TempPathFactory) -> None:
    ca = tmp_path / "ca.pem"  # type: ignore[operator]
    ca.write_text("x")
    for overrides in (
        {},
        {"smtp_security": "TLS"},
        {"smtp_security": "starttls", "smtp_username": "u", "smtp_password": "p", "smtp_ca_file": str(ca)},
        {"smtp_security": "none", "smtp_username": "u", "smtp_password": "p", "smtp_allow_plaintext_auth": "true"},
        {"mail_from": "SOP 편집기 <noreply@b.test>"},
    ):
        settings = make_settings(**{**FULL, **overrides})
        assert (settings.list_mail_problems(), settings.is_mail_configured()) == ([], True), overrides


def test_a_leading_at_sign_in_the_mail_domain_is_dropped() -> None:
    settings = make_settings(**{**FULL, "mail_domain": " @b.test "})

    assert settings.read_mail_domain() == "b.test"
    assert settings.is_mail_configured() is True
    assert make_settings(**{**FULL, "mail_domain": "@"}).list_missing_mail_settings() == ["MAIL_DOMAIN"]


def test_a_bad_security_value_does_not_stop_the_app_from_loading() -> None:
    assert make_settings(smtp_security="whatever").read_smtp_security() == "whatever"  # 기동은 산다 — 메일만 꺼진다
