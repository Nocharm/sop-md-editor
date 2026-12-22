"""메일 시험 도우미 — 가짜 SMTP 서버를 빈 포트에 진짜 소켓으로 띄우고 설정을 그쪽으로 돌린다."""

import email
import email.policy
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from sqlalchemy import select, update

from app import clock
from app.db import SessionLocal
from app.mail.models import MailOutbox
from app.mail.outbox import QueuedMail, queue_mail
from app.mail.sender import RoundSummary, send_due_mails
from scripts.fake_smtp_server import FakeSmtpState

MAIL_DOMAIN = "mail.test"
MAIL_FROM = "SOP Editor <noreply@mail.test>"
PUBLIC_URL = "http://app.test:4000"


@dataclass
class FakeSmtp:
    state: FakeSmtpState
    port: int

    def read_mails(self) -> list[email.message.EmailMessage]:
        """받은 메일을 번호 차례로 푼다 — X-Envelope-* 머리 줄은 envelopes()가 따로 읽는다."""
        mails = []
        for path in self._list_files():
            raw = path.read_bytes()
            mails.append(email.message_from_bytes(self._strip_envelope(raw), policy=email.policy.default))
        return mails  # type: ignore[return-value]

    def read_envelopes(self) -> list[dict[str, list[str]]]:
        result = []
        for path in self._list_files():
            head = path.read_bytes().split(b"\r\n\r\n", 1)[0].decode("utf-8")
            entry: dict[str, list[str]] = {}
            for line in head.split("\r\n"):
                if line.startswith("X-Envelope-"):
                    name, _, value = line.partition(": ")
                    entry.setdefault(name, []).append(value)
            result.append(entry)
        return result

    def read_raw(self) -> list[bytes]:
        return [path.read_bytes() for path in self._list_files()]

    def _list_files(self) -> list[Path]:
        return sorted(self.state.out_dir.glob("*.eml"), key=lambda path: int(path.stem))

    @staticmethod
    def _strip_envelope(raw: bytes) -> bytes:
        lines = raw.split(b"\r\n")
        while lines and lines[0].startswith(b"X-Envelope-"):
            lines.pop(0)
        return b"\r\n".join(lines)


async def read_outbox() -> list[MailOutbox]:
    async with SessionLocal() as session:
        return list(await session.scalars(select(MailOutbox).order_by(MailOutbox.id)))


async def queue_and_commit(login_id: str, *, subject: str = "subject", body: str = "body", dedupe_key: str | None = None) -> QueuedMail:
    async with SessionLocal() as session:
        queued = await queue_mail(session, kind="test", to_login=login_id, subject=subject, body=body, dedupe_key=dedupe_key)
        await session.commit()
        return queued


async def make_all_due() -> None:
    """다시 시도를 기다리는 줄을 지금 보낼 수 있게 — 시각을 기다리지 않고 다음 바퀴로 간다."""
    async with SessionLocal() as session:
        await session.execute(update(MailOutbox).where(MailOutbox.state == "queued").values(next_attempt_at=clock.now() - timedelta(seconds=1)))
        await session.commit()


async def run_round() -> RoundSummary:
    async with SessionLocal() as session:
        return await send_due_mails(session)
