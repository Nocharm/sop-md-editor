"""AI 시험 도우미 — 진짜 소켓의 가짜 모델 서버(원시 · 가짜 AI 서버), 설정 바꾸기, ai_calls 읽기, call_chat 자리의 번역 모델(FakeModel) · 번역 확인 모델(FakeChecker)."""

import json
import re
import socket
import threading
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import delete, select

from app.ai.client import AiEndpoint, AiReply
from app.ai.models import AiCall
from app.db import SessionLocal

Behaviour = Callable[[socket.socket, "RawRequest"], None]
DATA_RE = re.compile(r"<<<DATA (\w+)>>>\n(.*)\n<<<END DATA \1>>>", re.DOTALL)
_MINUTES_RE = re.compile(r"(\d+)분")
_HANGUL_RUN_RE = re.compile("[가-힣]+")


@dataclass
class RawRequest:
    raw_headers: str
    body: bytes

    @property
    def headers(self) -> dict[str, str]:
        lines = self.raw_headers.split("\r\n")[1:]
        return {line.split(":", 1)[0].strip().lower(): line.split(":", 1)[1].strip() for line in lines if ":" in line}

    @property
    def path(self) -> str:
        return self.raw_headers.split(" ", 2)[1]

    def read_json(self) -> dict:
        return json.loads(self.body)


@dataclass
class RawServer:
    """127.0.0.1의 빈 포트에서 연결마다 behaviour를 한 번 돌린다 — 받은 요청을 requests에 쌓는다."""

    behaviour: Behaviour
    requests: list[RawRequest] = field(default_factory=list)
    peer_closed: threading.Event = field(default_factory=threading.Event)
    port: int = 0

    def serve(self, listener: socket.socket) -> None:
        while True:
            try:
                conn, _addr = listener.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _handle(self, conn: socket.socket) -> None:
        with conn:
            data = b""
            while b"\r\n\r\n" not in data:
                chunk = conn.recv(65536)
                if not chunk:
                    return
                data += chunk
            head, _sep, body = data.partition(b"\r\n\r\n")
            headers = head.decode()
            length = next((int(line.split(":")[1]) for line in headers.split("\r\n") if line.lower().startswith("content-length")), 0)
            while len(body) < length:
                body += conn.recv(65536)
            request = RawRequest(headers, body)
            self.requests.append(request)
            self.behaviour(conn, request)


@contextmanager
def serve_raw(behaviour: Behaviour) -> Iterator[RawServer]:
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    server = RawServer(behaviour, port=listener.getsockname()[1])
    accepting = threading.Thread(target=server.serve, args=(listener,), daemon=True)
    accepting.start()
    try:
        yield server
    finally:
        # 리눅스의 close()는 accept()에서 기다리는 스레드를 깨우지 않아 닫은 포트가 연결을 하나 더 받는다 — shutdown으로 먼저 깨운다
        try:
            listener.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass  # 맥 · 윈도우는 듣는 소켓의 shutdown을 거절한다(ENOTCONN) — 거기서는 close()가 깨운다
        listener.close()
        accepting.join(5)
        assert not accepting.is_alive()  # 여기를 지나면 그 포트는 정말 닫혔다


def reply_json(status: int, body: object) -> Behaviour:
    def behave(conn: socket.socket, _request: RawRequest) -> None:
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        conn.sendall(f"HTTP/1.1 {status} X\r\nContent-Type: application/json\r\nContent-Length: {len(raw)}\r\nConnection: close\r\n\r\n".encode() + raw)

    return behave


def completion(content: str | None, finish_reason: str = "stop", usage: bool = True) -> dict:
    body: dict = {"choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": finish_reason}]}
    if usage:
        body["usage"] = {"prompt_tokens": 11, "completion_tokens": 7}
    return body


def hold_until_peer_closes(server_holder: list[RawServer]) -> Behaviour:
    """요청을 받고 답하지 않는다 — 부르는 쪽이 소켓을 닫으면(recv가 빈 바이트) peer_closed를 켠다."""

    def behave(conn: socket.socket, _request: RawRequest) -> None:
        conn.settimeout(10)
        try:
            while conn.recv(1024):
                pass
        except OSError:
            pass
        server_holder[0].peer_closed.set()

    return behave


async def read_calls() -> list[AiCall]:
    async with SessionLocal() as session:
        return list((await session.scalars(select(AiCall).order_by(AiCall.id))).all())


async def clear_calls() -> None:
    async with SessionLocal() as session:
        await session.execute(delete(AiCall))
        await session.commit()


def pretend(text: str) -> str:
    """얌전한 모델의 번역 흉내 — 분은 minutes로, 한글 덩이는 word로. 숫자 · 아이콘 · 주소 · 굵게는 그대로 둔다."""
    return _HANGUL_RUN_RE.sub("word", _MINUTES_RE.sub(r"\1 minutes ", text)).strip()


@dataclass
class FakeModel:
    """call_chat 자리에 끼우는 번역 모델 — 구분 줄 사이의 데이터를 읽어 조각마다 translate(항목)로 답한다. None이면 그 조각을 빠뜨린다.

    on_call은 답하기 전에 그 호출의 차례(1부터)로 불린다 — 모델이 생각하는 사이 다른 사람이 저장하는 일, 화면이 끊는 일, 실패를 여기서 흉내 낸다."""

    translate: Callable[[dict[str, Any]], str | None] = lambda item: pretend(item["text"])
    on_call: Callable[[int], Awaitable[None]] | None = None
    mix_up: Callable[[int, list[dict[str, Any]]], list[dict[str, Any]]] | None = None  # 답의 짜임을 망친다 — (물음의 차례, 바른 항목들) → 보낼 항목들
    payloads: list[dict[str, Any]] = field(default_factory=list)
    systems: list[str] = field(default_factory=list)

    async def __call__(self, _endpoint: AiEndpoint, messages: list[dict[str, str]], *, max_tokens: int, timeout: float) -> AiReply:
        system, user = messages
        found = DATA_RE.search(user["content"])
        assert found is not None
        payload = json.loads(found.group(2))
        self.systems.append(system["content"])
        self.payloads.append(payload)
        if self.on_call is not None:
            await self.on_call(len(self.payloads))
        texts = [(item["key"], self.translate(item)) for item in payload["items"]]
        items = [{"key": key, "text": text} for key, text in texts if text is not None]
        if self.mix_up is not None:
            items = self.mix_up(len(self.payloads), items)
        return AiReply(json.dumps({"items": items}, ensure_ascii=False), False, 11, 7)

    @property
    def asked(self) -> list[list[str]]:
        """물음마다 보낸 조각 글."""
        return [[item["text"] for item in payload["items"]] for payload in self.payloads]


@dataclass
class FakeChecker:
    """call_chat 자리에 끼우는 번역 확인 모델 — 구분 줄 사이의 pairs를 읽어 짝마다 judge(짝)로 답한다. None이면 그 짝을 빠뜨리고, {"verdict": ...} 칸은 열쇠를 붙여 그대로 돌려준다.

    on_call · mix_up은 FakeModel과 같다 — 모델이 생각하는 사이 다른 사람이 저장하는 일을, 답의 짜임을 망치는 일을 여기서 흉내 낸다."""

    judge: Callable[[dict[str, Any]], dict[str, Any] | None] = lambda pair: {"verdict": "ok"}
    on_call: Callable[[int], Awaitable[None]] | None = None
    mix_up: Callable[[int, list[dict[str, Any]]], list[dict[str, Any]]] | None = None
    payloads: list[dict[str, Any]] = field(default_factory=list)
    systems: list[str] = field(default_factory=list)

    async def __call__(self, _endpoint: AiEndpoint, messages: list[dict[str, str]], *, max_tokens: int, timeout: float) -> AiReply:
        system, user = messages
        found = DATA_RE.search(user["content"])
        assert found is not None
        payload = json.loads(found.group(2))
        self.systems.append(system["content"])
        self.payloads.append(payload)
        if self.on_call is not None:
            await self.on_call(len(self.payloads))
        items = [{"key": pair["key"], **verdict} for pair in payload["pairs"] if (verdict := self.judge(pair)) is not None]
        if self.mix_up is not None:
            items = self.mix_up(len(self.payloads), items)
        return AiReply(json.dumps({"items": items}, ensure_ascii=False), False, 11, 7)

    @property
    def asked(self) -> list[list[tuple[str, str]]]:
        """물음마다 보낸 짝의 (영어, 한국어) 글."""
        return [[(pair["en"], pair["ko"]) for pair in payload["pairs"]] for payload in self.payloads]
