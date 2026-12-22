"""사내 AI 모델 부르기 — OpenAI 호환 POST {base}/chat/completions 한 번. 망으로 나가는 곳은 이 파일 하나(시험이 소스를 본다).

표준 라이브러리 http.client만(프록시 · 3xx 따라가기 없음, 접속 10초, 답 4 MiB 상한). 끊으면(취소 · 기한) 소켓을 바로 닫아 모델 서버가 생성을 멈추게 한다.
실패는 모두 AiCallError(code) — 주소 · 토큰 · 글은 예외 · 로그 어디에도 싣지 않는다(http.client 예외 글에 주소가 실린다 — 그래서 from None).
"""
# 출처: sop-archivist backend/app/ai_client.py · app/sop/ai/llm.py (2026-12-22 시제품 phase6/proto/ai_client.py를 옮김 — httpx2 대신 http.client, 모델 표 · 주기 점검 없음)

import asyncio
import http.client
import ipaddress
import json
import socket
import ssl
import threading
import time
import urllib.parse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.settings import settings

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


def _is_plain_text(value: object) -> bool:
    """글이고 보이는 ASCII(33 ~ 126)뿐이다 — 주소 · 토큰이 HTTP 줄과 머리 값에 그대로 들어가므로 빈칸 · 줄바꿈 · 한글이 있으면 못 쓴다."""
    return isinstance(value, str) and all(33 <= ord(char) < 127 for char in value)


def is_usable_token(token: str) -> bool:
    """비어 있거나(머리를 아예 뺀다) 보이는 ASCII뿐 — 자리표시를 그대로 둔 한글 토큰 · 줄바꿈 낀 토큰이 부를 때 500이 되지 않게 설정에서 거른다."""
    return token.strip() == "" or _is_plain_text(token.strip())


def _read_text_field(item: dict, key: str, *, default: str = "") -> str:
    value = item.get(key, default)
    if value is None:
        return default
    if not isinstance(value, str):
        raise ValueError("bad_endpoints")
    return value


def read_endpoints(raw: str, *, base_url: str, model: str, token: str) -> list[AiEndpoint]:
    """AI_ENDPOINTS(sop-archivist와 같은 JSON 배열)가 있으면 그것, 없으면 AI_BASE_URL · AI_MODEL 한 벌.

    서버마다 model(기본)과 models를 차례로 펴서 앞이 먼저 부를 모델이 된다. 칸의 형이 틀리면(글이 아닌 값 · models가 목록이 아님) ValueError("bad_endpoints") —
    글에 값을 싣지 않는다. 같은 name · model이 둘이어도 bad_endpoints. token이 null이면 토큰 없음.
    """
    if not raw.strip():
        return [AiEndpoint("default", base_url.strip(), model.strip(), token)] if base_url.strip() or model.strip() else []
    try:
        items = json.loads(raw)
    except (ValueError, RecursionError):
        raise ValueError("bad_endpoints") from None
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise ValueError("bad_endpoints")
    found = []
    for item in items:
        name, url = _read_text_field(item, "name"), _read_text_field(item, "base_url")
        if not name or not url:
            raise ValueError("bad_endpoints")
        models = item.get("models") if item.get("models") is not None else []
        if not isinstance(models, list) or not all(isinstance(entry, str) for entry in models):
            raise ValueError("bad_endpoints")
        for entry in dict.fromkeys([_read_text_field(item, "model"), *models]):
            if entry:
                found.append(AiEndpoint(name, url.strip(), entry, _read_text_field(item, "token")))
    if len({(endpoint.name, endpoint.model) for endpoint in found}) != len(found):
        raise ValueError("bad_endpoints")  # 같은 이름 · 모델이 둘이면 모델 표시 이름 · 쉬는 모델 기억 · 마지막 실패가 서로 섞인다
    return found


def is_usable_url(base_url: str) -> bool:
    """http · https 주소 꼴 — 못 읽는 주소는 예외가 아니라 False(urlsplit · port가 ValueError를 낸다). 보이는 ASCII뿐 · 사용자 정보 없음 · 호스트 이름이 IDNA로 풀림."""
    text = base_url.strip()
    try:
        parts = urllib.parse.urlsplit(text)
        host = parts.hostname
        parts.port  # noqa: B018 -- 글자 포트 · 범위 밖 포트는 여기서 ValueError
        if not host or parts.scheme not in ("http", "https") or "@" in parts.netloc or not _is_plain_text(text):
            return False
        host.encode("idna")  # 점 둘 · 너무 긴 이름은 UnicodeError
    except (ValueError, UnicodeError):
        return False
    return True


def is_public_address(address: str) -> bool:
    """공인 주소(ipaddress.is_global)인가 — 사설 · 루프백 · 링크로컬은 아니다. IPv4를 담은 IPv6 꼴은 안쪽 주소로 본다. 못 읽는 글은 False."""
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global


def open_connection(endpoint: AiEndpoint) -> tuple[http.client.HTTPConnection, str]:
    """시험이 바꿔 끼우는 경계 — 연결 하나와 경로. 프록시 · 3xx 따라가기가 없다(http.client는 둘 다 하지 않는다). 주소가 틀리면 config(글 없이)."""
    if not is_usable_url(endpoint.base_url):
        raise AiCallError("config")
    parts = urllib.parse.urlsplit(endpoint.base_url.strip())
    try:
        if parts.scheme == "https":
            conn: http.client.HTTPConnection = http.client.HTTPSConnection(parts.hostname, parts.port, timeout=CONNECT_SECONDS, context=ssl.create_default_context())
        else:
            conn = http.client.HTTPConnection(parts.hostname, parts.port, timeout=CONNECT_SECONDS)
    except (ValueError, UnicodeError, http.client.InvalidURL):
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
        response: http.client.HTTPResponse | None = None
        try:
            if self.conn.sock is None:
                try:
                    self.conn.connect()
                except (OSError, http.client.HTTPException):  # 접속 기한(TimeoutError)도 접속 실패 — 답이 늦은 timeout과 다르다(모델을 쉬게 하는 것은 같다)
                    raise AiCallError("connection") from None
            self.sock = self.conn.sock  # 답을 받으면 http.client가 conn.sock을 비운다 — 끊을 손잡이를 따로 쥔다
            if self.is_stopped.is_set():
                raise OSError("hung up")
            self.check_peer()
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
            if response.length:  # 알린 길이보다 짧게 끊긴 답 — read1은 모자라도 오류를 내지 않는다
                raise OSError("short reply")
            return response.status, b"".join(chunks)
        except TimeoutError:
            raise AiCallError("timeout") from None
        except http.client.InvalidURL:
            raise AiCallError("config") from None
        except (OSError, http.client.HTTPException):
            raise AiCallError("connection") from None
        except ValueError:  # 머리 값 · 경로에 못 쓰는 글자(UnicodeError 포함) — 값은 싣지 않는다
            raise AiCallError("config") from None
        finally:
            if response is not None:
                response.close()  # will_close 답은 소켓을 response가 쥔다 — 답 중간에 걸려도 여기서 닫는다
            self.conn.close()
            if self.sock is not None:
                self.sock.close()

    def check_peer(self) -> None:
        """접속한 상대가 공인 주소면 글을 보내기 전에 멈춘다 — 원문이 사내 모델 밖으로 나가지 않는다(AI_ALLOW_PUBLIC_ADDRESS로만 풂)."""
        if self.sock is not None and not settings.ai_allow_public_address and is_public_address(str(self.sock.getpeername()[0])):
            raise AiCallError("public_address")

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
