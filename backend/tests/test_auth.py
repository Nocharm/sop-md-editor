"""Auth tests — dev header trust, Keycloak azp check, public auth-mode keys, require_sysadmin."""

from collections.abc import Iterator
from datetime import timedelta
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app import auth
from app.clock import now
from app.settings import settings
from app.sysadmin import require_sysadmin

ISSUER = "http://keycloak.test:8080/realms/ai-portal"
CLIENT_ID = "sop-md-editor-frontend"


class _Keycloak:
    def __init__(self) -> None:
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)

    def sign(self, **claims: object) -> str:
        """기본은 정상 접근 토큰 — 시험이 claim을 덮어쓰거나(값) 뺀다(None)."""
        body: dict[str, object] = {
            "iss": ISSUER, "typ": "Bearer", "exp": now() + timedelta(minutes=5), "iat": now(), **claims,
        }
        body = {k: v for k, v in body.items() if v is not None}
        return jwt.encode(body, self.key, algorithm="RS256")


class _StubJwkClient:
    def __init__(self, key: rsa.RSAPrivateKey) -> None:
        self._public = key.public_key()

    def get_signing_key_from_jwt(self, _token: str) -> SimpleNamespace:
        return SimpleNamespace(key=self._public)


@pytest.fixture
def keycloak(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Keycloak]:
    realm = _Keycloak()
    monkeypatch.setattr(settings, "auth_mode", "keycloak")
    monkeypatch.setattr(settings, "keycloak_issuer", ISSUER)
    monkeypatch.setattr(settings, "keycloak_client_id", CLIENT_ID)
    monkeypatch.setattr(settings, "keycloak_audience", "")
    # lru_cache 팩토리 자체가 아니라 이름을 바꿔 캐시를 오염시키지 않는다
    monkeypatch.setattr(auth, "_jwk_client", lambda: _StubJwkClient(realm.key))
    yield realm


def test_me_in_dev_mode_trusts_header(client: TestClient) -> None:
    body = client.get("/api/me", headers={"X-Dev-User": "qa.member"}).json()

    assert (body["login_id"], body["name"], body["auth_mode"]) == ("qa.member", "QA Member", "dev")


def test_dev_mode_falls_back_to_dev_user(client: TestClient) -> None:
    assert client.get("/api/me").json()["login_id"] == "dev.admin"


def test_me_reports_sysadmin(client: TestClient, sysadmin: None) -> None:
    assert client.get("/api/me", headers={"X-Dev-User": "dev.admin"}).json()["is_sysadmin"] is True
    assert client.get("/api/me", headers={"X-Dev-User": "qa.member"}).json()["is_sysadmin"] is False


def test_keycloak_rejects_token_of_another_client(client: TestClient, keycloak: _Keycloak) -> None:
    other = keycloak.sign(azp="bpm-frontend", preferred_username="qa.member")
    r = client.get("/api/me", headers={"Authorization": f"Bearer {other}"})
    assert r.status_code == 401 and r.json()["detail"] == "token was issued to another client"

    ok = keycloak.sign(azp=CLIENT_ID, preferred_username="qa.member")
    assert client.get("/api/me", headers={"Authorization": f"Bearer {ok}"}).json()["login_id"] == "qa.member"
    assert client.get("/api/me").status_code == 401


def test_keycloak_rejects_an_id_token(client: TestClient, keycloak: _Keycloak) -> None:
    id_token = keycloak.sign(typ="ID", azp=CLIENT_ID, preferred_username="qa.member")

    r = client.get("/api/me", headers={"Authorization": f"Bearer {id_token}"})

    assert r.status_code == 401 and r.json()["detail"] == "token is not an access token"


def test_keycloak_rejects_token_without_exp(client: TestClient, keycloak: _Keycloak) -> None:
    token = keycloak.sign(exp=None, azp=CLIENT_ID, preferred_username="qa.member")

    assert client.get("/api/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_keycloak_rejects_token_without_username(client: TestClient, keycloak: _Keycloak) -> None:
    token = keycloak.sign(azp=CLIENT_ID, sub="0b7e-uuid")

    r = client.get("/api/me", headers={"Authorization": f"Bearer {token}"})

    assert r.status_code == 401 and r.json()["detail"] == "token has no username"


def test_keycloak_rejects_forged_signature(client: TestClient, keycloak: _Keycloak) -> None:
    forger = _Keycloak()
    forged = forger.sign(azp=CLIENT_ID, preferred_username="dev.admin")

    r = client.get("/api/me", headers={"Authorization": f"Bearer {forged}"})

    assert r.status_code == 401 and r.json()["detail"] == "invalid token"


def test_dev_header_is_ignored_in_keycloak_mode(client: TestClient, keycloak: _Keycloak) -> None:
    assert client.get("/api/me", headers={"X-Dev-User": "dev.admin"}).status_code == 401


def test_auth_mode_has_only_public_keys(client: TestClient) -> None:
    assert set(client.get("/api/auth/mode").json()) == {"mode", "keycloakIssuer", "keycloakClientId"}


def test_require_sysadmin(monkeypatch: pytest.MonkeyPatch) -> None:
    probe_app = FastAPI()

    @probe_app.get("/p")
    def get_probe(login_id: str = Depends(require_sysadmin)) -> dict[str, str]:
        return {"login_id": login_id}

    probe = TestClient(probe_app)
    monkeypatch.setattr(settings, "app_sysadmins", "dev.admin")

    assert probe.get("/p", headers={"X-Dev-User": "dev.admin"}).status_code == 200
    r = probe.get("/p", headers={"X-Dev-User": "qa.member"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "not_admin"
