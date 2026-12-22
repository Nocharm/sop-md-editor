"""사내 AI 모델 부르기 — OpenAI 호환 POST {base}/chat/completions 한 번. 망으로 나가는 곳은 이 파일 하나(시험이 소스를 본다).

표준 라이브러리 http.client만(프록시 · 3xx 따라가기 없음, 접속 10초, 답 4 MiB 상한). 끊으면(취소 · 기한) 소켓을 바로 닫아 모델 서버가 생성을 멈추게 한다.
실패는 모두 AiCallError(code) — 주소 · 토큰 · 글은 예외 · 로그 어디에도 싣지 않는다(http.client 예외 글에 주소가 실린다 — 그래서 from None).
"""
# 출처: sop-archivist backend/app/ai_client.py · app/sop/ai/llm.py (2026-12-22 시제품 phase6/proto/ai_client.py를 옮김 — httpx2 대신 http.client, 모델 표 · 주기 점검 없음)

import asyncio
import http.client
import json
import socket
import ssl
import threading
import time
import urllib.parse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

CONNECT_SECONDS = 10.0  # 죽은 서버를 기다리는 시간 — 답을 기다리는 시간과 따로
WAIT_MARGIN_SECONDS = 1.0  # 스레드가 제 기한으로 끝낼 틈 — 넘기면 부르는 쪽이 먼저 끊는다
MAX_REPLY_BYTES = 4 * 1024 * 1024  # 답 상한 — 넘으면 bad_reply(한 번의 답은 평균 1,000 토큰이라 한참 위)
READ_CHUNK_BYTES = 64 * 1024
TEMPERATURE = 0.2  # 번역 · 대조는 같은 입력에 같은 답이 낫다


class AiCallError(Exception):
    """timeout · connection(접속 · 끊김) · server_error(5xx) · client_error(4xx · 3xx) · bad_reply(읽을 수 없는 본문) · config(주소 꼴)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class AiEndpoint:
    name: str
    base_url: str
    model: str
    token: str = ""


@dataclass(frozen=True)
class AiReply:
    content: str  # 생각만 하고 끝난 답(content null)은 ""
    is_cut: bool  # finish_reason == "length" — max_tokens에 걸려 잘린 답
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


def read_endpoints(raw: str, *, base_url: str, model: str, token: str) -> list[AiEndpoint]:
    """AI_ENDPOINTS(sop-archivist와 같은 JSON 배열)가 있으면 그것, 없으면 AI_BASE_URL · AI_MODEL 한 벌.

    서버마다 model(기본)과 models를 차례로 펴서 앞이 먼저 부를 모델이 된다. 꼴이 틀리면 ValueError(글에 값을 싣지 않는다).
    """
    if not raw.strip():
        return [AiEndpoint("default", base_url.strip(), model.strip(), token)] if base_url.strip() or model.strip() else []
    try:
        items = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError("bad_endpoints") from None
    if not isinstance(items, list) or not all(isinstance(item, dict) and item.get("name") and item.get("base_url") for item in items):
        raise ValueError("bad_endpoints")
    found = []
    for item in items:
        models = item.get("models", [])
        if not isinstance(models, list):
            raise ValueError("bad_endpoints")
        for name in dict.fromkeys([item.get("model", ""), *models]):
            if name:
                found.append(AiEndpoint(str(item["name"]), str(item["base_url"]).strip(), str(name), str(item.get("token", ""))))
    return found


def is_usable_url(base_url: str) -> bool:
    parts = urllib.parse.urlsplit(base_url.strip())
    return parts.scheme in ("http", "https") and bool(parts.hostname)


def open_connection(endpoint: AiEndpoint) -> tuple[http.client.HTTPConnection, str]:
    """시험이 바꿔 끼우는 경계 — 연결 하나와 경로. 프록시 · 3xx 따라가기가 없다(http.client는 둘 다 하지 않는다)."""
    parts = urllib.parse.urlsplit(endpoint.base_url.strip())
    if not is_usable_url(endpoint.base_url):
        raise AiCallError("config")
    try:
        if parts.scheme == "https":
            conn: http.client.HTTPConnection = http.client.HTTPSConnection(parts.hostname, parts.port, timeout=CONNECT_SECONDS, context=ssl.create_default_context())
        else:
            conn = http.client.HTTPConnection(parts.hostname, parts.port, timeout=CONNECT_SECONDS)
    except ValueError:  # 포트가 숫자가 아니다
        raise AiCallError("config") from None
    return conn, parts.path.rstrip("/") + "/chat/completions"


class _Call:
    """스레드에서 도는 요청 하나 — hang_up이 다른 스레드에서 소켓을 닫는다."""

    def __init__(self, conn: http.client.HTTPConnection, path: str, body: bytes, headers: Mapping[str, str], timeout: float) -> None:
        self.conn, self.path, self.body, self.headers, self.timeout = conn, path, body, dict(headers), timeout
        self.sock: socket.socket | None = None
        self.is_stopped = threading.Event()  # 접속 중에 끊겼으면 연결이 된 뒤 요청을 보내지 않는다

    def run(self) -> tuple[int, bytes]:
        deadline = time.monotonic() + self.timeout
        try:
            if self.conn.sock is None:
                self.conn.connect()
            self.sock = self.conn.sock  # 답을 받으면 http.client가 conn.sock을 비운다 — 끊을 손잡이를 따로 쥔다
            if self.is_stopped.is_set():
                raise OSError("hung up")
            self.sock.settimeout(self.timeout)
            self.conn.request("POST", self.path, self.body, self.headers)
            response = self.conn.getresponse()
            chunks, size = [], 0
            while chunk := response.read1(READ_CHUNK_BYTES):
                size += len(chunk)
                if size > MAX_REPLY_BYTES:
                    raise AiCallError("bad_reply")
                if time.monotonic() > deadline:  # 조금씩 흘리는 상대도 전체 기한에 끊는다
                    raise TimeoutError
                chunks.append(chunk)
            return response.status, b"".join(chunks)
        except TimeoutError:
            raise AiCallError("timeout") from None
        except (OSError, http.client.HTTPException):
            raise AiCallError("connection") from None
        finally:
            self.conn.close()

    def hang_up(self) -> None:
        self.is_stopped.set()
        if self.sock is not None:
            try:
                self.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass  # 이미 닫혔다


async def call_chat(endpoint: AiEndpoint, messages: Sequence[Mapping[str, str]], *, max_tokens: int, timeout: float) -> AiReply:
    """모델 하나에 한 번. 취소되면(부른 화면이 끊음 · 전체 기한) 소켓을 바로 닫고 CancelledError를 그대로 올린다."""
    conn, path = open_connection(endpoint)
    payload = {
        "model": endpoint.model,
        "messages": list(messages),
        "temperature": TEMPERATURE,
        "response_format": {"type": "json_object"},
        "max_tokens": max_tokens,
        "chat_template_kwargs": {"reasoning_effort": "low", "clear_thinking": True},  # 사내 SGLang GLM — 생각을 가장 적게(sop-archivist와 같게)
    }
    headers = {"Content-Type": "application/json", "Accept": "application/json", "Connection": "close"}
    if endpoint.token.strip():  # 토큰이 비면 헤더를 아예 뺀다 — 빈 Bearer를 거절하는 게이트웨이가 있다
        headers["Authorization"] = f"Bearer {endpoint.token.strip()}"
    call = _Call(conn, path, json.dumps(payload, ensure_ascii=False).encode(), headers, timeout)
    work = asyncio.get_running_loop().run_in_executor(None, call.run)
    try:
        status, body = await asyncio.wait_for(asyncio.shield(work), timeout + WAIT_MARGIN_SECONDS)
    except (TimeoutError, asyncio.CancelledError) as exc:
        call.hang_up()
        work.add_done_callback(lambda done: done.exception())  # 끊긴 스레드의 예외를 거둔다("never retrieved" 경고 없이)
        if isinstance(exc, asyncio.CancelledError):
            raise
        raise AiCallError("timeout") from None
    if status >= 500:
        raise AiCallError("server_error")
    if status >= 300:
        raise AiCallError("client_error")
    return read_reply(body)


def read_reply(body: bytes) -> AiReply:
    try:
        data = json.loads(body)
        choice = data["choices"][0]
        content = choice["message"].get("content")
        usage = data.get("usage") or {}
        prompt_tokens, completion_tokens = usage.get("prompt_tokens"), usage.get("completion_tokens")
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError):
        raise AiCallError("bad_reply") from None
    if content is not None and not isinstance(content, str):
        raise AiCallError("bad_reply")
    return AiReply(
        content or "",
        choice.get("finish_reason") == "length",
        prompt_tokens if isinstance(prompt_tokens, int) else None,
        completion_tokens if isinstance(completion_tokens, int) else None,
    )
