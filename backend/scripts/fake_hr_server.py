r"""가짜 HR 웹훅(n8n 흉내) — 로컬에서 HR 동기화를 처음부터 끝까지 돌려 본다. 합성 자료만, 서버에서 돌리지 않는다. 표준 라이브러리만.

backend/ 에서 띄운다(127.0.0.1만 듣는다):
    bash:        .venv/bin/python -m scripts.fake_hr_server --port 9787
    PowerShell:  .venv\Scripts\python -m scripts.fake_hr_server --port 9787
backend를 이쪽으로(관리 화면 HR 동기화의 미리 보기 · 지금 맞추기 — dev 모드도 된다):
    bash:        N8N_HR_URL=http://127.0.0.1:9787/webhook/hr N8N_HR_TOKEN=fake-hr-token .venv/bin/uvicorn app.main:app --reload --port 8787
    PowerShell:  $env:N8N_HR_URL="http://127.0.0.1:9787/webhook/hr"; $env:N8N_HR_TOKEN="fake-hr-token"; .venv\Scripts\uvicorn app.main:app --reload --port 8787
밤 · 로그인 자동 맞추기까지 보려면 HR_SYNC_ENABLED=true를 더한다(로그인 맞추기는 keycloak 모드에서만 돈다).

계약은 사내 웹훅과 같다: 아무 경로에 POST JSON, 헤더 X-API-Key가 FAKE_HR_TOKEN(기본 fake-hr-token)이 아니면 401, 응답 {count, rows}.
  {"kind": "employees", "status": "all"} → 직원 전부(떠난 사람 포함) · {"kind": "employees", "loginId": "<id>"} → 그 사람(똑같은 id만)
  {"kind": "departments"} → 부서 전부 · 그 밖의 kind → 400
장면(--scenario 또는 env FAKE_HR_SCENARIO) — 지키는 문을 하나씩 걸어 본다(한 사람 물음은 늘 normal 자료로 답한다):
  normal          부서 넷 · 직원 여덟(hr.hotel은 떠난 사람)
  empty           두 목록 다 빈 피드 → employees_empty
  count-mismatch  count가 행 수보다 하나 많다 → employees_count_mismatch
  mass-leave      직원이 둘만 온다 → 상한(HR_SYNC_DELETE_CAP_PCT, 기본 20%)에 걸린다(먼저 normal로 한 번 맞춘 뒤)
"""

import argparse
import json
import os
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

DEFAULT_PORT = 9787  # backend 8787 옆 — sop-archivist의 가짜 서버(9999 · 9998)와 겹치지 않게
DEFAULT_TOKEN = "fake-hr-token"  # 가짜 키 — 진짜 키가 아니다
SCENARIOS = ("normal", "empty", "count-mismatch", "mass-leave")
MAX_REQUEST_BYTES = 64 * 1024  # 요청 몸 상한 — 웹훅 요청은 kind · loginId뿐이다

# 합성 조직 — FAKE-HQ 아래 FAKE-QA · FAKE-PRD, FAKE-QA 아래 FAKE-LAB(level은 깊이)
FAKE_DEPARTMENTS: list[dict[str, Any]] = [
    {"deptCode": "FAKE-HQ", "name": "Synthetic Headquarters", "nameKo": "가상 본부", "parentDeptCode": None, "level": 1},
    {"deptCode": "FAKE-QA", "name": "Synthetic Quality Team", "nameKo": "가상 품질팀", "parentDeptCode": "FAKE-HQ", "level": 2},
    {"deptCode": "FAKE-PRD", "name": "Synthetic Production Team", "nameKo": "가상 생산팀", "parentDeptCode": "FAKE-HQ", "level": 2},
    {"deptCode": "FAKE-LAB", "name": "Synthetic Lab Unit", "nameKo": "가상 시험파트", "parentDeptCode": "FAKE-QA", "level": 3},
]
_DEPARTMENT_NAMES = {row["deptCode"]: (row["name"], row["nameKo"]) for row in FAKE_DEPARTMENTS}
# (loginId, 영어 이름, 한국어 이름, 부서, status) — dev 사용자(dev.admin · qa.lead · qa.member · prod.member)와 겹치지 않는 hr.*
_FAKE_PEOPLE = [
    ("hr.alpha", "Fake Alpha", "가상 알파", "FAKE-HQ", "active"),
    ("hr.bravo", "Fake Bravo", "가상 브라보", "FAKE-QA", "active"),
    ("hr.charlie", "Fake Charlie", "가상 찰리", "FAKE-QA", "active"),
    ("hr.delta", "Fake Delta", "가상 델타", "FAKE-LAB", "active"),
    ("hr.echo", "Fake Echo", "가상 에코", "FAKE-LAB", "active"),
    ("hr.foxtrot", "Fake Foxtrot", "가상 폭스트롯", "FAKE-PRD", "active"),
    ("hr.golf", "Fake Golf", "가상 골프", "FAKE-PRD", "active"),
    ("hr.hotel", "Fake Hotel", "가상 호텔", "FAKE-PRD", "inactive"),
]
FAKE_EMPLOYEES: list[dict[str, Any]] = [
    {
        "loginId": login_id,
        "status": status,
        "name": name,
        "nameKo": name_ko,
        "deptCode": dept_code,
        "department": _DEPARTMENT_NAMES[dept_code][0],
        "departmentKo": _DEPARTMENT_NAMES[dept_code][1],
    }
    for login_id, name, name_ko, dept_code, status in _FAKE_PEOPLE
]
MASS_LEAVE_KEEP = 2  # mass-leave 장면에 남는 직원 수 — 재직 일곱 가운데 다섯이 빠져 20% 상한을 넘는다


def build_list_answer(rows: list[dict[str, Any]], scenario: str, *, is_employees: bool) -> dict[str, Any]:
    """목록 응답 — 장면에 따라 비우거나 · count를 틀리거나 · 직원을 줄인다."""
    if scenario == "empty":
        rows = []
    elif scenario == "mass-leave" and is_employees:
        rows = rows[:MASS_LEAVE_KEEP]
    count = len(rows) + 1 if scenario == "count-mismatch" else len(rows)
    return {"count": count, "rows": rows}


def build_answer(body: object, scenario: str) -> dict[str, Any] | None:
    """요청 몸 → 응답 몸. 모르는 요청이면 None(400)."""
    if not isinstance(body, dict):
        return None
    kind = body.get("kind")
    if kind == "departments":
        return build_list_answer(FAKE_DEPARTMENTS, scenario, is_employees=False)
    if kind != "employees":
        return None
    login_id = body.get("loginId")
    if login_id is not None:
        rows = [row for row in FAKE_EMPLOYEES if row["loginId"] == login_id]
        return {"count": len(rows), "rows": rows}
    return build_list_answer(FAKE_EMPLOYEES, scenario, is_employees=True)


def make_handler(token: str, scenario: str) -> type[BaseHTTPRequestHandler]:
    class FakeHrHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # 이름은 http.server가 부르는 꼴
            if self.headers.get("X-API-Key") != token:
                self._send(HTTPStatus.UNAUTHORIZED, {"error": "bad api key"})
                return
            raw_length = (self.headers.get("Content-Length") or "0").strip()
            length = int(raw_length) if raw_length.isdigit() else MAX_REQUEST_BYTES + 1
            if length > MAX_REQUEST_BYTES:
                self._send(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "request too large"})
                return
            try:
                body = json.loads(self.rfile.read(length) or b"null")
            except ValueError:
                body = None
            answer = build_answer(body, scenario)
            if answer is None:
                self._send(HTTPStatus.BAD_REQUEST, {"error": "unknown kind"})
                return
            self._send(HTTPStatus.OK, answer)

        def _send(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
            data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    return FakeHrHandler


def build_server(port: int, token: str = DEFAULT_TOKEN, scenario: str = "normal") -> ThreadingHTTPServer:
    """127.0.0.1:port에 가짜 HR — port 0이면 빈 포트(시험). serve_forever는 부르는 쪽이."""
    if scenario not in SCENARIOS:
        raise ValueError(f"unknown scenario {scenario!r}; choose one of {', '.join(SCENARIOS)}")
    return ThreadingHTTPServer(("127.0.0.1", port), make_handler(token, scenario))


def main() -> None:
    parser = argparse.ArgumentParser(description="Fake n8n HR webhook for local HR sync tests (synthetic data).")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--scenario", choices=SCENARIOS, default=os.environ.get("FAKE_HR_SCENARIO", "normal"))
    args = parser.parse_args()
    token = os.environ.get("FAKE_HR_TOKEN", DEFAULT_TOKEN)
    server = build_server(args.port, token, args.scenario)
    print(f"fake HR webhook on http://127.0.0.1:{args.port}/webhook/hr (scenario {args.scenario})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
