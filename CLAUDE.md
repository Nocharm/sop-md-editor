# CLAUDE.md

## Project

**SOP 마크다운 편집기(가칭 sop-md-editor)** — 회사의 SOP · WI를 Word 대신 마크다운으로 쓰는 브라우저 편집기(FastAPI + Next.js, 사내 서버에 docker compose로 배포 예정). 원문은 언어마다 마크다운 한 벌, 화면은 원문 + 미리보기(B), 낼 것은 PDF 하나(영어 세트 → 한국어 세트, EQUIS에 올림). **설계: [`docs/specs/2026-12-21-sop-md-editor-design.md`](docs/specs/2026-12-21-sop-md-editor-design.md)**(결정 U1~U16), 계획은 `docs/plans/`(단계마다 하나), 진행은 `PROGRESS.md`.

> 상태: 1단계(한 언어로 끝까지) · 2단계(두 언어 — 둘째 언어 더하기 · 짝 검사 · 같은 자리 전환 · 짝 보기 · PDF 한 파일 두 세트, 결정 D23~D30은 설계 §10) · 윈도우 앱(B안 — 서버를 여는 설치 프로그램 · 로그인 한 번 · 서명 확인 업데이트, 설계 `docs/specs/2026-12-22-desktop-app-design.md`)이 로컬 main에(2026-12-22), 원격 없음. 시범 준비 1(HR 동기화 · 일간 백업 — 설계 `docs/specs/2026-12-22-pilot-prep-design.md`)과 3단계 검토(차수 · 의견 · 고침 제안 받기 · 검토 메일, 결정 D31~D41은 설계 §11 · API 계약 `docs/architecture/review-api.md`)도 끝. 4단계 흐름도(서버가 그리는 한 SVG · 그리기 창 · 두 언어 짝 고침 · 판 비교 표시 · 상자 글 검토, 결정 D42~D51은 설계 §12 · API 계약 `docs/architecture/flowchart-api.md`)도 끝. 6단계 AI(번역 초안 · 번역 확인 · 관리 AI 탭, 결정 D71~D85는 설계 §14 · API 계약 `docs/architecture/ai-api.md`)도 끝. 5단계 Word 들여오기(두 언어 가르기 · 짝짓기 · 원래 Word 칸 · 대조 끝 · 다시 들여오기, 결정 D52~D70은 설계 §13 · API 계약 `docs/architecture/word-import-api.md`)도 끝 — 설계의 여섯 단계가 모두 로컬 main에 있다(2026-12-23). 다음은 회사에서 할 확인: 서버 `.env` · 첫 배포(`docs/deploy/setup-once.md`), 첫 HR 동기화, 실문서 열 개 들여오기(설계 §13.1), AI 켜기(설계 §14.1), 윈도우 PC(`desktop/README.md`).
> **참고 저장소 `~/Documents/sop-archivist`는 읽기만 — 고치지 않는다 (사용자 결정 2026-12-21).** 서버 제약 · 인증 · 배포 틀 · 규칙을 거기서 가져왔다. 코드를 옮겨 올 때는 복사해 이 저장소에서 고치고, 파일 머리 주석에 출처(경로 · 날짜)를 적는다.

## 원칙 (설계에서)

- **마크다운이 원본 (U1).** 미리보기 · 검사 · PDF는 원문에서 계산한다. 블록 표지 `{#b-xxxx}`는 원문 안에 있고, 원문 밖에 구조를 따로 들고 있지 않다.
- **방언 해석과 판정은 서버 한 곳** — 미리보기 HTML · 검사 · PDF가 같은 파서를 쓴다(설계 §6.3). 화면은 서버가 보낸 결과를 그리고 사본 규칙을 두지 않는다.
- **낼 것은 PDF뿐 (U12).** Word로 내보내지 않는다. Word는 기존 문서를 개정할 때 한 번 들여온다(U15, 5단계).
- **템플릿은 검사 규칙**(막음 · 경고)이지 잠긴 틀이 아니다. 인쇄 꼴은 문서 종류마다 Typst 파일 하나.
- **정하는 것은 사람.** AI는 사내 모델로만(외부 모델 · MCP 금지), 번역 의심 표시와 초안만. AI 초안 표시가 남으면 판을 얼리지 못한다(6단계).
- **밸리데이션 대상이 아니다 (U14).** 현행본은 EQUIS. 앱 안 발행본에는 "참고용 — 현행본은 EQUIS".

## Commands

틀은 sop-archivist와 같다 — backend `.venv`(Python 3.11) · pytest · ruff, frontend npm · lint · tsc · vitest. 로컬 포트는 frontend **3787** · backend **8787**(맥은 3000 · 8000을 db-viewer가, 3777 · 8777을 sop-archivist가 쓴다).

```bash
# backend/ — 배포 런타임과 같은 Python 3.11 venv
/opt/homebrew/bin/python3.11 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q -n auto      # 작업자마다 DB 파일이 따로. 한 파일만 볼 때는 -n 없이
.venv/bin/ruff check app tests
.venv/bin/uvicorn app.main:app --reload --port 8787
.venv/bin/alembic revision --autogenerate --rev-id "<다음 번호>" -m "<설명>"   # 생성물을 직접 검토
# frontend/
npm install && npm run dev                  # :3787, /api는 BACKEND_URL(기본 :8787)로 프록시
npm run build                               # 경고 0이어야 한다
npm run lint && npx tsc --noEmit -p tsconfig.json && npx vitest run   # 커밋 전 필수
node frontend/scripts/pw-smoke.mjs           # 서른 단계 스모크(새 sqlite DB의 backend :8787 + 가짜 HR 서버 :9787 + 가짜 SMTP 서버 :9788 + 가짜 AI 서버 :9789 + frontend :3787 필요 — 전제 env(`APP_BACKUP_DIR` · `N8N_HR_URL` · `N8N_HR_TOKEN` · `SMTP_HOST` · `SMTP_PORT` · `MAIL_FROM` · `MAIL_DOMAIN` · `APP_PUBLIC_URL`)와 실행법은 frontend/scripts/README.md, 14~17단계가 3단계 검토, 18~22단계가 4단계 흐름도, 23~26단계가 5단계 Word 들여오기(합성 Word를 `backend/scripts/make_import_samples.py`가 스모크 앞에서 만든다 — `SMOKE_PYTHON`), 27~30단계가 6단계 AI — backend에 `AI_ENABLED` · `AI_BASE_URL` · `AI_MODEL`)
# desktop/ — 윈도우 앱(Electron 45). 창을 띄우는 start는 메인 세션만
npm install                                 # Electron 실행 파일은 첫 실행 때 받는다
npx vitest run && npm run typecheck && npm run build   # 커밋 전 필수(typecheck = src + test)
npm start                                   # build 뒤 electron . — 서버 주소는 env SMDE_SERVER_URL, 없으면 처음 화면이 묻는다
```

## 일 크기에 맞는 절차

플러그인 스킬(superpowers 등)이 시키는 기본 절차보다 아래가 먼저다(sop-archivist에서 사용자가 정한 것, 2026-11-17).

- **작은 수정은 메인 세션이 직접** — 한 화면 · 한 모듈 안의 수정은 계획 문서 · 하위 에이전트 없이. 설계 → 계획 → 하위 에이전트는 자료 구조 · API 계약 · 권한 · Alembic을 건드리거나 여러 모듈에 걸친 일에만.
- **검토는 브랜치 끝에 한 번** — 작업마다 따로 검토를 띄우지 않는다.
- **브랜치는 한 문장으로 말할 수 있는 일 하나.** 끼어든 다른 일은 따로 뺀다. 시험 · 문서를 뺀 diff가 약 1,000줄 · 파일 15개를 넘으면 둘로 나뉘는지 본다.
- **하위 에이전트는 서버 · 브라우저를 띄우지 않는다** — 고친 파일의 단위 시험과 lint · tsc까지. 화면 확인은 메인 세션이 끝에 한 번.
- **하위 에이전트는 model을 늘 적는다** — 옮기기 · 찾기 · 기계적 고치기 · 시험 돌리기는 `sonnet`, 설계 판단이나 여러 파일의 뜻을 맞추는 일만 `opus`. 병렬은 2~3개까지.

## 체크리스트 — 같이 움직여야 하는 곳

- **새 env — 3곳:** backend `app/settings.py` · `.env.example` · `docker-compose.yml` backend `environment:`(`VAR: ${VAR:-}`). backend에 `env_file`이 없어 compose에 빠지면 서버에서만 조용히 기본값이다. 시크릿 값은 어디에도 쓰지 않는다.
- **방언 문법을 바꾸면** 서버 파서 · 원문 자리(`app/dialect/positions.py`) · 검사 · Typst 변환 · 편집기 넣기 도움 · 설계 §6.2 표를 같은 커밋에서.
- **화면 · 동작 · 라벨을 바꾸면** 사용 설명서(생기면)도 같은 커밋에서.

## Operations / Deployment

서버는 sop-archivist와 같은 사내 서버다. 아래를 어기면 로컬은 초록인데 서버에서 깨진다(출처: sop-archivist 루트 CLAUDE.md).

| 제약 | 반영 |
|---|---|
| 배포는 사내 GitLab 파이프라인만 | 서버에서 직접 compose 하지 않는다. 사내 GitLab push · 배포는 사용자가 PC에서 한다. `.env`는 서버 배포 폴더에만. `set -x` · `.env`/`compose config` 출력 · `down` · `prune` · `--remove-orphans` 금지 |
| 쓰인 포트 · 프로젝트 이름 | 7777 · 4444(sop-archivist), 9900 · 9901 · 9910(bpm) — `ci/deploy.sh`가 `.env` `APP_PORT`가 이 다섯이면 거절한다. 이 앱의 서버 `APP_PORT`는 서버 `.env`에서 정한다(setup-once.md). compose 프로젝트 이름은 운영 `sop-md-editor` · 개발 스택 `sop-md-editor-dev`(`-p`로 늘 명시), 로컬 compose 시험은 `-p smde-local` + 임시 `.env`(포트 4787) |
| 서버는 Docker Hub 차단 | 베이스 이미지는 같은 태그만 — `python:3.11-slim` · `node:24.22.1-alpine` · `nginx:1.27-alpine` · `postgres:16-alpine`. Dockerfile에 `# syntax=` 금지(`rules/backend/docker.md`) |
| 서버 빌드 때 외부 다운로드 금지(PyPI · npm만, apt 없음) | 글꼴은 저장소에. PDF는 PyPI `typst` 휠(Python 3.11 linux x86_64 휠 확인 후). 새 backend 의존성도 휠 확인 후 |
| 배포 런타임 Python 3.11 | ruff `target-version = "py311"` |
| 서버는 평문 HTTP 원격 IP | `crypto.randomUUID` · `crypto.subtle` · Clipboard 불가 → 폴백 함수. 검증은 localhost가 아닌 LAN IP로 |
| 로그인은 Keycloak realm `ai-portal` | 이 앱의 public 클라이언트를 새로 만든다(주소 · 클라이언트 id는 `.env`). 다른 앱 클라이언트에 발급된 토큰은 거절(azp 대조) |
| 운영 DB에 dev 인증 금지 | 운영 `AUTH_MODE=keycloak`. dev 모드는 헤더 `X-Dev-User`를 믿으므로 로컬 · 개발 스택만 |
| 백업 사이드카 `db-backup` | `postgres:16-alpine`(db와 같은 이미지)이 `scripts/db-backup.sh`를 돌려 매일 06:00 KST 덤프(14일) — 같은 서버 05:00 · 05:30 작업과 비킨 시각. 운영 배포는 직전에 덤프 하나(못 뜨면 멈춤, 탈출구 `SMDE_PRE_DEPLOY_DUMP=skip`), `BACKUP_DIR`은 `./backups` 아니면 배포 폴더 밖 절대 경로(`docs/deploy/backup.md`). 개발 스택은 사이드카 없음 |
| Alembic, 단일 워커 | 기동 때 `upgrade head` — `--workers` 금지. 모델을 바꾸면 리비전 필수. 운영 자료를 지우거나 바꾸는 리비전은 사용자 승인 |
| 줄바꿈 | `.gitattributes` `* text=auto eol=lf`(ps1 · bat · cmd만 CRLF) |
| 저장소에 넣지 않는 것 | 실서버 IP · 사내 호스트명(`<server-ip>` 같은 자리 표시), 시크릿 · `.env` |
| 이 맥에는 실문서 · 사내 AI 모델이 없다 | 시험은 합성 자료로. 실문서 · 사내 모델에서만 판단되는 것은 사용자가 개발 스택에서 볼 항목으로 적는다 |

## Lessons

이 저장소의 교훈은 생기면 `docs/lessons/`에. 그전에는 sop-archivist `docs/lessons/`를 읽는다 — 프런트 화면이나 브라우저 검증을 건드리기 전에 `react-ts-patterns.md` · `browser-verification.md` · `ui-review.md`.

---

## Rules

@rules/guidelines.md
@rules/common/conventions.md
@rules/common/git.md
@rules/common/documentation.md

**필요할 때 읽는 것**: 언어 · 폴더 규칙은 폴더 CLAUDE.md가 불러온다(`backend/CLAUDE.md` → `rules/languages/python.md` · `rules/backend/config.md`, `frontend/CLAUDE.md` → `rules/languages/typescript.md` · `rules/frontend/identifiers.md`, `desktop/CLAUDE.md` → `rules/languages/typescript.md`). 폴더 CLAUDE.md는 그 폴더를 만드는 작업에서 함께 만든다. Docker는 `rules/backend/docker.md`(Dockerfile · compose를 고치기 전에).
