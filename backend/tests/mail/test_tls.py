"""암호화 — STARTTLS · 암묵 TLS · 사설 CA · 로그인 전 소켓 확인. 인증서는 시험 안에서 자체 서명으로 만든다(개인 키는 tmp 폴더에만, 저장소에 없다)."""

import ipaddress
import ssl
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient

from app import clock
from app.mail import sender
from app.settings import settings
from tests.documents import run_async
from tests.mail import FakeSmtp, queue_and_commit, read_outbox, run_round
from tests.mail.conftest import point_settings_at


@dataclass(frozen=True)
class Tls:
    cert: Path
    key: Path


def make_self_signed(folder: Path, name: str) -> Tls:
    """127.0.0.1 · localhost용 자체 서명 인증서(= 그 자체가 사설 CA 역할) — 이틀짜리, 시험마다 새로 만든다."""
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    moment = clock.now()
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(moment - timedelta(days=1))
        .not_valid_after(moment + timedelta(days=2))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    folder.mkdir(parents=True, exist_ok=True)
    cert_path, key_path = folder / f"{name}.crt", folder / f"{name}.key"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return Tls(cert_path, key_path)


def serve_tls(fake_smtp: FakeSmtp, tls: Tls, mode: str) -> None:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(tls.cert, tls.key)
    fake_smtp.state.tls_context = context
    fake_smtp.state.tls_mode = mode


def login_over(monkeypatch: pytest.MonkeyPatch, fake_smtp: FakeSmtp) -> None:
    fake_smtp.state.auth = ("relay-user", "relay-password")
    monkeypatch.setattr(settings, "smtp_username", "relay-user")
    monkeypatch.setattr(settings, "smtp_password", "relay-password")


@pytest.fixture
def tls(tmp_path: Path) -> Tls:
    return make_self_signed(tmp_path / "tls", "relay")


def test_starttls_with_the_private_ca_logs_in_only_after_the_upgrade(
    client: TestClient, fake_smtp: FakeSmtp, tls: Tls, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve_tls(fake_smtp, tls, "starttls")
    login_over(monkeypatch, fake_smtp)
    monkeypatch.setattr(settings, "smtp_security", "starttls")
    monkeypatch.setattr(settings, "smtp_ca_file", str(tls.cert))
    run_async(client, lambda: queue_and_commit("qa.member"))

    run_async(client, run_round)

    state = fake_smtp.state
    assert run_async(client, read_outbox)[0].state == "sent"
    assert len(fake_smtp.read_mails()) == 1
    auth_at = state.commands.index("AUTH")
    assert state.secure_commands[auth_at] is True  # 로그인 명령은 암호화된 뒤에만 나갔다
    assert "STARTTLS" in state.commands and state.commands.index("STARTTLS") < auth_at


def test_starttls_with_an_unknown_certificate_sends_no_login(
    client: TestClient, fake_smtp: FakeSmtp, tls: Tls, monkeypatch: pytest.MonkeyPatch
) -> None:
    serve_tls(fake_smtp, tls, "starttls")
    login_over(monkeypatch, fake_smtp)
    monkeypatch.setattr(settings, "smtp_security", "starttls")  # SMTP_CA_FILE 없음 — 시스템 CA는 이 자체 서명을 모른다
    run_async(client, lambda: queue_and_commit("qa.member"))

    run_async(client, run_round)

    row = run_async(client, read_outbox)[0]
    assert (row.state, row.last_error) == ("queued", "SSLCertVerificationError")
    assert "AUTH" not in fake_smtp.state.commands and fake_smtp.read_mails() == []


def test_a_server_without_starttls_gets_no_login_and_no_mail(client: TestClient, fake_smtp: FakeSmtp, monkeypatch: pytest.MonkeyPatch) -> None:
    login_over(monkeypatch, fake_smtp)  # 가짜 서버는 STARTTLS를 내놓지 않는다
    monkeypatch.setattr(settings, "smtp_security", "starttls")
    run_async(client, lambda: queue_and_commit("qa.member"))

    run_async(client, run_round)

    row = run_async(client, read_outbox)[0]
    assert (row.state, row.last_error) == ("queued", "SMTPNotSupportedError")
    assert "AUTH" not in fake_smtp.state.commands and fake_smtp.read_mails() == []


def test_plaintext_login_is_refused_at_the_socket_even_if_the_config_check_is_bypassed(fake_smtp: FakeSmtp, monkeypatch: pytest.MonkeyPatch) -> None:
    login_over(monkeypatch, fake_smtp)  # SMTP_SECURITY=none + 사용자 + 허용 없음
    link = sender.SmtpLink()

    with pytest.raises(sender.PlaintextAuthRefused):
        link.connect()

    assert "AUTH" not in fake_smtp.state.commands
    assert not link.is_open()


def test_plaintext_login_goes_out_only_when_allowed(client: TestClient, fake_smtp: FakeSmtp, monkeypatch: pytest.MonkeyPatch) -> None:
    login_over(monkeypatch, fake_smtp)
    monkeypatch.setattr(settings, "smtp_allow_plaintext_auth", True)
    run_async(client, lambda: queue_and_commit("qa.member"))

    run_async(client, run_round)

    assert run_async(client, read_outbox)[0].state == "sent"
    assert fake_smtp.state.secure_commands[fake_smtp.state.commands.index("AUTH")] is False


def test_the_ca_file_adds_to_the_system_trust_instead_of_replacing_it(tls: Tls, monkeypatch: pytest.MonkeyPatch) -> None:
    without = sender.build_tls_context().cert_store_stats()["x509_ca"]
    monkeypatch.setattr(settings, "smtp_ca_file", str(tls.cert))

    with_file = sender.build_tls_context()

    assert with_file.cert_store_stats()["x509_ca"] == without + 1
    assert with_file.verify_mode == ssl.CERT_REQUIRED and with_file.check_hostname is True


def make_tls_context(tls: Tls) -> ssl.SSLContext:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(tls.cert, tls.key)
    return context


def test_implicit_tls_with_the_private_ca_sends_the_mail_and_the_login(
    client: TestClient, smtp_launcher: object, tls: Tls, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = smtp_launcher.launch(tls_mode="tls", tls_context=make_tls_context(tls), auth=("relay-user", "relay-password"))  # type: ignore[attr-defined]
    point_settings_at(monkeypatch, server.port)
    monkeypatch.setattr(settings, "smtp_security", "tls")
    monkeypatch.setattr(settings, "smtp_username", "relay-user")
    monkeypatch.setattr(settings, "smtp_password", "relay-password")
    monkeypatch.setattr(settings, "smtp_ca_file", str(tls.cert))
    run_async(client, lambda: queue_and_commit("qa.member"))

    run_async(client, run_round)

    assert run_async(client, read_outbox)[0].state == "sent"
    assert len(server.read_mails()) == 1
    assert all(server.state.secure_commands)  # 첫 명령부터 암호화 위에서 왔다


def test_implicit_tls_with_an_unknown_certificate_sends_no_login(
    client: TestClient, smtp_launcher: object, tls: Tls, monkeypatch: pytest.MonkeyPatch
) -> None:
    server = smtp_launcher.launch(tls_mode="tls", tls_context=make_tls_context(tls), auth=("relay-user", "relay-password"))  # type: ignore[attr-defined]
    point_settings_at(monkeypatch, server.port)
    monkeypatch.setattr(settings, "smtp_security", "tls")
    monkeypatch.setattr(settings, "smtp_username", "relay-user")
    monkeypatch.setattr(settings, "smtp_password", "relay-password")
    run_async(client, lambda: queue_and_commit("qa.member"))

    run_async(client, run_round)

    row = run_async(client, read_outbox)[0]
    assert (row.state, row.last_error) == ("queued", "SSLCertVerificationError")
    assert server.state.commands == [] and server.read_mails() == []
