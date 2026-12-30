# Markdown

저장소와 서버의 이름은 `sop-md-editor`다.

회사의 SOP · WI를 **Word 대신 마크다운으로** 쓰는 브라우저 편집기.

- **왜**: 나중에 AI가 SOP 초안을 쓰고, 문서에서 배우고, 문서를 조각 내 읽으려면 원본이 구조를 가진 글이어야 한다. Word로 쓰는 지금 방식에서는 구조가 서식 안에 숨는다.
- **누가**: SOP · WI 작성자, 유관 부서 검토자, 번역 담당. 한 부서 시범으로 시작해 회사 전체로.
- **무엇을 내나**: PDF 하나(영어 세트 → 한국어 세트). 공식 승인 · 배포는 EQUIS가 한다 — 이 앱은 작성 · 검토 도구다.

## 상태

설계의 여섯 단계(한 언어 · 두 언어 · 검토 · 흐름도 · Word 들여오기 · AI)와 시범 준비(HR 동기화 · 백업) · 윈도우 앱, 화면 피드백 세 묶음이 로컬에서 끝났다(2026-12-24). 서버 배포 전이다 — 첫 배포는 [`docs/deploy/setup-once.md`](docs/deploy/setup-once.md). 단계마다의 결정은 설계 §9~§15에 있다.

## 문서

- 설계: [`docs/specs/2026-12-21-sop-md-editor-design.md`](docs/specs/2026-12-21-sop-md-editor-design.md) — 결정 U1~U16, 방언, 화면, 두 언어, 검토, PDF, 만드는 차례
- 계획: 새 단계를 시작하면 `docs/plans/`에 하나씩 — 끝나면 결정을 설계로 옮기고 지운다
- 진행: [`PROGRESS.md`](PROGRESS.md) · 버전마다 바뀐 것: [`backend/CHANGELOG.md`](backend/CHANGELOG.md)(관리 화면의 버전 기록이 읽는다)
- 작업 규칙: [`CLAUDE.md`](CLAUDE.md) · `rules/`(공통) · `.claude/rules/`(모듈 · 화면마다 — 그 파일을 읽을 때 실린다)

## 폴더

```
backend/    FastAPI · SQLAlchemy(async) · Alembic · 방언 파서 · Typst PDF
frontend/   Next.js · React · Tailwind · CodeMirror 6
desktop/    윈도우 앱(Electron 45) — 서버를 여는 설치 프로그램 · 로그인 한 번 · 서명 확인 업데이트([`desktop/README.md`](desktop/README.md))
nginx/      앞단 프록시(/api → backend, 나머지 → frontend)
ci/         배포 스크립트 · 가드 시험(사내 GitLab 파이프라인이 부른다)
docs/       설계 · 계획 · 배포 · 교훈
rules/      코드 · git · 문서 규칙(공통)
.claude/    모듈 · 화면마다의 작업 규칙(`rules/`)
```

## 설치 · 실행

backend(Python 3.11, `backend/`에서):

```bash
/opt/homebrew/bin/python3.11 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/uvicorn app.main:app --reload --port 8787   # http://localhost:8787/api/health
```

```powershell
py -3.11 -m venv .venv; .venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
.venv\Scripts\uvicorn app.main:app --reload --port 8787
```

설정은 `.env.example`을 `.env`로 복사해 고친다(기본은 sqlite 파일이라 없어도 뜬다). 

HR 동기화(관리자 API `/api/admin/hr-sync` — 직원 · 부서를 사내 n8n 웹훅에서 맞춘다)를 로컬에서 보려면 가짜 웹훅을 띄우고 backend를 그쪽으로 둔다: `.venv/bin/python -m scripts.fake_hr_server --port 9787`(PowerShell `.venv\Scripts\python -m scripts.fake_hr_server --port 9787`) + backend env `N8N_HR_URL=http://127.0.0.1:9787/webhook/hr` · `N8N_HR_TOKEN=fake-hr-token`. 장면 · 실행법은 [`backend/scripts/fake_hr_server.py`](backend/scripts/fake_hr_server.py) 머리.

EQUIS 문서 조회(문서 번호로 버전 · 상태 · 날짜를 읽는다, API `/api/equis/lookup`)를 로컬에서 보려면 가짜 웹훅을 띄운다: `.venv/bin/python -m scripts.fake_equis_server --port 9790`(PowerShell `.venv\Scripts\python -m scripts.fake_equis_server --port 9790`) + backend env `N8N_QUERY_URL=http://127.0.0.1:9790/webhook/query` · `EQUIS_EDW_TABLE=fake.EQUIS_DOCUMENT`. 장면 · 실행법은 [`backend/scripts/fake_equis_server.py`](backend/scripts/fake_equis_server.py) 머리, 서버에서 켜는 법은 [`docs/deploy/setup-once.md`](docs/deploy/setup-once.md) A11.

AI(번역 초안 · 번역 확인, 관리자 API `/api/admin/ai`)를 로컬에서 보려면 가짜 AI를 띄운다: `.venv/bin/python -m scripts.fake_ai_server --port 9789`(PowerShell `.venv\Scripts\python -m scripts.fake_ai_server --port 9789`) + backend env `AI_ENABLED=true` · `AI_BASE_URL=http://127.0.0.1:9789/v1` · `AI_MODEL=fake`. 장면 · 실행법은 [`backend/scripts/fake_ai_server.py`](backend/scripts/fake_ai_server.py) 머리, 서버에서 켜는 법은 [`docs/deploy/setup-once.md`](docs/deploy/setup-once.md) A9.

frontend(Node, `frontend/`에서):

```bash
npm install && npm run dev   # http://localhost:3787, /api는 backend(:8787)로 프록시
npm run lint && npx tsc --noEmit -p tsconfig.json && npx vitest run && npm run build
```

```powershell
npm install; npm run dev
npm run lint; npx tsc --noEmit -p tsconfig.json; npx vitest run; npm run build
```

**윈도우 PC에서 1분 확인** — 그림 검사 · PDF · Word 읽기는 파이썬 자식 프로세스가 하고, 그 일만 윈도우의 길이 따로다(`backend/app/child_process.py`). 맥에서는 흉내로만 돌려 봤으니 윈도우에서 처음 띄울 때 한 번 본다. 먼저 `backend\`에서 창 없이:

```powershell
.venv\Scripts\python -m pytest -q tests\test_windows.py tests\test_child_process.py      # 기동 · 그림 검사 · PDF · Word 읽기를 자식까지 — 모두 passed(건너뜀은 괜찮다)
.venv\Scripts\python -m scripts.make_import_samples --out ..\.dev\smoke\import-samples   # 올려 볼 합성 Word와 그 출력물 PDF
```

그다음 backend · frontend를 띄우고 — 화면은 처음에 영어다, 왼쪽 아래 톱니(설정)에서 화면 언어를 한국어로 바꾼다. ① `새 문서` → `빈 문서`으로 만든 문서에 `그림`으로 PNG 하나를 넣는다: 미리보기에 보인다. ② `PDF 다운로드 (DRAFT)`: 받은 파일에 그 그림이 찍혀 있다. ③ `새 문서` → `Word 가져오기` → `SYNTHETIC_SOP-IMP-0101_tank-operation.docx` → `파일 읽기`: 언어 구성이 "두 세트: 국문 다음 영문"이다. 안 되면 앞의 시험이 찍은 실패 글을 가져온다 — 화면의 문구보다 까닭이 자세하다.

브라우저 스모크(서른두 단계 — 한 언어 한 바퀴 · 두 언어 · 관리의 백업 · 직원 동기화 · 검토 · 흐름도 · Word 들여오기 · AI · 튜토리얼): `node frontend/scripts/pw-smoke.mjs` — 새 sqlite DB의 backend(`APP_BACKUP_DIR` · `N8N_HR_URL` · `N8N_HR_TOKEN`은 12 · 13단계, `SMTP_*` · `MAIL_*` · `APP_PUBLIC_URL`은 14~17단계에 필요 — 18~26단계는 따로 필요한 것이 없다, 27~30단계는 `AI_ENABLED=true AI_BASE_URL=http://127.0.0.1:9789/v1 AI_MODEL=fake`)와 가짜 HR · 가짜 SMTP · 가짜 AI 서버(:9789), frontend를 띄운 뒤. 전제 · 실행법(bash · PowerShell)은 [`frontend/scripts/README.md`](frontend/scripts/README.md).

## 배포

사내 서버에 docker compose(프로젝트 `sop-md-editor`: proxy · frontend · backend · db)로 올린다. 배포는 사내 GitLab 파이프라인이 `ci/deploy.sh <prod|dev> <배포 폴더>`로 한다 — 서버에서 직접 compose를 치지 않는다. 처음 한 번의 준비(`.env`, Keycloak 클라이언트 `sop-md-editor-frontend`, 러너)는 [`docs/deploy/first-deploy.html`](docs/deploy/first-deploy.html)을 받아 브라우저로 열고 차례대로 한다 — 칸마다의 자세한 설명은 [`docs/deploy/setup-once.md`](docs/deploy/setup-once.md).

```bash
bash ci/test-deploy.sh   # 배포 스크립트 가드 시험(docker 없이 DRY_RUN)
```
