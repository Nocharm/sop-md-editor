r"""가짜 SMTP 서버 — 로컬에서 메일 보내기를 처음부터 끝까지 돌려 본다. 합성 자료만, 개발용이라 배포 이미지가 돌리지 않는다. 표준 라이브러리 asyncio만.

backend/ 에서 띄운다(127.0.0.1만 듣는다) — 받은 메일은 --out 폴더에 <n>.eml로 쌓인다:
    bash:        .venv/bin/python -m scripts.fake_smtp_server --out ./smoke-mail --port 9788
    PowerShell:  .venv\Scripts\python -m scripts.fake_smtp_server --out .\smoke-mail --port 9788
backend를 이쪽으로(관리 화면 Mail 탭의 시험 메일 · 검토 요청 메일 — dev 모드도 된다):
    bash:        SMTP_HOST=127.0.0.1 SMTP_PORT=9788 MAIL_FROM=noreply@mail.test MAIL_DOMAIN=mail.test APP_PUBLIC_URL=http://127.0.0.1:3787 .venv/bin/uvicorn app.main:app --port 8787
    PowerShell:  $env:SMTP_HOST="127.0.0.1"; $env:SMTP_PORT="9788"; $env:MAIL_FROM="noreply@mail.test"; $env:MAIL_DOMAIN="mail.test"; $env:APP_PUBLIC_URL="http://127.0.0.1:3787"; .venv\Scripts\uvicorn app.main:app --port 8787

.eml은 받은 DATA 바이트 그대로이고(점 풀기만 한 것), 봉투의 MAIL FROM · RCPT TO는 파일 머리의 X-Envelope-From · X-Envelope-To 줄로 앞에 붙는다.
거절 장면 — 받는 주소의 앞부분(로그인 id)으로 고른다:
  --reject <로그인 id>     RCPT TO에 550(영구 거절 — 바로 failed)
  --tempfail <로그인 id>   RCPT TO에 451(임시 실패 — 다시 시도)
  --auth <사용자>:<암호>   AUTH PLAIN을 요구한다(틀리면 535)
  --tls starttls|tls       STARTTLS를 내놓거나(starttls) 접속부터 TLS(tls). --tls-cert · --tls-key에 PEM 인증서 · 개인 키(시험이 자체 서명으로 만든다)
  --data-delay <초>        본문을 다 받은 뒤 최종 250을 이만큼 늦게(릴레이가 검사하느라 느린 장면 — 메일은 이미 받은 것)
지원하는 명령: EHLO · HELO · STARTTLS(--tls starttls일 때) · AUTH PLAIN · MAIL · RCPT · DATA · RSET · NOOP · QUIT.
"""

import argparse
import asyncio
import base64
import ssl
import threading
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 9788  # backend 8787 · 가짜 HR 9787 옆
MAX_LINE_BYTES = 64 * 1024  # 한 줄 상한 — 개발용이라 넉넉히
MAX_DATA_BYTES = 8 * 1024 * 1024
HOSTNAME = "fake-smtp.test"


@dataclass
class FakeSmtpState:
    """서버가 도는 동안 바꿀 수 있는 장면 — 시험이 실행 중에 reject 등을 고친다."""

    out_dir: Path
    reject: set[str] = field(default_factory=set)
    tempfail: set[str] = field(default_factory=set)
    auth: tuple[str, str] | None = None
    rcpt_replies: dict[str, str] = field(default_factory=dict)  # 로그인 id → RCPT에 줄 답 전체('554 5.7.1 relay denied')
    drop_after: int = 0  # 한 접속에서 이만큼 받으면 말없이 끊는다(릴레이의 접속당 상한 — 다시 쓰던 접속이 죽는 장면). 0 = 끔
    busy_after: int = 0  # 한 접속에서 이만큼 받은 뒤 다음 MAIL에 421을 주고 끊는다. 0 = 끔
    tls_mode: str = "none"  # none | starttls | tls
    tls_context: ssl.SSLContext | None = None
    data_delay: float = 0.0  # 본문을 다 받은 뒤 최종 응답까지 기다림(초)
    ready_delay: float = 0.0  # DATA 명령을 받은 뒤 354를 이만큼 늦게(본문을 보내기 전에 멈춘 장면)
    data_command: threading.Event = field(default_factory=threading.Event)  # DATA 명령을 받은 순간
    count: int = 0  # 받은 메일 수 — 파일 번호
    connections: int = 0  # 받은 접속 수 — 한 바퀴에 접속 하나를 다시 쓰는지 본다
    commands: list[str] = field(default_factory=list)  # 받은 명령 낱말(EHLO · AUTH …) — 암호를 못 싣게 낱말만. 암호화 전에 AUTH가 나갔는지 본다
    secure_commands: list[bool] = field(default_factory=list)  # commands와 짝 — 그 명령이 TLS 위에서 왔는지
    body_received: threading.Event = field(default_factory=threading.Event)  # 본문을 다 받은 순간(최종 응답 전) — 시험이 그때 취소한다


def read_local_part(path: str) -> str:
    """'<a@b>' → 'a'."""
    return path.strip().lstrip("<").rstrip(">").split("@", 1)[0]


async def read_line(reader: asyncio.StreamReader) -> bytes | None:
    try:
        line = await reader.readuntil(b"\r\n")
    except (asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError):
        return None
    return line[:-2]


async def read_data(reader: asyncio.StreamReader) -> bytes | None:
    """DATA 몸 — 점만 있는 줄에서 끝, 점으로 시작하는 줄은 맨 앞 점 하나를 푼다(RFC 5321 4.5.2)."""
    lines: list[bytes] = []
    total = 0
    while True:
        line = await read_line(reader)
        if line is None:
            return None
        if line == b".":
            return b"".join(item + b"\r\n" for item in lines)
        if line.startswith(b"."):
            line = line[1:]
        total += len(line) + 2
        if total > MAX_DATA_BYTES:
            return None
        lines.append(line)


def check_auth_plain(state: FakeSmtpState, argument: str) -> bool:
    if state.auth is None:
        return False
    try:
        _authzid, user, password = base64.b64decode(argument).decode("utf-8").split("\0")
    except (ValueError, UnicodeDecodeError):
        return False
    return (user, password) == state.auth


async def handle_connection(state: FakeSmtpState, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    state.connections += 1

    async def reply(text: str) -> None:
        writer.write(text.encode("ascii") + b"\r\n")
        await writer.drain()

    sender = ""
    recipients: list[str] = []
    authed = state.auth is None
    secure = state.tls_mode == "tls"
    received_here = 0
    try:
        await reply(f"220 {HOSTNAME} ESMTP fake")
        while True:
            line = await read_line(reader)
            if line is None:
                return
            text = line.decode("utf-8", errors="replace")
            verb, _, rest = text.partition(" ")
            verb = verb.upper()
            state.commands.append(verb)
            state.secure_commands.append(secure)
            if verb == "EHLO":
                lines = [HOSTNAME, "8BITMIME"]
                if state.tls_mode == "starttls" and not secure:
                    lines.append("STARTTLS")
                if state.auth is not None:
                    lines.append("AUTH PLAIN")
                await reply("\r\n".join([f"250-{item}" for item in lines[:-1]] + [f"250 {lines[-1]}"]))
            elif verb == "HELO":
                await reply(f"250 {HOSTNAME}")
            elif verb == "STARTTLS" and state.tls_mode == "starttls" and state.tls_context is not None and not secure:
                await reply("220 2.0.0 ready to start TLS")
                await writer.start_tls(state.tls_context)
                secure = True
                sender, recipients = "", []
            elif verb == "AUTH":
                mechanism, _, argument = rest.partition(" ")
                if mechanism.upper() == "PLAIN" and check_auth_plain(state, argument):
                    authed = True
                    await reply("235 2.7.0 authenticated")
                else:
                    await reply("535 5.7.8 authentication failed")
            elif verb == "MAIL":
                if not authed:
                    await reply("530 5.7.0 authentication required")
                    continue
                if state.busy_after and received_here >= state.busy_after:
                    await reply("421 4.7.0 too many messages on this connection")
                    return
                parts = rest.partition(":")[2].split()  # '<a@b> BODY=8BITMIME' → 주소만
                sender = parts[0] if parts else ""
                recipients = []
                await reply("250 ok")
            elif verb == "RCPT":
                address = rest.partition(":")[2].strip().split(" ")[0]
                local = read_local_part(address)
                if local in state.rcpt_replies:
                    await reply(state.rcpt_replies[local])
                elif local in state.reject:
                    await reply("550 5.1.1 no such user")
                elif local in state.tempfail:
                    await reply("451 4.3.0 try again later")
                else:
                    recipients.append(address)
                    await reply("250 ok")
            elif verb == "DATA":
                if not recipients:
                    await reply("503 5.5.1 need RCPT first")
                    continue
                state.data_command.set()
                if state.ready_delay:
                    await asyncio.sleep(state.ready_delay)
                await reply("354 end data with <CR><LF>.<CR><LF>")
                body = await read_data(reader)
                if body is None:
                    return
                state.count += 1
                head = f"X-Envelope-From: {sender}\r\n" + "".join(f"X-Envelope-To: {item}\r\n" for item in recipients)
                (state.out_dir / f"{state.count}.eml").write_bytes(head.encode("utf-8") + body)
                sender, recipients = "", []
                state.body_received.set()  # 메일은 이미 받았다 — 늦는 것은 최종 응답뿐
                if state.data_delay:
                    await asyncio.sleep(state.data_delay)
                await reply("250 2.0.0 queued")
                received_here += 1
                if state.drop_after and received_here >= state.drop_after:
                    return
            elif verb == "RSET":
                sender, recipients = "", []
                await reply("250 ok")
            elif verb == "NOOP":
                await reply("250 ok")
            elif verb == "QUIT":
                await reply("221 bye")
                return
            else:
                await reply("502 5.5.2 command not implemented")
    except (ConnectionError, ssl.SSLError):
        return  # 클라이언트가 인증서를 거절하고 끊는 것도 장면이다
    finally:
        writer.close()


async def start_server(state: FakeSmtpState, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT) -> asyncio.Server:
    """서버를 띄워 돌려준다(port 0이면 빈 포트 — server.sockets[0].getsockname()[1])."""
    state.out_dir.mkdir(parents=True, exist_ok=True)
    state.count = len(list(state.out_dir.glob("*.eml")))
    context = state.tls_context if state.tls_mode == "tls" else None
    return await asyncio.start_server(lambda r, w: handle_connection(state, r, w), host, port, limit=MAX_LINE_BYTES, ssl=context)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="fake SMTP server for local mail tests (dev only)")
    parser.add_argument("--out", type=Path, required=True, help="folder for the received <n>.eml files")
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--reject", action="append", default=[], metavar="LOGIN", help="550 for this login id (repeatable)")
    parser.add_argument("--tempfail", action="append", default=[], metavar="LOGIN", help="451 for this login id (repeatable)")
    parser.add_argument("--auth", metavar="USER:PASSWORD", help="require AUTH PLAIN with this login")
    parser.add_argument("--tls", choices=("starttls", "tls"), help="offer STARTTLS, or speak TLS from the first byte")
    parser.add_argument("--tls-cert", type=Path, help="PEM certificate (with --tls)")
    parser.add_argument("--tls-key", type=Path, help="PEM private key (with --tls)")
    parser.add_argument("--data-delay", type=float, default=0.0, help="seconds to wait before the final 250 after the body")
    return parser.parse_args()


async def serve(args: argparse.Namespace) -> None:
    auth = tuple(args.auth.split(":", 1)) if args.auth else None
    state = FakeSmtpState(out_dir=args.out, reject=set(args.reject), tempfail=set(args.tempfail), auth=auth, data_delay=args.data_delay)  # type: ignore[arg-type]
    if args.tls:
        if not (args.tls_cert and args.tls_key):
            raise SystemExit("--tls needs --tls-cert and --tls-key")
        state.tls_mode = args.tls
        state.tls_context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        state.tls_context.load_cert_chain(args.tls_cert, args.tls_key)
    server = await start_server(state, args.host, args.port)
    print(f"fake SMTP on {args.host}:{args.port}, writing {args.out}", flush=True)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(serve(parse_args()))
    except KeyboardInterrupt:
        pass
