r"""가짜 사내 AI(OpenAI 호환) — 로컬에서 6단계 AI(초안 · 번역 확인 · 관리 시험)를 처음부터 끝까지 돌려 본다. 합성 자료만, 서버에서 돌리지 않는다. 표준 라이브러리만.

배선 확인용이다 — 번역 품질 · 속도 · 정확도의 근거가 아니다(사내 모델은 이 맥에 없다).

backend/ 에서 띄운다(127.0.0.1만 듣는다):
    bash:        .venv/bin/python -m scripts.fake_ai_server --port 9789
    PowerShell:  .venv\Scripts\python -m scripts.fake_ai_server --port 9789
backend를 이쪽으로:
    bash:        AI_ENABLED=true AI_BASE_URL=http://127.0.0.1:9789/v1 AI_MODEL=fake .venv/bin/uvicorn app.main:app --reload --port 8787
    PowerShell:  $env:AI_ENABLED="true"; $env:AI_BASE_URL="http://127.0.0.1:9789/v1"; $env:AI_MODEL="fake"; .venv\Scripts\uvicorn app.main:app --reload --port 8787

계약은 OpenAI 호환과 같다: POST <아무 경로>/chat/completions, 사용자 메시지에 구분 줄(<<<DATA 값>>> … <<<END DATA 값>>>) 사이의 JSON 한 줄 — 그 안 task로 답을 고른다.
  translate  items[{key, text}] → 한글 낱말만 정해 둔 영어로 바꾼 {"items": [{key, text}]}(열쇠는 받은 그대로, 숫자 · :icon[…] · 영어는 그대로, 모르는 한글은 그대로 남는다)
  check      pairs[{key, en, ko}] → 두 글의 숫자가 다르면 meaning, 아니면 ok  ·  ping  → {"items": [{"n": 1, "text": "ok"}]}
  correct    items[{key, kind, en, ko, differs_en, differs_ko}] → 숫자 · 단위가 다르면 영어를 한국어에 맞춘 글, 뜻이 다른 것은 side none, 그리고 할 일이 가장 많은 장을 말하는 요약
  terms      pairs[{ko, en}] → 정해 둔 용어(SPLIT_TERMS) 가운데 두 가지로 옮긴 것 — 배지(media · medium)
돌리는 중에 장면 바꾸기(토큰은 보지 않는다):
    curl -X POST http://127.0.0.1:9789/_mode -d '{"mode": "503"}'
  normal       정상  ·  503  모든 요청에 503  ·  slow  답을 늦춘다(seconds, 기본 30 — 기한 · 끊기를 본다)  ·  fence  ```json 울타리 + 생각 글 + 앞뒤 말로 감싼 답
  drop-number  번역에서 숫자를 뺀다(막음 · 경고를 본다)  ·  cut  답을 반쯤에서 자르고 finish_reason "length"  ·  null  content가 null인 답(생각만 하고 끝남)
"""

import argparse
import json
import re
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

DEFAULT_PORT = 9789  # backend 8787 · 가짜 HR 9787 · 가짜 SMTP 9788 옆 — sop-archivist의 가짜 서버(9999 · 9998)와 겹치지 않게
MODES = ("normal", "503", "slow", "fence", "drop-number", "cut", "null")
DEFAULT_SLOW_SECONDS = 30.0
MAX_REQUEST_BYTES = 4 * 1024 * 1024
DATA_RE = re.compile(r"<<<DATA (\w+)>>>\n(.*)\n<<<END DATA \1>>>", re.DOTALL)

# 한글 낱말 → 영어(긴 것부터 바꾼다). 단위는 숫자 바로 뒤의 것만 — "30분" → "30 minutes"
KO_TO_EN = {
    "절차": "Procedures", "목적": "Purpose", "범위": "Scope", "책임": "Responsibilities", "정의": "Definitions", "참고 문서": "References",
    "보안경": "safety goggles", "장갑": "gloves", "원료": "raw material", "칭량": "weighing", "전원": "power", "설치": "installation",
    "확인한다": "Check", "착용한다": "Wear", "끈다": "Turn off", "기록한다": "Record", "보관한다": "Store", "안에": "within", "동안": "for",
    "이내로": "within", "하지 않는다": "Do not", "한다": "Do",
}
KO_UNITS = {"분": " minutes", "시간": " hours", "초": " seconds", "일": " days"}
SPLIT_TERMS = {"배지": ("media", "medium"), "세척액": ("cleaning solution", "washing liquid"), "기록지": ("record sheet", "log sheet")}  # 두 가지로 옮긴 것으로 알릴 용어 — 스모크 문서에 이 말을 쓴다
UNIT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(분|시간|초|일)(?![가-힣])")
NUMBER_RE = re.compile(r"\d+(?:[.,]\d+)*")
FACT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(분|시간|초|일|minutes?|hours?|seconds?|days?|min|h|sec)?(?![가-힣A-Za-z])")
UNIT_NAMES = {"분": "min", "minute": "min", "min": "min", "시간": "hour", "hour": "hour", "h": "hour", "초": "sec", "second": "sec", "sec": "sec", "일": "day", "day": "day"}
HANGUL_RE = re.compile(r"[가-힣]")


def translate_text(text: str, *, drop_numbers: bool = False) -> str:
    """합성 번역 — 정해 둔 한글 낱말과 숫자 뒤 단위만 바꾸고 나머지는 그대로(번역이 아니라 배선 확인)."""
    out = UNIT_RE.sub(lambda m: m.group(1) + KO_UNITS[m.group(2)], text)
    for ko in sorted(KO_TO_EN, key=len, reverse=True):
        out = out.replace(ko, KO_TO_EN[ko])
    return NUMBER_RE.sub("", out) if drop_numbers else out


def read_facts(text: str) -> list[tuple[str, str]]:
    """글에 든 (숫자, 시간 단위) — 단위는 영어 · 한국어를 같은 낱말로 맞춘다(30분 = 30 minutes). 단위가 없으면 빈 글."""
    return sorted((number, UNIT_NAMES.get(unit.lower().rstrip("s"), "")) for number, unit in FACT_RE.findall(text))


def check_pair(pair: dict[str, Any]) -> dict[str, Any]:
    """두 글의 (숫자, 단위)가 다르면 meaning(다른 낱말은 그 숫자와 단위), 아니면 ok — 사내 모델의 판단을 흉내 내지 않는 배선 확인용."""
    en, ko = str(pair.get("en", "")), str(pair.get("ko", ""))
    en_facts, ko_facts = read_facts(en), read_facts(ko)
    if en_facts == ko_facts:
        return {"key": pair["key"], "verdict": "ok"}
    differ = next((fact for fact in en_facts + ko_facts if en_facts.count(fact) != ko_facts.count(fact)), ("", ""))
    pattern = re.compile(rf"{re.escape(differ[0])}\s*[^\s\d]*")
    en_hit, ko_hit = pattern.search(en), pattern.search(ko)
    return {
        "key": pair["key"], "verdict": "meaning",
        "en": en_hit.group(0) if en_hit else "", "ko": ko_hit.group(0) if ko_hit else "",
        "note_en": "The numbers or units in the two languages differ.", "note_ko": "두 언어의 숫자나 단위가 다릅니다.",
    }


def correct_item(item: dict[str, Any]) -> dict[str, Any]:
    """영어의 어긋난 값 자리에 한국어의 값을 영어 단위로 — 뜻이 다른 것은 어느 쪽이 맞는지 모른다고 한다."""
    en, wrong, right = (str(item.get(name, "")) for name in ("en", "differs_en", "differs_ko"))
    if item.get("kind") not in ("number", "unit") or not wrong or not right:
        return {"key": item["key"], "side": "none", "text": "", "note_ko": "어느 쪽이 맞는지 보여 주는 내용이 없습니다.", "note_en": "Nothing shows which side is right."}
    text = en
    for old, new in zip(wrong.split(", "), right.split(", "), strict=False):
        text = text.replace(old, UNIT_RE.sub(lambda m: m.group(1) + KO_UNITS[m.group(2)], new), 1)
    return {"key": item["key"], "side": "en", "text": text, "note_ko": f"한국어에는 {right}으로 적혀 있습니다.", "note_en": f"The Korean text says {right}."}


def summarize(data: dict[str, Any]) -> dict[str, str]:
    """막음이 가장 많은 장 — 없으면 남은 수만."""
    chapters = sorted(data.get("chapters", []), key=lambda chapter: -(chapter.get("block", 0) * 100 + chapter.get("warn", 0)))
    if not chapters:
        return {"ko": "문서 정보에 할 일이 남아 있습니다.", "en": "What is left is in the document header."}
    top = chapters[0]
    return {"ko": f"{top['number']}장 {top['ko']}에 할 일이 가장 많습니다.", "en": f"Most of the work is in chapter {top['number']}, {top['en'] or top['ko']}."}


def find_split_terms(pairs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """정해 둔 용어가 든 짝들의 영어에 두 이름이 모두 나오면."""
    found = []
    for ko, names in SPLIT_TERMS.items():
        texts = [str(pair.get("en", "")).lower() for pair in pairs if ko in str(pair.get("ko", ""))]
        used = [name for name in names if any(name in text for text in texts)]
        if len(used) > 1:
            found.append({"ko": ko, "en": used})
    return found


def build_answer(task: str, data: dict[str, Any], mode: str) -> dict[str, Any] | None:
    """task별 답 — 모르는 task면 None(400)."""
    if task == "translate":
        return {"items": [{"key": item["key"], "text": translate_text(str(item.get("text", "")), drop_numbers=mode == "drop-number")} for item in data.get("items", [])]}
    if task == "check":
        return {"items": [check_pair(pair) for pair in data.get("pairs", [])]}
    if task == "correct":
        return {"summary": summarize(data), "items": [correct_item(item) for item in data.get("items", [])]}
    if task == "terms":
        return {"items": find_split_terms(data.get("pairs", []))}
    if task == "ping":
        return {"items": [{"n": 1, "text": "ok"}]}
    return None


def build_completion(content: str | None, *, finish_reason: str = "stop") -> dict[str, Any]:
    tokens = max(1, len(content or "") // 3)
    return {
        "id": "fake-completion", "object": "chat.completion", "model": "fake",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": finish_reason}],
        "usage": {"prompt_tokens": 40, "completion_tokens": tokens, "total_tokens": 40 + tokens},
    }


class FakeAiHandler(BaseHTTPRequestHandler):
    server: "FakeAiServer"

    def log_message(self, *_args: Any) -> None:
        pass  # 요청 줄에 글이 든 적은 없지만 소리는 내지 않는다

    def _send(self, status: int, body: dict[str, Any]) -> None:
        raw = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _read_body(self) -> dict[str, Any] | None:
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_REQUEST_BYTES:
            return None
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            return None
        return body if isinstance(body, dict) else None

    def do_POST(self) -> None:  # noqa: N802 -- BaseHTTPRequestHandler의 이름
        body = self._read_body()
        if body is None:
            self._send(HTTPStatus.BAD_REQUEST, {"error": "bad_request"})
        elif self.path == "/_mode":
            self._handle_mode(body)
        elif self.path.endswith("/chat/completions"):
            self._handle_chat(body)
        else:
            self._send(HTTPStatus.NOT_FOUND, {"error": "not_found"})

    def _handle_mode(self, body: dict[str, Any]) -> None:
        mode = body.get("mode")
        if mode not in MODES:
            self._send(HTTPStatus.BAD_REQUEST, {"error": "unknown_mode", "modes": list(MODES)})
            return
        self.server.mode = mode
        if isinstance(body.get("seconds"), int | float):
            self.server.slow_seconds = float(body["seconds"])
        self._send(HTTPStatus.OK, {"mode": mode, "seconds": self.server.slow_seconds})

    def _handle_chat(self, body: dict[str, Any]) -> None:
        mode = self.server.mode
        if mode == "503":
            self._send(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "unavailable"})
            return
        if mode == "slow":
            time.sleep(self.server.slow_seconds)
        messages = body.get("messages")
        user = next((m.get("content", "") for m in reversed(messages) if isinstance(m, dict) and m.get("role") == "user"), "") if isinstance(messages, list) else ""
        found = DATA_RE.search(user)
        try:
            data = json.loads(found.group(2)) if found else None
        except ValueError:
            data = None
        answer = build_answer(str(data.get("task")), data, mode) if isinstance(data, dict) else None
        if answer is None:
            self._send(HTTPStatus.BAD_REQUEST, {"error": "unknown_task"})
            return
        text = json.dumps(answer, ensure_ascii=False)
        if mode == "null":
            self._send(HTTPStatus.OK, build_completion(None))
        elif mode == "cut":
            self._send(HTTPStatus.OK, build_completion(text[: max(1, len(text) // 2)], finish_reason="length"))
        elif mode == "fence":
            self._send(HTTPStatus.OK, build_completion(f"Thinking about it.</think>Here is the answer:\n```json\n{text}\n```\nHope it helps."))
        else:
            self._send(HTTPStatus.OK, build_completion(text))


class FakeAiServer(ThreadingHTTPServer):
    daemon_threads = True  # 늦는 장면의 스레드가 내릴 때 붙잡지 않게

    def __init__(self, address: tuple[str, int], mode: str) -> None:
        super().__init__(address, FakeAiHandler)
        self.mode = mode
        self.slow_seconds = DEFAULT_SLOW_SECONDS


def build_server(port: int, mode: str = "normal") -> FakeAiServer:
    return FakeAiServer(("127.0.0.1", port), mode)


def main() -> None:
    parser = argparse.ArgumentParser(description="Fake company AI (OpenAI compatible) for local tests")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--mode", choices=MODES, default="normal")
    args = parser.parse_args()
    server = build_server(args.port, args.mode)
    print(f"fake AI on http://127.0.0.1:{server.server_port}/v1 (mode {args.mode}; POST /_mode to change)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
