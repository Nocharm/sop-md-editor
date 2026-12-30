# CLAUDE.md

## Project

**Markdown**(저장소 · compose 이름은 `sop-md-editor`, 화면에 보이는 이름만 Markdown — 설계 §15 S42) — 회사의 SOP · WI를 Word 대신 마크다운으로 쓰는 브라우저 편집기(FastAPI + Next.js, 사내 서버에 docker compose로 배포 예정). 원문은 언어마다 마크다운 한 벌, 화면은 원문 + 미리보기, 낼 것은 PDF 하나(영어 세트 → 한국어 세트, EQUIS에 올림).

- **설계 [`docs/specs/2026-12-21-sop-md-editor-design.md`](docs/specs/2026-12-21-sop-md-editor-design.md)** — 결정 U1~U16, 단계마다의 결정 D1~D85는 §9~§14. 윈도우 앱은 `docs/specs/2026-12-22-desktop-app-design.md`(W), 시범 준비(HR 동기화 · 백업)는 `docs/specs/2026-12-22-pilot-prep-design.md`(S), 화면 모양은 `docs/specs/2026-12-21-visual-redesign-design.md`(V). 두 쪽이 함께 보는 API 계약은 `docs/architecture/`, 지금까지 한 일과 까닭은 `PROGRESS.md`.
- **상태(2026-12-27)**: 설계의 여섯 단계 · 시범 준비 · 윈도우 앱이 모두 `main`에 있다. 원격은 GitHub 공개 저장소(`origin`)이고 서버 배포 전이다. 화면 피드백 세 묶음과 화면 말투 정리(설계 §15, S34) · 앱 안 매뉴얼(S35) · 튜토리얼(S36)도 끝났다. 남은 것은 회사에서 할 확인 — 서버 `.env`와 첫 배포(차례는 `docs/deploy/first-deploy.html`, 칸 설명은 `docs/deploy/setup-once.md`), EQUIS 조회 켜기(같은 문서 A11), 첫 HR 동기화, 실문서 열 개 들여오기(설계 §13.1), AI 켜기(설계 §14.1), 윈도우 PC(`desktop/README.md`).
- **참고 저장소 `~/Documents/sop-archivist`는 읽기만 — 고치지 않는다 (사용자 결정 2026-12-21).** 서버 제약 · 인증 · 배포 틀을 거기서 가져왔다. 코드를 옮겨 올 때는 복사해 이 저장소에서 고치고, 파일 머리 주석에 출처(경로 · 날짜)를 적는다.

## 원칙 (설계에서)

- **마크다운이 원본 (U1).** 미리보기 · 검사 · PDF는 원문에서 계산한다. 블록 표지 `{#b-xxxx}`는 원문 안에 있고, 원문 밖에 구조를 따로 들고 있지 않다.
- **방언 해석과 판정은 서버 한 곳** — 미리보기 HTML · 검사 · PDF가 같은 파서를 쓴다(설계 §6.3). 화면은 서버가 보낸 결과를 그리고 사본 규칙을 두지 않는다.
- **낼 것은 PDF뿐 (U12).** Word로 내보내지 않는다. Word는 기존 문서를 개정할 때 한 번 들여온다(U15).
- **템플릿은 검사 규칙**(막음 · 경고)이지 잠긴 틀이 아니다. 인쇄 꼴은 문서 종류마다 Typst 파일 하나.
- **정하는 것은 사람.** AI는 사내 모델로만(외부 모델 · MCP 금지), 번역 의심 표시와 초안만. AI 초안 표시가 남으면 판을 얼리지 못한다.
- **밸리데이션 대상이 아니다 (U14).** 현행본은 EQUIS. 앱 안 발행본에는 "참고용 — 현행본은 EQUIS".

## Commands

로컬 포트는 frontend **3787** · backend **8787**(맥은 3000 · 8000을 db-viewer가, 3777 · 8777을 sop-archivist가 쓴다). PowerShell은 README에 있다.

```bash
# backend/ — 배포 런타임과 같은 Python 3.11 venv
/opt/homebrew/bin/python3.11 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q -n auto      # 약 100초. 작업자마다 DB 파일이 따로다 — 한 파일만 볼 때는 -n 없이
.venv/bin/ruff check app tests
.venv/bin/uvicorn app.main:app --reload --port 8787
.venv/bin/alembic revision --autogenerate --rev-id "<다음 번호>" -m "<설명>"   # 생성물을 직접 검토
# frontend/
npm install && npm run dev                  # :3787, /api는 BACKEND_URL(기본 :8787)로 프록시
npm run lint && npx tsc --noEmit -p tsconfig.json && npx vitest run
npm run build                               # 경고 0
node frontend/scripts/pw-smoke.mjs          # 서른두 단계 스모크 — 새 DB의 backend와 가짜 서버 셋이 떠 있어야 한다(frontend/scripts/README.md)
# desktop/ — 윈도우 앱(Electron 45). 창을 띄우는 start는 메인 세션만
npm install && npx vitest run && npm run typecheck && npm run build
npm start                                   # 서버 주소는 env SMDE_SERVER_URL, 없으면 처음 화면이 묻는다
```

커밋 전에 고친 폴더의 검사를 한 번 돌린다. backend 시험과 frontend 셋은 서로 기대지 않으니 나란히 돌린다.

## 일 크기에 맞는 절차

플러그인 스킬(superpowers 등)이 시키는 기본 절차보다 아래가 먼저다(sop-archivist에서 사용자가 정한 것, 2026-11-17).

- **작은 수정은 메인 세션이 직접** — 한 화면 · 한 모듈 안의 수정은 계획 문서 · 하위 에이전트 없이. 설계 → 계획 → 하위 에이전트는 자료 구조 · API 계약 · 권한 · Alembic을 건드리거나 여러 모듈에 걸친 일에만.
- **검토는 브랜치 끝에 한 번** — 작업마다 따로 검토를 띄우지 않는다.
- **브랜치는 한 문장으로 말할 수 있는 일 하나.** 끼어든 다른 일은 따로 뺀다. 시험 · 문서를 뺀 diff가 약 1,000줄 · 파일 15개를 넘으면 둘로 나뉘는지 본다.
- **하위 에이전트** — model을 늘 적는다(옮기기 · 찾기 · 기계적 고치기 · 시험 돌리기는 `sonnet`, 설계 판단이나 여러 파일의 뜻을 맞추는 일만 `opus`), 병렬은 2~3개까지. 서버 · 브라우저는 띄우지 않는다 — 고친 파일의 단위 시험과 lint · tsc까지. 화면 확인은 메인 세션이 끝에 한 번.

## 체크리스트 — 같이 움직여야 하는 곳

- **새 env — 3곳:** backend `app/settings.py` · `.env.example` · `docker-compose.yml` backend `environment:`(`rules/backend/config.md`).
- **방언 문법을 바꾸면** 서버 파서 · 원문 자리(`app/dialect/positions.py`) · 검사 · Typst 변환 · 편집기 넣기 도움 · 설계 §6.2 표를 같은 커밋에서.
- **API 꼴 · 거절 코드를 바꾸면** `docs/architecture/`의 그 계약과 화면을 같은 커밋에서.
- **화면 · 동작 · 라벨을 바꾸면** 매뉴얼 글(`frontend/public/manual/user-manual.md`)의 그 절도 같은 커밋에서 — 라벨은 시험이 대조하지만 동작은 사람이 다시 읽는다.

## 서버에서만 깨지는 것

포트 · 이미지 태그 · 파이프라인 · 백업처럼 배포 파일에 걸리는 제약은 `.claude/rules/deploy.md`에 있다(그 파일들을 읽으면 실린다). 코드를 짤 때 걸리는 것은:

- **서버는 평문 HTTP 원격 IP** — `crypto.randomUUID` · `crypto.subtle` · Clipboard가 없다. 폴백 함수를 쓰고, 검증은 localhost가 아닌 LAN IP로.
- **서버 빌드는 PyPI · npm만 받는다**(apt 없음, 다른 다운로드 없음) — 글꼴은 저장소에 둔다. 새 backend 의존성은 Python 3.11 linux x86_64 휠이 있는지 먼저 본다.
- 배포 런타임은 Python 3.11(ruff `target-version = "py311"`), 단일 워커, 기동 때 Alembic `upgrade head`. 모델을 바꾸면 리비전이 있어야 한다. 운영 자료를 지우거나 바꾸는 리비전은 사용자 승인.
- 운영은 `AUTH_MODE=keycloak`. dev 모드는 헤더 `X-Dev-User`를 믿으므로 로컬 · 개발 스택만.
- **저장소에 넣지 않는 것**: 실서버 IP · 사내 호스트명(`<server-ip>` 같은 자리 표시), 시크릿 · `.env`.
- **이 맥에는 실문서 · 사내 AI 모델이 없다** — 시험은 합성 자료로. 실문서 · 사내 모델에서만 판단되는 것은 사용자가 회사에서 볼 항목으로 적는다.

## 규칙이 실리는 곳

- 폴더 규칙은 `backend/CLAUDE.md` · `frontend/CLAUDE.md` · `desktop/CLAUDE.md`, 모듈 · 화면마다의 규칙은 `.claude/rules/`(머리의 `paths`에 맞는 파일을 읽을 때 실린다). 이 폴더 밖에서 연 세션이면 저절로 실리지 않으니, 고칠 곳의 것을 먼저 읽는다.
- 규칙 파일에는 코드만 봐서는 모를 것만 적는다. 폴더 CLAUDE.md는 200줄 안에 두고, 한 모듈에만 걸리는 것은 그 규칙 파일로 — `backend/tests/test_instructions.py`가 크기와 `paths`를 본다.
- 교훈은 생기면 `docs/lessons/`에. 그전에는 sop-archivist `docs/lessons/`를 읽는다 — 화면이나 브라우저 검증을 건드리기 전에 `react-ts-patterns.md` · `browser-verification.md` · `ui-review.md`.

@rules/guidelines.md
@rules/common/conventions.md
@rules/common/git.md
@rules/common/documentation.md
