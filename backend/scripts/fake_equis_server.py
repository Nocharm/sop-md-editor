r"""가짜 EQUIS 조회 웹훅(n8n 질의 웹훅 흉내) — 로컬에서 문서 번호 조회를 처음부터 끝까지 돌려 본다. 합성 자료만, 서버에서 돌리지 않는다. 표준 라이브러리만.

backend/ 에서 띄운다(127.0.0.1만 듣는다):
    bash:        .venv/bin/python -m scripts.fake_equis_server --port 9790
    PowerShell:  .venv\Scripts\python -m scripts.fake_equis_server --port 9790
backend를 이쪽으로:
    bash:        N8N_QUERY_URL=http://127.0.0.1:9790/webhook/query EQUIS_EDW_TABLE=fake.EQUIS_DOCUMENT EQUIS_DOC_URL_BASE=http://127.0.0.1:9790 .venv/bin/uvicorn app.main:app --reload --port 8787
    PowerShell:  $env:N8N_QUERY_URL="http://127.0.0.1:9790/webhook/query"; $env:EQUIS_EDW_TABLE="fake.EQUIS_DOCUMENT"; $env:EQUIS_DOC_URL_BASE="http://127.0.0.1:9790"; .venv\Scripts\uvicorn app.main:app --reload --port 8787

계약은 사내 웹훅과 같다: 아무 경로에 POST JSON {"kind": "table_preview", schema, table, limit, "filters": [{column, op, value}]}(옛 칸 filter_column · filter_value · filter_mode도), 응답
{query, rows} — 행에는 표의 모든 칸이 온다(사람 이름 칸도). 그 밖의 kind → 400. 아는 번호와 버전은 아래 _build_rows, 모르는 번호는 0행이다.
돌리는 중에 장면 바꾸기:
    curl -X POST http://127.0.0.1:9790/_mode -d '{"mode": "approved"}'
  normal      SOP-IMP-0101은 4.0 Effective, SOP-QA-0044는 3.0 Effective · 4.0 In Review  ·  approved  SOP-IMP-0101의 5.0이 승인되어 Effective(승인 2026-12-23 · 시행 2027-01-04)
  down        모든 조회에 503  ·  slow  답을 늦춘다(seconds, 기본 15 — 조회 기한 10초를 넘긴다)  ·  unfiltered  조건 없이 표의 앞 행들(조건을 모르는 옛 워크플로 — 앱이 거절해야 한다)
"""

import argparse
import json
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

DEFAULT_PORT = 9790  # backend 8787 · 가짜 HR 9787 · 가짜 SMTP 9788 · 가짜 AI 9789 옆
MODES = ("normal", "approved", "down", "slow", "unfiltered")
DEFAULT_SLOW_SECONDS = 15.0
MAX_REQUEST_BYTES = 64 * 1024
LIFECYCLE = "Draft to Effective Lifecycle"

Row = dict[str, Any]


def _build_row(document: tuple[str, str, str, str], version: str, status: str, approved: str = "", effective: str = "", *, is_latest: bool = False) -> Row:
    """EDW 행 하나 — document는 (번호, 문서 id, 이름, 부서). 날짜는 표처럼 자정 Z로 적는다."""
    number, doc_id, title, department = document
    return {
        "DOC_DOCUMENT_NUMBER": number,
        "DOC_DOCUMENT_ID": doc_id,
        "DOC_DOCUMENT_NAME": title,
        "DOC_OWNING_DEPARTMENT": department,
        "DOC_VERSION": version,
        "DOC_DOCUMENT_STATUS": status,
        "DOC_LIFECYCLE": LIFECYCLE,
        "DOC_APPROVED_DATE_KST": f"{approved}T00:00:00.000Z" if approved else "",
        "DOC_EFFECTIVE_DATE_KST": f"{effective}T00:00:00.000Z" if effective else "",
        "DOC_OBSOLETE_DATE_KST": None,
        "DOC_WITHDRAWN_DATE_KST": None,
        "LATEST_VERSION__V": is_latest,
        "DOC_OWNER": "Synthetic Owner",  # 진짜 표에는 사람 이름 칸이 있다 — 앱이 받는 자리에서 버리는지 보려고 합성 이름을 넣는다
        "DOC_AUTHOR": "가상 작성자",
    }


TANK = ("SOP-IMP-0101", "910101", "합성 탱크 운전", "품질보증1팀")
CALIBRATION = ("SOP-QA-0044", "910044", "계측기 교정 관리", "품질보증1팀")
MEDIUM = ("SOP-PR-0031", "910031", "배지 조제", "생산1팀")
PH_METER = ("WI-QA-0203", "910203", "pH 측정기 사용", "품질보증1팀")
DEVIATION = ("SOP-QA-0012", "910012", "일탈 관리", "품질보증1팀")
CLEANING = ("SOP-QA-0052", "910052", "세척액 조제", "품질보증1팀")  # 이 앱에는 없는 문서 — 새 문서 화면에서 번호로 칸을 채워 보는 데 쓴다


def _build_rows(*, is_approved: bool) -> list[Row]:
    """표 전체 — 실제 표처럼 남은 초안(3.1)에도 앞 버전의 날짜가 적혀 있고, 최신 표시는 한 문서의 여러 행이 참이다."""
    return [
        _build_row(TANK, "3.0", "Superseded", "2023-05-08", "2023-05-15"),
        _build_row(TANK, "3.1", "Draft", "2023-05-08", "2023-05-15", is_latest=True),
        _build_row(TANK, "4.0", "Superseded" if is_approved else "Effective", "2025-02-20", "2025-03-02", is_latest=True),
        *([_build_row(TANK, "5.0", "Effective", "2026-12-23", "2027-01-04", is_latest=True)] if is_approved else []),
        _build_row(CALIBRATION, "3.0", "Effective", "2024-06-03", "2024-06-17", is_latest=True),
        _build_row(CALIBRATION, "4.0", "In Review", "2024-06-03", "2024-06-17", is_latest=True),
        _build_row(MEDIUM, "1.0", "Superseded", "2023-09-04", "2023-09-11"),
        _build_row(MEDIUM, "2.0", "Effective", "2026-12-03", "2026-12-10", is_latest=True),
        _build_row(PH_METER, "2.0", "Effective", "2026-11-20", "2026-11-27", is_latest=True),
        _build_row(DEVIATION, "3.0", "Effective", "2026-11-12", "2026-11-20", is_latest=True),
        _build_row(CLEANING, "1.0", "Effective", "2025-06-09", "2025-06-16", is_latest=True),
    ]


def read_filters(body: Row) -> list[Row]:
    """filters, 없으면 옛 칸 셋."""
    filters = body.get("filters")
    if isinstance(filters, list):
        return [item for item in filters if isinstance(item, dict)]
    if not body.get("filter_column"):
        return []
    return [{"column": body["filter_column"], "op": "eq" if body.get("filter_mode") == "exact" else "contains", "value": body.get("filter_value")}]


def build_answer(body: object, mode: str) -> Row | None:
    """요청 몸 → {query, rows}. 모르는 요청이면 None(400)."""
    if not isinstance(body, dict) or body.get("kind") != "table_preview":
        return None
    limit = body.get("limit") if isinstance(body.get("limit"), int) else 100
    filters = [] if mode == "unfiltered" else read_filters(body)
    rows = _build_rows(is_approved=mode == "approved")
    for item in filters:
        value = str(item.get("value"))
        rows = [row for row in rows if (row.get(item.get("column")) == value if item.get("op") == "eq" else value in str(row.get(item.get("column"))))]
    where = " AND ".join(f"[{item.get('column')}] = N'{item.get('value')}'" if item.get("op") == "eq" else f"[{item.get('column')}] LIKE N'%{item.get('value')}%'" for item in filters)
    return {"query": f"SELECT TOP {limit} * FROM [{body.get('schema')}].[{body.get('table')}]" + (f" WHERE {where}" if where else ""), "rows": rows[:limit]}


class FakeEquisHandler(BaseHTTPRequestHandler):
    server: "FakeEquisServer"

    def do_POST(self) -> None:  # 이름은 http.server가 부르는 꼴
        raw_length = (self.headers.get("Content-Length") or "0").strip()
        length = int(raw_length) if raw_length.isdigit() else MAX_REQUEST_BYTES + 1
        if length > MAX_REQUEST_BYTES:
            self._send(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"message": "request too large"})
            return
        try:
            body = json.loads(self.rfile.read(length) or b"null")
        except ValueError:
            body = None
        if self.path == "/_mode":
            self._handle_mode(body)
        else:
            self._handle_query(body)

    def _handle_mode(self, body: object) -> None:
        mode = body.get("mode") if isinstance(body, dict) else None
        if mode not in MODES:
            self._send(HTTPStatus.BAD_REQUEST, {"message": "unknown mode", "modes": list(MODES)})
            return
        self.server.mode = mode
        if isinstance(body.get("seconds"), int | float):
            self.server.slow_seconds = float(body["seconds"])
        self._send(HTTPStatus.OK, {"mode": mode, "seconds": self.server.slow_seconds})

    def _handle_query(self, body: object) -> None:
        mode = self.server.mode
        if mode == "down":
            self._send(HTTPStatus.SERVICE_UNAVAILABLE, {"message": "unavailable"})
            return
        if mode == "slow":
            time.sleep(self.server.slow_seconds)
        answer = build_answer(body, mode)
        if answer is None:
            self._send(HTTPStatus.BAD_REQUEST, {"message": "unknown kind"})
            return
        self._send(HTTPStatus.OK, answer)

    def _send(self, status: HTTPStatus, payload: Row) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except OSError:
            pass  # slow 장면 — 기다리던 쪽이 제 기한에 끊었다


class FakeEquisServer(ThreadingHTTPServer):
    daemon_threads = True  # 늦는 장면의 스레드가 내릴 때 붙잡지 않게

    def __init__(self, address: tuple[str, int], mode: str) -> None:
        super().__init__(address, FakeEquisHandler)
        self.mode = mode
        self.slow_seconds = DEFAULT_SLOW_SECONDS


def build_server(port: int, mode: str = "normal") -> FakeEquisServer:
    """127.0.0.1:port에 가짜 EQUIS — port 0이면 빈 포트(시험). serve_forever는 부르는 쪽이."""
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode!r}; choose one of {', '.join(MODES)}")
    return FakeEquisServer(("127.0.0.1", port), mode)


def main() -> None:
    parser = argparse.ArgumentParser(description="Fake n8n query webhook for local EQUIS lookup tests (synthetic data).")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--mode", choices=MODES, default="normal")
    args = parser.parse_args()
    server = build_server(args.port, args.mode)
    print(f"fake EQUIS webhook on http://127.0.0.1:{server.server_port}/webhook/query (mode {args.mode}; POST /_mode to change)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
