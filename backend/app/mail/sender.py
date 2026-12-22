"""메일 보내기 고리 — 15초마다 보낼 때가 된 줄을 오래된 것부터 SMTP로(smtplib을 스레드에서), 결과를 줄마다 바로 commit한다.

실패는 1 · 5 · 15 · 60분 뒤 다시, 다섯 번째 실패면 failed. 받는 사람이 영구 거절(5xx)이면 기다리지 않고 바로 failed.
last_error는 '<예외 클래스> <SMTP 코드>'뿐이다 — 서버가 보낸 글 · 주소 · 암호는 DB에도 로그에도 싣지 않는다.
"""

import asyncio
import logging
import re
import smtplib
import ssl
from dataclasses import dataclass
from datetime import timedelta
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid, parseaddr

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import clock
from app.db import SessionLocal
from app.mail.models import MailOutbox
from app.settings import settings

logger = logging.getLogger(__name__)

LOOP_INTERVAL_SECONDS = 15.0  # 고리가 줄을 보는 간격 — 메일은 몇 초 늦어도 되고, 짧을수록 빈 조회가 늘어난다
ROUND_LIMIT = 50  # 한 바퀴에 보낼 최대 줄 수 — 밀린 줄이 많아도 한 바퀴가 몇 분씩 걸리지 않게
SMTP_TIMEOUT_SECONDS = 20.0  # 접속 · 읽기 기한(소켓 연산마다)
RETRY_MINUTES = (1, 5, 15, 60)  # n번째 실패 뒤 기다림. 실패가 이 길이 + 1번이면 failed
MAX_ATTEMPTS = len(RETRY_MINUTES) + 1
ERROR_NO_ADDRESS = "no_address"

# 줄바꿈 · 제어 글자(C0 · DEL · C1, 유니코드 줄 · 문단 구분자 포함) — 머리 값에 들어가면 머리 끼워 넣기가 된다
_HEADER_CONTROL_RE = re.compile("[\\x00-\\x1f\\x7f-\\x9f" + chr(0x2028) + chr(0x2029) + "]+")


@dataclass(frozen=True)
class SendFailure:
    code: str  # last_error에 남는 짧은 까닭
    permanent: bool  # 기다려도 소용없다(받는 사람 영구 거절)


@dataclass(frozen=True)
class RoundSummary:
    sent: int = 0
    retried: int = 0
    failed: int = 0


def clean_header_value(value: str) -> str:
    """제목 같은 머리 값에서 줄바꿈 · 제어 글자를 빈칸으로 — 머리 끼워 넣기(Bcc 등)를 막는다."""
    return _HEADER_CONTROL_RE.sub(" ", value).strip()


def build_message(row: MailOutbox) -> EmailMessage:
    """text/plain UTF-8 메일. Date는 앱 시계, Message-ID · EHLO 이름은 MAIL_DOMAIN(서버 이름이 새지 않게)."""
    if not row.to_address:
        raise ValueError(ERROR_NO_ADDRESS)
    message = EmailMessage()
    message["From"] = clean_header_value(settings.mail_from)
    message["To"] = row.to_address
    message["Subject"] = clean_header_value(row.subject)
    message["Date"] = format_datetime(clock.now())
    message["Message-ID"] = make_msgid(domain=settings.mail_domain.strip())
    message["Auto-Submitted"] = "auto-generated"  # 부재중 자동 답장이 이 메일에 다시 답하지 않게
    # quoted-printable — 8BITMIME을 모르는 릴레이도 7비트로 받는다
    message.set_content(row.body, charset="utf-8", cte="quoted-printable")
    return message


def read_envelope_sender() -> str:
    """MAIL_FROM이 '이름 <a@b>' 꼴이어도 봉투에는 주소만."""
    return parseaddr(settings.mail_from)[1]


class SmtpLink:
    """SMTP 접속 하나 — 한 바퀴에 하나를 다시 쓴다. 메서드는 모두 블로킹이라 asyncio.to_thread로 부른다."""

    def __init__(self) -> None:
        self._smtp: smtplib.SMTP | None = None

    def connect(self) -> None:
        # local_hostname을 주지 않으면 smtplib이 socket.getfqdn()으로 서버 이름을 EHLO에 싣고 DNS 조회로 느려질 수 있다
        smtp = smtplib.SMTP(
            settings.smtp_host.strip(), settings.smtp_port, timeout=SMTP_TIMEOUT_SECONDS, local_hostname=settings.mail_domain.strip()
        )
        try:
            if settings.smtp_starttls:
                smtp.ehlo()
                smtp.starttls(context=ssl.create_default_context())
                smtp.ehlo()
            if settings.smtp_username:
                smtp.login(settings.smtp_username, settings.smtp_password)
        except BaseException:
            smtp.close()
            raise
        self._smtp = smtp

    def is_open(self) -> bool:
        return self._smtp is not None

    def send(self, message: EmailMessage) -> None:
        if self._smtp is None:
            raise smtplib.SMTPServerDisconnected("not connected")
        self._smtp.send_message(message, from_addr=read_envelope_sender(), to_addrs=[message["To"]])

    def close(self) -> None:
        smtp, self._smtp = self._smtp, None
        if smtp is not None:
            try:
                smtp.quit()
            except (smtplib.SMTPException, OSError):
                smtp.close()


def classify_failure(exc: BaseException) -> SendFailure:
    """예외 → 까닭 코드(클래스 이름 + SMTP 코드) · 영구 여부. 서버가 보낸 글은 읽지도 않는다."""
    name = type(exc).__name__
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        codes = [code for code, _ in exc.recipients.values()]
        code = codes[0] if codes else None
        label = name if code is None else f"{name} {code}"
        return SendFailure(label, permanent=code is not None and 500 <= code < 600)
    if isinstance(exc, smtplib.SMTPResponseException):
        return SendFailure(f"{name} {exc.smtp_code}", permanent=False)
    return SendFailure(name, permanent=False)


def apply_failure(row: MailOutbox, failure: SendFailure) -> str:
    """실패 한 번을 줄에 적는다 — 돌려주는 값은 'retried' | 'failed'."""
    row.attempts += 1
    row.last_error = failure.code[:100]
    if failure.permanent or row.attempts >= MAX_ATTEMPTS:
        row.state, row.next_attempt_at = "failed", None
        return "failed"
    row.next_attempt_at = clock.now() + timedelta(minutes=RETRY_MINUTES[row.attempts - 1])
    return "retried"


async def send_due_mails(session: AsyncSession, *, limit: int = ROUND_LIMIT) -> RoundSummary:
    """보낼 때가 된 줄을 오래된 것부터 한 바퀴 — 접속 하나, 줄마다 결과를 바로 commit.

    보낸 뒤 commit 전에 프로세스가 죽으면 그 메일은 다음 바퀴에 한 번 더 간다(SMTP로는 피할 수 없는 틈). 그 밖에는
    commit된 줄을 다시 보내지 않는다.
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
    counts = {"sent": 0, "retried": 0, "failed": 0}
    link = SmtpLink()
    try:
        connect_failure: SendFailure | None = None
        for row in rows:
            if connect_failure is not None:  # 접속이 안 되면 이 바퀴의 나머지 줄도 같은 까닭으로 한 번씩 실패로 센다(접속을 줄마다 20초씩 다시 시도하지 않는다)
                outcome = apply_failure(row, connect_failure)
            else:
                outcome, connect_failure = await _send_one(link, row)
            counts[outcome] += 1
            await session.commit()
            _log_outcome(row, outcome)
    finally:
        await asyncio.to_thread(link.close)
    return RoundSummary(**counts)


async def _send_one(link: SmtpLink, row: MailOutbox) -> tuple[str, SendFailure | None]:
    """줄 하나 — (결과, 접속 실패면 그 까닭). 결과는 'sent' | 'retried' | 'failed'."""
    try:
        message = build_message(row)
    except ValueError as exc:  # 만들 수 없는 줄은 다시 해도 같다
        code = ERROR_NO_ADDRESS if str(exc) == ERROR_NO_ADDRESS else type(exc).__name__
        return apply_failure(row, SendFailure(code, permanent=True)), None
    try:
        if not link.is_open():
            await asyncio.to_thread(link.connect)
    except Exception as exc:  # noqa: BLE001 -- 접속 · 로그인 실패는 줄이 아니라 바퀴의 문제 — 까닭을 코드로만 남기고 다시 시도
        failure = classify_failure(exc)
        return apply_failure(row, failure), failure
    try:
        await asyncio.to_thread(link.send, message)
    except Exception as exc:  # noqa: BLE001 -- 한 통의 실패가 나머지 줄을 막지 않게
        failure = classify_failure(exc)
        if not isinstance(exc, smtplib.SMTPRecipientsRefused):  # 받는 사람 거절은 smtplib이 RSET해 접속이 멀쩡하다
            await asyncio.to_thread(link.close)
        return apply_failure(row, failure), None
    row.attempts += 1
    row.state, row.sent_at, row.next_attempt_at, row.last_error = "sent", clock.now(), None, None
    return "sent", None


def _log_outcome(row: MailOutbox, outcome: str) -> None:
    # id · 종류 · 결과 · 까닭 코드만 — 주소 · 제목 · 본문은 싣지 않는다
    logger.info(
        "mail %s: id=%d kind=%s attempts=%d error=%s",
        outcome, row.id, row.kind, row.attempts, row.last_error,
        extra={"mail_id": row.id, "outcome": outcome},
    )


async def run_mail_round() -> None:
    """고리 한 바퀴 — 어떤 예외도 고리를 죽이지 않는다(클래스 이름만 남기고 다음 바퀴로)."""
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
