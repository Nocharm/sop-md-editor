"""받는 주소 · 링크 만들기 — <로그인 id>@<도메인>, 쓸 수 없는 글자는 None."""

import pytest

from app.mail.addresses import build_app_link, build_mail_address
from app.settings import settings


@pytest.mark.parametrize(
    ("login_id", "expected"),
    [
        ("qa.member", "qa.member@mail.test"),
        ("Hong_Gil-dong+sop", "Hong_Gil-dong+sop@mail.test"),
        ("  qa.lead ", "qa.lead@mail.test"),
        ("a" * 64, "a" * 64 + "@mail.test"),
    ],
)
def test_a_plain_login_id_becomes_an_address(login_id: str, expected: str) -> None:
    assert build_mail_address(login_id, "mail.test") == expected


@pytest.mark.parametrize(
    "login_id",
    ["", "a b", "a@b", "<a>", "a,b", "a;b", "a\nb", "a\x00b", "홍길동", ".lead", "lead.", "a..b", 'a"b', "a" * 65],
)
def test_a_login_id_with_unsafe_characters_has_no_address(login_id: str) -> None:
    assert build_mail_address(login_id, "mail.test") is None


@pytest.mark.parametrize("domain", ["", "mail test", "-a.com", "a..com", "mail.test>", "a@b.com"])
def test_a_bad_domain_has_no_address(domain: str) -> None:
    assert build_mail_address("qa.member", domain) is None


def test_the_domain_is_lowercased() -> None:
    assert build_mail_address("qa.member", " Mail.TEST ") == "qa.member@mail.test"


def test_link_joins_the_public_url_and_the_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "app_public_url", "http://app.test:4000/")
    assert build_app_link("/documents/3/revisions/5/review?lang=ko") == "http://app.test:4000/documents/3/revisions/5/review?lang=ko"
    assert build_app_link("documents/3") == "http://app.test:4000/documents/3"
    monkeypatch.setattr(settings, "app_public_url", " ")
    assert build_app_link("/x") is None
