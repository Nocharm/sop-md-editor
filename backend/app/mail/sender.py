"""메일 보내기 고리 — 15초마다 보낼 때가 된 줄을 오래된 것부터 SMTP로(smtplib을 스레드에서), 결과를 줄마다 바로 commit한다.

보내기 전에 attempts + 1과 다음 시각을 먼저 commit한다(보낼 자격을 먼저 산다) — DB 쓰기가 막혀 결과를 못 적어도 같은 메일이 바퀴마다
나가지 않고, 그 commit이 실패하면 보내지 않는다. 실패는 1 · 5 · 15 · 60분 뒤 다시, 다섯 번째 실패면 failed. 받는 사람 주소가 없는 것(5.1.x)이면
기다리지 않고 바로 failed. last_error는 '<예외 클래스> <SMTP 코드>'뿐이다 — 서버가 보낸 글 · 주소 · 암호는 DB에도 로그에도 싣지 않는다.
"""

import asyncio
import logging
import re
import smtplib
import socket
import ssl
from dataclasses import dataclass
from datetime import timedelta
from email.charset import QP, Charset
from email.header import Header
from email.message import Message
from email.utils import formataddr, format_datetime, parseaddr

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import clock
from app.db import SessionLocal
from app.mail.models import MailOutbox
from app.settings import settings

logger = logging.getLogger(__name__)

LOOP_INTERVAL_SECONDS = 15.0  # 고리가 줄을 보는 간격 — 메일은 몇 초 늦어도 되고, 짧을수록 빈 조회가 늘어난다
ROUND_LIMIT = 50  # 한 바퀴에 보낼 최대 줄 수 — 밀린 줄이 많아도 한 바퀴가 몇 분씩 걸리지 않게
SMTP_TIMEOUT_SECONDS = 20.0  # 접속 · 인사 · 명령마다 응답 기한(소켓 연산마다)
# 본문을 다 보낸 뒤 최종 응답(250) 기한 — 릴레이가 바이러스 · 스팸 검사를 하고서야 답해 몇 분 걸릴 수 있다(RFC 5321은 10분).
# 20초로 끊으면 릴레이는 이미 받았는데 앱은 실패로 적어 같은 메일이 다시 나간다
SMTP_DATA_TIMEOUT_SECONDS = 300.0
CANCEL_GRACE_SECONDS = 8.0  # 끝낼 때(취소) 보내는 중인 한 통의 결과를 적으려고 기다리는 시간 — 컨테이너 종료 유예(10초) 안
RETRY_MINUTES = (1, 5, 15, 60)  # n번째 실패 뒤 기다림. 실패가 이 길이 + 1번이면 failed
MAX_ATTEMPTS = len(RETRY_MINUTES) + 1
ERROR_NO_ADDRESS = "no_address"
ERROR_EXPIRED = "expired"
ERROR_ATTEMPTS_EXHAUSTED = "attempts_exhausted"

# 줄바꿈 · 제어 글자(C0 · DEL · C1, 유니코드 줄 · 문단 구분자 포함) — 머리 값에 들어가면 머리 끼워 넣기가 된다
_HEADER_CONTROL_RE = re.compile("[\\x00-\\x1f\\x7f-\\x9f" + chr(0x2028) + chr(0x2029) + "]+")


class PlaintextAuthRefused(Exception):  # noqa: N818 -- 클래스 이름이 last_error에 그대로 남는다
    """암호화 안 된 접속에서 SMTP_ALLOW_PLAINTEXT_AUTH 없이 로그인하려 했다 — 로그인 명령은 보내지 않았다."""


@dataclass(frozen=True)
class SendFailure:
    code: str  # last_error에 남는 짧은 까닭
    permanent: bool = False  # 기다려도 소용없다(받는 사람 주소가 없음)
    connection_lost: bool = False  # 접속이 끊겼거나 421 — 이 메일의 잘못이 아닐 수 있다


@dataclass(frozen=True)
class RoundSummary:
    sent: int = 0
    retried: int = 0
    failed: int = 0
    skipped: int = 0


@dataclass
class _RoundState:
    connect_failure: SendFailure | None = None  # 이 바퀴에서 접속 · 로그인이 안 됐다 — 나머지 줄은 시도 없이 같은 까닭으로 한 번씩 센다


def clean_header_value(value: str) -> str:
    """제목 같은 머리 값에서 줄바꿈 · 제어 글자를 빈칸으로 — 머리 끼워 넣기(Bcc 등)를 막는다."""
    return _HEADER_CONTROL_RE.sub(" ", value).strip()


def build_message_id(row: MailOutbox) -> str:
    """줄마다 고정 — 다시 시도로 같은 메일이 두 번 가도 받는 쪽이 같은 메일로 알아본다(id + 만든 때)."""
    stamp = int(clock.as_kst(row.created_at).timestamp()) if row.created_at else 0
    return f"<sopmd.{row.id or 0}.{stamp}@{settings.read_mail_domain()}>"


def build_message(row: MailOutbox) -> Message:
    """text/plain UTF-8 메일. Date는 앱 시계, EHLO 이름은 MAIL_DOMAIN(서버 이름이 새지 않게).

    옛 Message API(compat32)를 쓴다 — EmailMessage의 새 접기는 한글 제목을 접을 때 낱말 사이 빈칸을 잃는다(email.header.Header는
    통째로 인코딩해 접는다). 본문은 quoted-printable — 8BITMIME을 모르는 릴레이도 7비트로 받는다.
    """
    if not row.to_address:
        raise ValueError(ERROR_NO_ADDRESS)
    from_name, from_address = parseaddr(settings.mail_from)
    subject = clean_header_value(row.subject)
    message = Message()
    message["From"] = formataddr((clean_header_value(from_name), from_address), charset="utf-8")
    message["To"] = row.to_address
    message["Subject"] = subject if subject.isascii() else Header(subject, "utf-8")
    message["Date"] = format_datetime(clock.now())
    message["Message-ID"] = build_message_id(row)
    message["Auto-Submitted"] = "auto-generated"  # 부재중 자동 답장이 이 메일에 다시 답하지 않게
    charset = Charset("utf-8")
    charset.body_encoding = QP
    message.set_payload(row.body, charset)
    return message


def read_envelope_sender() -> str:
    """MAIL_FROM이 '이름 <a@b>' 꼴이어도 봉투에는 주소만."""
    return parseaddr(settings.mail_from)[1]


def build_tls_context() -> ssl.SSLContext:
    """서버 인증서 · 호스트 이름을 확인하는 기본 설정 + SMTP_CA_FILE이 있으면 그 사설 CA도 믿는다(시스템 CA는 그대로)."""
    context = ssl.create_default_context()
    if settings.smtp_ca_file.strip():
        context.load_verify_locations(cafile=settings.smtp_ca_file.strip())
    return context


class _TrackingMixin:
    """본문을 다 보냈는지(body_sent) 알고, 그 뒤 최종 응답만 길게 기다린다."""

    body_sent = False

    def send(self, s):  # type: ignore[no-untyped-def]
        super().send(s)  # type: ignore[misc]
        if isinstance(s, bytes) and s.endswith(b"\r\n.\r\n"):  # smtplib.data()가 본문 끝 점을 한 번에 보낸다
            self.body_sent = True

    def getreply(self):  # type: ignore[no-untyped-def]
        sock = self.sock  # type: ignore[attr-defined]
        if self.body_sent and sock is not None:
            sock.settimeout(SMTP_DATA_TIMEOUT_SECONDS)
        try:
            return super().getreply()  # type: ignore[misc]
        finally:
            if self.sock is not None:  # type: ignore[attr-defined]
                self.sock.settimeout(self.timeout)  # type: ignore[attr-defined]


class _Smtp(_TrackingMixin, smtplib.SMTP):
    pass


class _SmtpSsl(_TrackingMixin, smtplib.SMTP_SSL):
    pass


class SmtpLink:
    """SMTP 접속 하나 — 한 바퀴에 하나를 다시 쓴다. 메서드는 모두 블로킹이라 asyncio.to_thread로 부른다(abort만 빠른 정리라 그냥 부른다)."""

    def __init__(self) -> None:
        self._smtp: _Smtp | _SmtpSsl | None = None

    def connect(self) -> None:
        security = settings.read_smtp_security()
        host, port, local_hostname = settings.smtp_host.strip(), settings.smtp_port, settings.read_mail_domain()
        # local_hostname을 주지 않으면 smtplib이 socket.getfqdn()으로 서버 이름을 EHLO에 싣고 DNS 조회로 느려질 수 있다
        context = build_tls_context() if security in ("starttls", "tls") else None
        if security == "tls":
            smtp: _Smtp | _SmtpSsl = _SmtpSsl(host, port, local_hostname=local_hostname, timeout=SMTP_TIMEOUT_SECONDS, context=context)
        else:
            smtp = _Smtp(host, port, local_hostname=local_hostname, timeout=SMTP_TIMEOUT_SECONDS)
        try:
            if security == "starttls":
                smtp.ehlo()
                smtp.starttls(context=context)  # 서버가 STARTTLS를 안 내놓으면 SMTPNotSupportedError — 로그인은 나가지 않는다
                smtp.ehlo()
            if settings.smtp_username.strip():
                # 정말 암호화된 소켓인지 본다(설정 말고 실제로) — 아니면 허용 설정이 있을 때만 암호를 보낸다
                if not isinstance(smtp.sock, ssl.SSLSocket) and not settings.smtp_allow_plaintext_auth:
                    raise PlaintextAuthRefused
                smtp.login(settings.smtp_username.strip(), settings.smtp_password)
        except BaseException:
            smtp.close()
            raise
        self._smtp = smtp

    def is_open(self) -> bool:
        return self._smtp is not None and self._smtp.sock is not None

    @property
    def body_sent(self) -> bool:
        return self._smtp is not None and self._smtp.body_sent

    def send(self, message: Message) -> None:
        if self._smtp is None or self._smtp.sock is None:
            raise smtplib.SMTPServerDisconnected("not connected")
        self._smtp.body_sent = False
        self._smtp.send_message(message, from_addr=read_envelope_sender(), to_addrs=[message["To"]])

    def close(self) -> None:
        """바퀴가 끝났을 때 — QUIT을 보내고 닫는다. 다른 스레드가 쓰는 중이면 부르지 않는다(abort)."""
        smtp, self._smtp = self._smtp, None
        if smtp is not None:
            try:
                smtp.quit()
            except (smtplib.SMTPException, OSError):
                smtp.close()

    def abort(self) -> None:
        """QUIT 없이 소켓만 끊는다 — 취소 · 실패 뒤. 쓰는 중인 소켓에 QUIT을 쓰면 본문 사이에 끼어 메일이 깨진다."""
        smtp, self._smtp = self._smtp, None
        if smtp is None:
            return
        if smtp.sock is not None:
            try:
                smtp.sock.shutdown(socket.SHUT_RDWR)  # 읽는 중인 스레드를 깨운다
            except OSError:
                pass
        smtp.close()


def _is_unknown_mailbox(reply: bytes) -> bool:
    """향상 코드 5.1.x(받는 사람 주소가 없음) — 다른 5xx(예: 554 5.7.1 허용 IP가 아님)는 설정을 고치면 풀리니 기다렸다 다시 한다."""
    return reply.strip().startswith(b"5.1.")


def classify_failure(exc: BaseException) -> SendFailure:
    """예외 → 까닭 코드(클래스 이름 + SMTP 코드) · 영구 여부 · 접속 문제 여부. 서버가 보낸 글은 코드 판정에만 읽고 남기지 않는다."""
    name = type(exc).__name__
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        code, reply = next(iter(exc.recipients.values()), (None, b""))
        label = name if code is None else f"{name} {code}"
        permanent = code is not None and 500 <= code < 600 and _is_unknown_mailbox(reply)
        return SendFailure(label, permanent=permanent, connection_lost=code == 421)
    if isinstance(exc, smtplib.SMTPResponseException):
        return SendFailure(f"{name} {exc.smtp_code}", connection_lost=exc.smtp_code == 421)
    timed_out = isinstance(exc, TimeoutError) or isinstance(exc.__context__, TimeoutError)  # smtplib은 응답 기한을 SMTPServerDisconnected로 감싼다
    lost = (isinstance(exc, smtplib.SMTPServerDisconnected) and not timed_out) or isinstance(exc, ConnectionError)
    return SendFailure(name, connection_lost=lost)


def apply_failure(row: MailOutbox, failure: SendFailure) -> str:
    """실패 한 번을 줄에 적는다(attempts는 보내기 전에 이미 셌다) — 돌려주는 값은 'retried' | 'failed'."""
    row.last_error = failure.code[:100]
    if failure.permanent or row.attempts >= MAX_ATTEMPTS:
        row.state, row.next_attempt_at = "failed", None
        return "failed"
    row.next_attempt_at = clock.now() + timedelta(minutes=RETRY_MINUTES[row.attempts - 1])
    return "retried"


def _apply_success(row: MailOutbox) -> None:
    row.state, row.sent_at, row.next_attempt_at, row.last_error = "sent", clock.now(), None, None


def _finish_line(row: MailOutbox, state: str, error: str) -> None:
    row.state, row.next_attempt_at, row.last_error = state, None, error


async def send_due_mails(session: AsyncSession, *, limit: int = ROUND_LIMIT) -> RoundSummary:
    """보낼 때가 된 줄을 오래된 것부터 한 바퀴 — 접속 하나를 다시 쓰고, 줄마다 결과를 바로 commit.

    보낸 뒤 결과를 적기 전에 프로세스가 죽으면 그 메일은 (이미 센 attempts만큼 줄어든 기회로) 한 번 더 간다 — SMTP로는 피할 수 없는 틈이다.
    그 밖에는 결과가 commit된 줄을 다시 보내지 않는다.
    """
    rows = list(
        await session.scalars(
            select(MailOutbox)
            .where(MailOutbox.state == "queued", MailOutbox.next_attempt_at <= clock.now())
            .order_by(MailOutbox.next_attempt_at, MailOutbox.id)
            .limit(limit)
        )
    )
    if not rows:
        return RoundSummary()
    counts = {"sent": 0, "retried": 0, "failed": 0, "skipped": 0}
    link = SmtpLink()
    state = _RoundState()
    try:
        for row in rows:
            outcome = await _handle_row(session, link, row, state)
            counts[outcome] += 1
            _log_outcome(row, outcome)
    finally:
        await asyncio.to_thread(link.close)
    return RoundSummary(**counts)


async def _handle_row(session: AsyncSession, link: SmtpLink, row: MailOutbox, state: _RoundState) -> str:
    """줄 하나 — 'sent' | 'retried' | 'failed' | 'skipped'. commit이 실패하면 예외가 바퀴 밖으로 나가고 그 줄은 보내지 않은 것이다."""
    current = clock.now()
    if clock.as_kst(row.expires_at) <= current:  # 묵은 줄 — 때가 지난 알림은 보내지 않는다
        _finish_line(row, "skipped", ERROR_EXPIRED)
        await session.commit()
        return "skipped"
    if row.attempts >= MAX_ATTEMPTS:  # 시도 기회를 다 쓴 줄(보내기만 하고 결과를 못 적은 것) — 더 보내지 않는다
        _finish_line(row, "failed", row.last_error or ERROR_ATTEMPTS_EXHAUSTED)
        await session.commit()
        return "failed"
    row.attempts += 1
    if state.connect_failure is not None:  # 접속이 안 되면 나머지 줄도 접속을 다시 시도하지 않고(줄마다 20초) 같은 까닭으로 한 번씩 센다
        outcome = apply_failure(row, state.connect_failure)
        await session.commit()
        return outcome
    # 보낼 자격을 먼저 산다: 이 commit이 실패하면(디스크 가득 · 읽기 전용) 보내지 않는다. 결과를 못 적어도 이 줄은 다음 시각까지 다시 안 나간다
    row.next_attempt_at = current + timedelta(minutes=RETRY_MINUTES[min(row.attempts, len(RETRY_MINUTES)) - 1])
    await session.commit()

    work = asyncio.ensure_future(_deliver_and_record(session, link, row, state))
    try:
        # 보내기 + 결과 commit은 취소돼도 끝까지 간다 — 보내다 만 메일 · 결과가 안 적힌 메일(다음 기동에 또 나감)을 만들지 않는다
        return await asyncio.shield(work)
    except asyncio.CancelledError:
        try:
            await asyncio.wait({work}, timeout=CANCEL_GRACE_SECONDS)
        finally:
            link.abort()  # QUIT 없이 — 같은 소켓에 쓰면 본문 사이에 끼어든다
            if work.done() and not work.cancelled():
                work.exception()  # 결과를 읽어 둔다(이미 로그 · 줄에 남았다)
        raise


async def _deliver_and_record(session: AsyncSession, link: SmtpLink, row: MailOutbox, state: _RoundState) -> str:
    try:
        message = build_message(row)
    except ValueError as exc:  # 만들 수 없는 줄은 다시 해도 같다
        code = ERROR_NO_ADDRESS if str(exc) == ERROR_NO_ADDRESS else type(exc).__name__
        outcome = apply_failure(row, SendFailure(code, permanent=True))
    else:
        failure = await _transmit(link, message, state)
        if failure is None:
            _apply_success(row)
            outcome = "sent"
        else:
            outcome = apply_failure(row, failure)
    await session.commit()
    return outcome


async def _transmit(link: SmtpLink, message: Message, state: _RoundState) -> SendFailure | None:
    """접속(없으면) → 보내기. 성공이면 None. 다시 쓰던 접속이 본문 전에 끊겼으면(릴레이의 접속당 상한 · 421) 새로 접속해 한 번 더 —
    이 메일의 잘못이 아니라 시도로 세지 않는다."""
    for round_trip in range(2):
        reused = link.is_open()
        if not reused:
            try:
                await asyncio.to_thread(link.connect)
            except Exception as exc:  # noqa: BLE001 -- 접속 · 로그인 · TLS 실패는 줄이 아니라 바퀴의 문제 — 까닭을 코드로만 남기고 다시 시도
                failure = classify_failure(exc)
                state.connect_failure = failure
                return failure
        try:
            await asyncio.to_thread(link.send, message)
        except Exception as exc:  # noqa: BLE001 -- 한 통의 실패가 나머지 줄을 막지 않게
            failure = classify_failure(exc)
            body_sent = link.body_sent  # 본문을 다 보낸 뒤면 릴레이가 받았을 수 있다 — 다시 보내지 않고 이 줄의 실패로 센다
            if not isinstance(exc, smtplib.SMTPRecipientsRefused) or failure.connection_lost:
                link.abort()  # 받는 사람 거절만 smtplib이 RSET해 접속이 멀쩡하다
            if reused and failure.connection_lost and not body_sent and round_trip == 0:
                continue
            return failure
        return None
    return None  # 닿지 않는다(두 번째 바퀴는 reused가 거짓이거나 return한다)


def _log_outcome(row: MailOutbox, outcome: str) -> None:
    # id · 종류 · 결과 · 까닭 코드만 — 주소 · 제목 · 본문은 싣지 않는다. 실패 · 다시 시도는 운영 로그에 보이게 warning
    level = logging.INFO if outcome in ("sent", "skipped") else logging.WARNING
    logger.log(
        level,
        "mail %s: id=%d kind=%s attempts=%d error=%s",
        outcome, row.id, row.kind, row.attempts, row.last_error,
        extra={"mail_id": row.id, "outcome": outcome},
    )


async def run_mail_round() -> None:
    """고리 한 바퀴 — 어떤 예외도 고리를 죽이지 않는다(클래스 이름만 남기고 다음 바퀴로). 취소(CancelledError)는 그대로 올라간다."""
    try:
        async with SessionLocal() as session:
            await send_due_mails(session)
    except Exception as exc:  # noqa: BLE001 -- DB · 뜻밖의 오류 하나가 메일 고리를 끝내지 않게
        logger.warning("mail round failed: %s", type(exc).__name__, extra={"error": type(exc).__name__})


async def run_mail_loop() -> None:
    """lifespan이 메일이 설정됐을 때만 띄우는 고리 — 끊기(CancelledError)로만 끝난다."""
    while True:
        await run_mail_round()
        await asyncio.sleep(LOOP_INTERVAL_SECONDS)
