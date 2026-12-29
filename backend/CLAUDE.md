# backend/CLAUDE.md

backend(FastAPI)에만 걸리는 규칙. 이 폴더의 파일을 읽을 때 실린다. 개요 · 명령 · 배포 제약은 루트 [`CLAUDE.md`](../CLAUDE.md). 경로는 `backend/` 기준.

## 불변식

- 배포 런타임 Python 3.11(`ruff.toml` `target-version = "py311"`), 단일 워커, 기동 때 `upgrade head`.
- 시각은 `app.clock.now()`(KST, tz-aware)만. DB에서 읽은 시각은 응답 · 비교 전에 `as_kst`로 — sqlite는 벽시계, PG는 UTC로 준다.
- **원문 글자를 로그에 남기지 않는다** — id · 수 · 상태 코드 · 예외 클래스 이름만. 의견 글 · 고른 글 · 받은 제안의 원문 조각 · 올린 Word · PDF의 파일 이름도 같다(판 사건 payload에도, 요청 주소에도 싣지 않는다 — 접속 로그가 주소를 통째로 적는다). DB 엔진은 `hide_parameters=True`.
- 방언 해석 · 판정은 backend 한 곳. 화면은 서버가 보낸 값을 그린다. 아래 규칙 파일이 "한 곳"이라 적은 판정은 둘째 구현을 두지 않는다.
- **조항 번호는 원문에 적지 않고 `app/dialect/numbers.py` 하나가 센다** — 번호를 그리거나 견주는 곳은 그 판의 규칙 묶음(`numbering_steps`)으로. 의견의 닻 · 짝의 해시 · 판 비교가 보는 글에는 번호가 들지 않는다. **번호가 원문에 남는 곳은 문서 안 링크의 이름표 `[5.3.2](#b-…)` 하나다** — 가리킨 조항의 번호가 바뀌면 저장이 고쳐 쓰니(`dialect/link_labels.py`), 글이 같은지 보는 곳은 이름표의 번호를 빼고 본다(`PairBlock.steady`).
- API의 글 위치는 UTF-16 code unit, 줄은 0부터, 원문 줄바꿈은 `\n`만.
- 업무 규칙 거절은 `raise_rule(status, code, **context)`만 — context는 글 · 수(얼림 막힘의 `issues` 목록만 예외). 화면 문구는 `rule.<code>`, 검사는 `check.<code>`(en · ko, `tests/test_invariants.py`가 보니 코드는 글자 그대로 쓴다).
- API 경계의 id는 `app/ids.py`의 `PathId` · `BodyId`(32비트 밖이면 Postgres가 500을 낸다), DB까지 가는 글 칸은 `app/text_input.py`의 `StoredText`(NUL · 서로게이트를 422로).
- **로컬 검증 PC는 윈도우다** — 윈도우 파이썬에 없는 것(poll · killpg · resource · `/proc` …)은 `app/child_process.py`와 두 자식의 본체에만. `tests/test_windows.py`가 본다.
- 모델을 바꾸면 Alembic 리비전(`migrations.md`).
- 실서버 IP · 사내 호스트명 · 시크릿 · `.env` 금지. 시험 자료는 합성.

## 모듈마다의 규칙 — `.claude/rules/backend/`

그 모듈의 파일을 읽으면 저절로 실린다. 이 저장소 밖에서 연 세션이면 실리지 않으니 고치기 전에 직접 읽는다.

| 고치는 곳 | 규칙 파일 |
|---|---|
| `app/dialect/` — 방언 파서 · 초안 표시 · 흐름도 | `dialect.md` |
| `app/word/` — Word 읽기 · 바꾸기 · 보기용 사본 | `word.md` |
| `app/imports/` — 들여오기 · 다시 들여오기 · 대조 끝 | `imports.md` |
| `app/documents/` — 문서 · 판 · 원문 저장 · 얼림 · 비교 | `documents.md` |
| `app/pairs/` — 두 언어의 짝 · 짝 보기 행 | `pairs.md` |
| `app/review/` — 차수 · 의견 · 닻 · 제안 받기 | `review.md` |
| `app/ai/` — 초안 · 번역 확인 · 모델 부르기 | `ai.md` |
| `app/pdf/` — 인쇄 꼴 · 조판 · 글꼴 | `pdf.md` |
| `app/checks/` · `app/templates/` · `app/media/` | `checks.md` · `templates.md` · `media.md` |
| `app/hr/` · `app/mail/` · `app/backups.py` · `app/batch_runs.py` | `hr.md` · `mail.md` · `backups.md` |
| `app/equis/` — 문서 번호로 EQUIS의 상태 · 날짜 읽기 | `equis.md` |
| `app/practice/` — 튜토리얼의 연습 문서(사람마다 하나, 회사의 목록 · 수 · 메일에서 빠진다) | `practice.md` |
| `app/usage/` — 누가 어떤 기능을 썼는지 세기 · 사용량 대시보드 · 멈춘 문서 | `usage.md` |
| `app/child_process.py` · 두 자식의 부모와 본체 | `child-process.md` |
| `alembic/` · `models.py` | `migrations.md` |
| `tests/` · `scripts/` | `tests.md` |

모듈을 더하거나 바꾸면 그 규칙 파일에 **코드만 봐서는 모를 것만** 적는다 — 까닭, 판정이 사는 한 곳, 같은 커밋에서 함께 움직일 곳. 함수 목록 · 응답 꼴은 코드와 `docs/architecture/`의 계약에 있다.

## 공통 토대

- `app/main.py` — FastAPI 앱(`/api` 아래), lifespan이 Alembic `upgrade head`를 스레드에서 돌리고 고리들을 띄웠다 내릴 때 끊는다(자동 HR 맞추기가 켜졌으면 밤 고리 `run_hr_sync_loop`, EQUIS 조회가 켜졌으면 `run_equis_refresh_loop`, 만들지 않은 Word 들여오기를 지우는 `run_import_cleanup_loop`와 센 사용량을 1분마다 쓰는 `run_usage_loop`는 늘 — 사용량은 내릴 때 한 번 더 쓴다), 422 본문은 type · loc · msg만, `GET /api/health`.
- `app/settings.py` — 설정이 틀려도 기동은 죽이지 않고 그 기능만 끈다: AI는 `app/ai/llm.py` `read_ai_config`, 메일은 `list_mail_problems`(짧은 코드만, 값은 안 낸다)와 `list_missing_mail_settings`(비어 있는 env **이름**), EQUIS는 `list_equis_problems` · `list_missing_equis_settings`. 새 env는 settings · `.env.example` · compose 세 곳.
- `app/db.py` — sqlite는 연결마다 `PRAGMA foreign_keys=ON`.
- `app/auth.py` — dev는 `X-Dev-User`(없으면 `DEV_USER`), keycloak은 RS256 · issuer · `azp == KEYCLOAK_CLIENT_ID`(다른 앱 토큰 거절). 관리자 판정은 `app/sysadmin.py` 한 곳(403 `not_admin`). 정한 사람을 `request.state.login_id`에도 적어 둔다(사용량 세기가 답이 나간 뒤 읽는다).
- `app/directory.py` — `dept_code`로 찾으면 그 부서와 아래 부서 사람까지(재귀 CTE의 UNION이 상위 부서 고리에서도 멈춘다). `app/dev_users.py`의 시드는 dev 모드만, 모두 `source="dev"`.
- `app/preferences.py` — 사람마다의 설정(설계 §15 S30, 계약 `docs/architecture/me-api.md`): **칸 · 기본값 · 맞는 값은 `Preferences` 한 곳**이고 응답과 바꾸는 요청이 같은 꼴을 쓴다. 표(`user_preferences`)에는 고른 칸만 JSON으로 남아 칸을 더하는 데 리비전이 없다 — 대신 화면 `lib/api-me.ts` · 계약 · 설정 화면을 같은 커밋에서. 없앤 칸이나 값은 읽을 때 기본값이 되니 옛 자료를 고칠 것도 없다. 설정을 보고 무엇을 할지는 그 일을 하는 모듈이 정한다(메일은 `app/review/mail_jobs.py`).
- `app/versions.py` — 버전 기록(설계 §15 S41, 계약 `docs/architecture/versions-api.md`): `CHANGELOG.md`를 읽고, 기동 때 그 버전이 처음 켜진 때를 `app_versions`에 남긴다. 버전을 올리는 법은 `rules/common/git.md`.
- `app/routers/` — `me`(`/api/me` — keycloak + 자동 HR 맞추기면 먼저 `sync_one`, HR이 무엇으로 실패해도 응답은 그대로 — `HrSourceError`는 까닭, 그 밖 예외는 롤백 뒤 클래스 이름만 남긴다). `admin_jobs`는 `backups.md`. `todos`(내 할 일 — 무엇이 할 일인지)와 `admin_overview`(관리 첫 화면 — 칸마다 볼 것이 있는지와 까닭)는 여러 모듈의 사실을 모아 정하는 곳이다: 사실은 그 모듈의 함수에서 읽고 다시 세지 않는다.

@../rules/languages/python.md
@../rules/backend/config.md
