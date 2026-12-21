# 1단계 — 한 언어로 끝까지 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 한 언어로 된 SOP · WI를 마크다운으로 만들고 · 쓰고 · 미리 보고 · 검사하고 · PDF로 뽑고 · 얼리고 · 발행 표시하고 · 새 판을 여는 데까지 한 바퀴 도는 앱(설계 §6.13-1).

**Architecture:** backend(FastAPI)가 방언 해석과 모든 판정을 한 곳에서 한다 — `parse_document` → `build_doc_tree`(JSON 나무) 하나를 미리보기 HTML(Python)과 PDF(Typst가 같은 JSON을 자료로 읽음)가 그린다. frontend(Next.js)는 CodeMirror 6 원문 + 서버가 보낸 미리보기 · 검사 · 고침(edit)을 그릴 뿐 판정 사본을 두지 않는다. 원본은 DB(로컬 sqlite · 서버 Postgres)의 언어별 원문 한 벌이고 블록 표지 `{#b-xxxx}`가 원문 안에 있다.

**Tech Stack:** Python 3.11 · FastAPI · SQLAlchemy(async) · Alembic · markdown-it-py · mdit-py-plugins · PyYAML · typst(PyPI) / Next.js 16 · React 19 · Tailwind 4 · CodeMirror 6 · DOMPurify · turndown / nginx · Postgres 16 · docker compose.

**Spec:** [`docs/specs/2026-12-21-sop-md-editor-design.md`](../specs/2026-12-21-sop-md-editor-design.md) (U1~U16). 작업 규칙은 `CLAUDE.md` · `rules/`. 참고 저장소 `~/Documents/sop-archivist`는 **읽기만**(복사한 파일은 머리 주석에 `출처: sop-archivist <경로> (2026-12-21)`).

## Global Constraints

- 배포 런타임 Python 3.11 — `backend/ruff.toml` `target-version = "py311"`, 로컬 venv는 `/opt/homebrew/bin/python3.11 -m venv backend/.venv`.
- backend 의존성(정확한 판, 필요한 작업에서 더한다): `fastapi==0.136.3` · `uvicorn[standard]==0.49.0` · `pydantic-settings==2.14.1` · `sqlalchemy[asyncio]==2.0.50` · `asyncpg==0.31.0` · `aiosqlite==0.22.1` · `alembic==1.20.1` · `pyjwt[crypto]==2.13.0` · `python-multipart==0.0.33` · `markdown-it-py==4.4.0` · `mdit-py-plugins==0.8.0` · `pyyaml==6.0.3` · `typst==0.15.2`. dev: `pytest==9.0.3` · `pytest-xdist==3.8.0` · `ruff==0.15.16` · `pypdf==7.4.2` · `fonttools==4.69.1`. 그 밖의 새 의존성은 `pip download --only-binary=:all: --platform manylinux2014_x86_64 --python-version 3.11 --no-deps`로 휠을 확인한 뒤.
- frontend 의존성: `next 16.4.5` · `react`/`react-dom 19.2.4` · `oidc-client-ts ^3.5.0` · `react-oidc-context ^3.3.1` · `codemirror 6.0.2` · `@codemirror/lang-markdown 6.5.3` · `@codemirror/view 6.44.3` · `@codemirror/state 6.7.6` · `dompurify 3.5.2` · `turndown 7.2.5`. dev: `tailwindcss ^4` · `@tailwindcss/postcss ^4` · `typescript ^5` · `eslint ^9` · `eslint-config-next 16.4.3` · `vitest ^4.1.9` · `jsdom ^29.1.1` · `@types/turndown 5.0.6`. mermaid · @xyflow/react는 4단계.
- Docker 베이스는 `python:3.11-slim` · `node:24.22.1-alpine` · `nginx:1.27-alpine` · `postgres:16-alpine`만, `# syntax=` 금지, 빌드 때 PyPI · npm 밖 다운로드 금지(글꼴은 저장소 `backend/app/pdf/fonts/`).
- 평문 HTTP 서버 — id는 `genId()`, 복사는 `copyText()`. `crypto.randomUUID` · `crypto.subtle` · `navigator.clipboard`를 직접 쓰지 않는다.
- 단일 워커, 기동 때 Alembic `upgrade head`. 모델을 바꾸면 리비전(`--rev-id 000N`, 생성물을 직접 읽는다). 불리언 `server_default`는 `sa.false()` · `sa.true()`.
- 시각은 `app.clock.now()`(KST, tz-aware)만 — ruff banned-api가 맨 `datetime.now()` 등을 막는다. 프런트 표시는 Asia/Seoul.
- **원문 글자를 로그에 남기지 않는다** — 로그에는 id · 수 · 상태 코드 · 예외 클래스 이름만.
- **방언 해석 · 판정은 backend 한 곳**(`app/dialect` · `app/templates` · `app/checks` · `app/pdf/glyphs.py`). 화면은 서버가 보낸 HTML · 검사 · 고침 · `can_write` · `actions`를 그린다. CodeMirror 마크다운 강조와 표지 흐리게 보이기는 보기일 뿐 판정이 아니다.
- API의 글 위치는 **UTF-16 code unit**(브라우저 문자열 · CodeMirror와 같다), 줄은 **0부터**(markdown-it `map`과 같다). 원문 줄바꿈은 `\n`만.
- 업무 규칙 거절은 `app.errors.raise_rule(status, code, **context)`만 — 응답 `{"detail": {"code": …, …}}`. 화면 문구는 `rule.<code>`, 검사 문구는 `check.<code>`(en · ko 한 쌍 — T11부터 `tests/test_invariants.py`가 본다).
- 새 env는 `app/settings.py` · 루트 `.env.example` · `docker-compose.yml` backend `environment:` 세 곳. compose는 T17에서 생긴다 — 그 전 작업은 앞 둘만 하고 T17이 모두 옮긴다.
- 파일 맨 위 역할 한 줄, 주석은 왜만, 함수 이름은 동사로 시작, 인터랙티브 요소에 `data-testid`(`surface-role`). 프런트 effect · 타이머는 `src/lib/use-*.ts` 공용 훅에만(T9의 ESLint 규칙).
- 모듈을 더하는 작업은 `backend/CLAUDE.md` 또는 `frontend/CLAUDE.md`의 구조 목록에 한 줄을 같은 커밋에서.
- 실서버 IP · 사내 호스트명 · 시크릿 · `.env` 금지(`<server-ip>`). 시험 자료는 합성.
- 커밋: `type(scope): English — 한국어`, 서명 줄 없음, `git add <파일>`, 같은 커밋에 `PROGRESS.md` 1–3줄과 이 계획의 체크박스. 원격 · 푸시는 사용자가 말할 때만.
- 로컬 포트: backend **8787** · frontend **3787**.
- 하위 에이전트는 서버 · 브라우저를 띄우지 않는다(고친 파일의 시험 · lint · tsc까지). 화면 확인은 T18에서 메인 세션이 한 번.

## Review Focus

1. **자동 저장 중에 친 글 + 서버가 단 블록 표지** — 저장을 보낸 뒤 응답 전에 사람이 같은 자리를 고치면, 서버 고침을 그대로 얹을 때 남의 문단에 표지가 붙거나 글이 어긋난다. 기대: 사람이 건드린 범위의 고침은 버리고(다음 저장이 다시 단다), 안 건드린 고침은 그 뒤 친 글 위로 옮겨 단다. → T11 `editor-sync.test.ts`.
2. **복사 · 붙여넣기 · 문단 합치기 · 표 지우기로 생긴 표지 중복 · 문단 가운데 표지 · 외톨이 표지 줄** — 기대: 저장 한 번에 블록마다 표지 하나, 먼저 나온 것이 제 표지를 지킨다. → T3 `test_block_ids.py`, T5 `test_save_dedupes_copied_ids`.
3. **글꼴에 없는 글자** — NanumGothic에 ㎖ ㎎ ℃ μ ① é가 없고 Typst는 경고 없이 빈 글자를 찍는다(2026-12-21 측정). 기대: 보조 글꼴로 찍히고, 그래도 없는 글자는 검사가 줄을 가리키며 얼림을 막는다. → T8 `test_pdf_prints_gmp_symbols` · `test_glyph_check_flags_uncovered`.
4. **긴 문서**(SOP 100쪽 ≈ 200,000자) — 기대: 미리보기 응답 2초 안, PDF 10초 안, 입력이 밀리지 않는다(미리보기는 늦춰 보내고 앞 요청을 버린다). → T7 `test_preview_long_document_fast`, T8 `test_pdf_long_document`, T12 `use-preview`.
5. **잘못된 병합 표시**(첫 칸 `||`, 머리 줄 `^^`, 직사각형이 아닌 병합) — 기대: 미리보기 · PDF가 깨지지 않고 그 표를 병합 없이 그리며 검사가 줄을 가리킨다. → T3 `test_grid_invalid_merges_fall_back_unmerged`, T8 `test_pdf_invalid_merge_table`.

## 이 계획이 정한 것

설계 §7(빌더 몫)과 설계가 말하지 않은 것. **(사용자 확인 2026-12-21)**은 계획 검토 때 사용자가 받아들인 가정이다. 단계가 끝나면(T18) 남길 결정을 설계로 옮긴다.

| # | 결정 | 까닭 |
|---|---|---|
| D1 | **블록 표지** `{#b-xxxx}` — 만들 때 소문자 · 숫자 4자, 읽을 때 4–12자. 표지를 갖는 블록은 제목 · 문단 · 표 · 울타리 코드뿐(목록 · 인용 · 상자는 안의 블록이 갖는다). 제목 · 문단은 마지막 글 줄 끝에, 표 · 울타리 코드는 블록 첫 줄 바로 위에 표지만 있는 줄(같은 들여쓰기 · `>` 머리)로 | 설계 §6.2 "블록 끝"은 표에 못 쓴다 — GFM은 표 바로 아래 줄을 표의 행으로 읽는다(markdown-it-py 4.4.0 측정) |
| D2 | 표 칸 안 줄바꿈은 `<br>` — 원시 HTML 가운데 이것만, 표 칸 안에서만 | GFM 파이프 표 칸에 여러 줄을 넣는 널리 쓰이는 꼴(GitHub도 그린다) |
| D3 | front matter는 YAML, 칸 `doc_no` · `title` · `type` · `lang` · `rev` · `dept`, 값은 모두 글자로 읽는다(`yaml.BaseLoader` — `doc_no: 001`이 1이 되지 않게). `type`은 문서 종류와, `lang`은 원문 언어와 같아야 한다. DB의 문서 번호 · 제목 · Rev.는 저장 때 다시 읽은 목록용 사본 | U1 원본은 마크다운 |
| D4 | 제목 단계 = 조항 번호 마디 수(`#` = `6`, `##` = `6.2` … `######` = 6마디), 7마디부터는 번호로 시작하는 문단. 문서 제목은 front matter `title` | 설계 §6.2 예시 `## 6.2`와 같은 규칙 |
| D5 | 방언 밖(막음): 원시 HTML(D2 빼고) · 들여쓰기 코드 블록 · `mermaid` 아닌 울타리 코드 · `asset:` 아닌 그림 주소. `mermaid`는 1단계에서 "흐름도 — 4단계" 상자로 그리고 얼림을 막는다 | 미리보기와 PDF가 같은 것을 그릴 수 있는 범위만 |
| D6 | 한 나무 두 그리개 — `build_doc_tree`(JSON)를 HTML은 Python이, PDF는 Typst가 자료(`json("doc.json")`)로 읽어 그린다 | 글을 Typst 문법으로 바꿔 쓰지 않으니 `# $ @ * _ <` 이스케이프 사고가 없다(측정) |
| D7 | 글꼴: NanumGothic Regular · Bold + Noto Sans KR(가변, 보조), Typst `fallback: false` · `ignore_system_fonts=True`. 덮지 못하는 글자는 검사 `glyph_missing`(막음). 덮는 글자 표 `font_coverage.json`은 개발 때 뽑아 저장소에(fontTools는 dev 의존성) | Noto Sans KR은 시험 글자 가운데 ≒ 하나만 빼고 덮고 ≒는 Nanum이 덮는다(측정). Noto 파일이 10 MB |
| D8 | 판 상태 draft → frozen → published. 얼림 풀기 = frozen → draft(사유 · 지운 PDF를 사건에). 새 판은 마지막 판이 발행됐을 때만. "검토 중"은 3단계 | 설계 §6.1 |
| D9 | 작성자는 원문(언어)마다 하나(`revision_sources.author_login`). 넘기기는 지금 작성자나 관리자 | 설계 §6.4 "언어마다 작성자" — 2단계가 리비전 없이 받는다 |
| D10 | **(사용자 확인 2026-12-21) 권한 1단계**: 로그인한 사람은 누구나 모든 문서 · 판을 읽고 문서를 만든다. 원문 쓰기는 그 원문의 작성자만, 얼림 · 얼림 풀기 · 발행 표시는 그 판 원문의 작성자나 관리자, 발행된 판에서 새 판 열기는 누구나(연 사람이 작성자), 관리(템플릿 규칙 · 아이콘 정식화 · 합치기 · 남의 작성자 넘기기)는 `APP_SYSADMINS`. 부서 단위 읽기 제한 · 권한 표는 3단계(검토) 계획에서 | 설계 §6.11 "그 밖의 직원: 발행된 판 읽기"보다 넓다 — HR 동기화 전에는 부서를 모른다 |
| D11 | 저장: 마지막 입력 3초 뒤 자동 + 창을 가릴 때, 저장 안 된 채 떠나면 브라우저 경고. 낙관적 동시성 `version`(409 `version_conflict` → 다시 읽기 · 내 글 복사). 저장 기록: 같은 사람의 마지막 자동 기록의 창이 열려 있으면 덮고 아니면 새로 — 창은 그 기록을 처음 만든 때(`window_started_at`)부터 10분으로 고정(덮어도 그대로라 쉬지 않고 써도 10분마다 기록이 쌓인다, 2026-12-21 T5 검토 전 결정), 되돌리기 · 작성자 넘기기 · 얼림 전에는 늘 새로, 보관은 1단계 무기한 | 설계 §7 "쌓는 단위 · 보관 기간" |
| D12 | 표지는 서버가 저장 때 단다(`ensure_block_ids`). 응답의 고침을 화면이 그 뒤 친 글 위로 옮겨 달고, 사람이 건드린 자리의 고침은 버린다. 같은 표지가 둘이면 먼저 나온 것이 지킨다. 편집기는 표지를 흐린 원자 범위로 보인다 | 설계 §6.2 "편집기가 붙이고 흐리게, 사람은 손대지 않는다" |
| D13 | API 글 위치 UTF-16 · 줄 0부터 · 원문 `\n`만(CRLF는 저장 · 미리보기 때 바꾼다) | CodeMirror와 같은 단위 |
| D14 | 초안 PDF는 언제든 뽑히고 쪽마다 "DRAFT" 물자국, 검사로 막지 않는다. 얼릴 때 막는 검사가 없어야 하고 그때 뽑은 PDF를 판에 보관한다. "참고용 — 현행본은 EQUIS"는 앱의 발행 판 화면 띠이고 PDF에는 넣지 않는다 | 설계 §6.8 · U14 — PDF는 EQUIS에 올릴 정식 사본 |
| D15 | **(사용자 확인 2026-12-21) 아이콘 합치기**: 옛 키는 `merged`로 남아 새 키 그림으로 그려지고(얼린 판도 그대로), 초안 원문은 관리자 조작이 바꾸지 않는다 — 검사가 "합쳐진 아이콘" 경고와 한 번에 바꾸는 고침을 내고 작성자가 누른다 | 설계 §6.6 "원문의 키를 바꿔 준다"를 이렇게 읽었다 — 남이 편집 중인 원문을 바꾸면 저장 충돌 |
| D16 | 그림 · 아이콘 그림은 인증 헤더로 받아 blob 주소로 그린다(미리보기 HTML에는 `data-asset-id` · `data-icon-key`만). 그림 응답에 `Content-Security-Policy: sandbox` · `nosniff` | `<img src>`는 토큰을 못 싣는다, SVG 안 스크립트 |
| D17 | **(사용자 확인 2026-12-21) UI 언어**: 영어 기본 + 한국어, 메시지 en · ko 한 쌍(sop-archivist와 같게) | 설계에 없음 |
| D18 | 서버 포트 `APP_PORT`는 기본값 없이 서버 `.env`에 — 배포 때 사용자가 정한다(7777 · 4444 · 9900 · 9901 · 9910은 배포 스크립트가 거절) | 설계 §4 |
| D19 | 한도: 원문 500,000자 · 그림 10 MiB(PNG · JPEG · SVG) · 아이콘 512 KiB(PNG · SVG) · 아이콘 키 `[a-z0-9][a-z0-9-]{0,39}` · 자산 id `a-` + 8자 | 100쪽 SOP ≈ 200,000자의 2.5배 |
| D20 | 템플릿 규칙은 종류마다 JSON 한 벌(`front_matter` 필수 칸 · `sections` 장 이름과 차례 · `numbering`, 규칙마다 `block`/`warn`) + 언어별 뼈대 글, 판은 더하기만. SOP · WI 씨앗 v1은 임시 — 회사 템플릿 원본(설계 §8-1)이 오면 관리 화면에서 새 판. 인쇄 꼴은 1단계에서 저장소 파일(`backend/app/pdf/styles/<kind>.typ`) | 설계 §6.2 · §6.8 |
| D21 | 1단계 문서는 언어 하나(만들 때 고른다, 기본값 없음) | 2단계가 둘째 언어를 더한다 |
| D22 | 붙여넣기: 서식 글(`text/html`)은 turndown으로 방언 마크다운 — 표 칸 줄바꿈은 `<br>`, 표 안의 표는 칸 글을 ` / `로 펴고, 병합 칸은 첫 칸에만 글(다시 합치기는 표 창), 그림은 버리고 수를 알린다. 그림 파일은 자산으로 올려 `![](asset:…)`. 글만 오면 그대로 | 설계 §6.3 "표 안의 표는 펼친다" — Word의 병합 정보는 HTML로 믿을 만하게 오지 않는다 |

## 범위 밖 (뒤 계획)

- 둘째 언어 · 짝 · PDF 두 세트(2단계), 검토 · 메일 · "검토 중"(3), 흐름도 그리기 · mermaid 그림(4), Word 들여오기 · 원본 보기(5), AI(6).
- HR 동기화(1단계 직원 · 부서는 dev 시드뿐 — keycloak 모드에서 직원 행이 없으면 이름이 빈다), 권한 표 · 부서 단위 읽기 제한, 원문 묶음 내보내기(§6.1), 인쇄 꼴의 관리자 판 관리, 일간 백업 사이드카 — 한 부서 시범 전 배포 계획에서.
- 사용 설명서(화면이 자리 잡은 뒤).

## 파일 구조

```
backend/
  app/  main.py settings.py clock.py db.py models.py(Base · Employee · Department) errors.py auth.py sysadmin.py
        directory.py dev_users.py text_input.py routers/(auth · me · directory)
        dialect/   types.py parser.py front_matter.py markers.py tables.py inline_icons.py tree.py html.py check.py labels.py offsets.py   ← 순수, DB 없음
        templates/ models.py rules.py numbering.py service.py router.py defaults/(sop.json · wi.json)
        documents/ models.py schemas.py service.py router.py lifecycle.py compare.py
        media/     images.py models.py icons.py assets.py router.py
        checks/    collect.py router.py
        pdf/       build.py glyphs.py models.py service.py router.py styles/(lib · sop · wi .typ) fonts/ font_coverage.json
  alembic/versions/ 0001 baseline · 0002 directory · 0003 template_rule_sets · 0004 documents · 0005 icons_assets · 0006 revision_pdfs
  scripts/build_font_coverage.py
  tests/  conftest.py synthetic.py images.py dialect/ templates/ documents/ media/ checks/ pdf/ test_invariants.py
frontend/
  src/app/  layout.tsx page.tsx documents/[id]/page.tsx documents/[id]/revisions/[rid]/page.tsx documents/[id]/compare/page.tsx admin/page.tsx login/page.tsx
  src/components/ providers.tsx top-bar.tsx auth-provider.tsx ui/ documents/ editor/ revisions/ admin/
  src/lib/  api*.ts i18n*.ts id.ts clipboard.ts *-model.ts(순수, 시험) use-*.ts(effect · 타이머는 여기만) cm-*.ts(CodeMirror 확장)
  scripts/pw-smoke.mjs
nginx/default.conf · docker-compose.yml · ci/(deploy.sh · test-deploy.sh) · .gitlab-ci.yml · .env.example
```

## 작업 차례 · 브랜치 · 하위 에이전트

차례로(기본): `main`에서 브랜치 → 작업 → 브랜치 끝 검토 한 번(검토자 model `opus`) → `git merge --no-ff`로 `main` → 브랜치 지우기. 병렬은 워크트리(`git worktree add ../sop-md-editor-wt/<브랜치> -b <브랜치> main`)로 2~3개까지.

| # | 작업 | 브랜치 | model | 앞선 작업 |
|---|---|---|---|---|
| T1 | backend 뼈대 | `feat/backend-skeleton` | sonnet | — |
| T2 | 인증 · 직원 · `/api/me` | `feat/auth-directory` | sonnet | T1 |
| T3 | 방언 핵심(순수) | `feat/dialect-core` | opus | T1 (T2와 병렬) |
| T4 | 템플릿 규칙 · 조항 번호 | `feat/template-rules` | sonnet | T2, T3 |
| T5 | 문서 · 판 · 원문 · 저장 기록 | `feat/documents` | opus | T4 |
| T6 | 아이콘 사전 · 그림 자산 | `feat/icons-assets` | sonnet | T5 |
| T7 | 미리보기 · 검사 · 번호 · 표 API | `feat/preview-checks` | sonnet | T6 |
| T8 | PDF | `feat/pdf` | opus | T7 |
| T9 | frontend 뼈대 | `feat/frontend-skeleton` | sonnet | T2 (T3~T8과 병렬) |
| T10 | 문서 목록 · 만들기 · 작성자 넘기기 | `feat/document-list` | sonnet | T5, T9 |
| T11 | 편집기 · 자동 저장 | `feat/editor-autosave` | opus | T10 |
| T12 | 미리보기 · 검사 칸 · PDF 받기 | `feat/editor-preview` | opus | T8, T11 |
| T13 | 넣기 도우미 | `feat/insert-helpers` | opus | T12 |
| T14 | 얼리기 · 발행 · 새 판 · 비교 API | `feat/revision-lifecycle-api` | opus | T8 (T11~T13과 병렬) |
| T15 | 얼리기 · 발행 · 새 판 · 비교 화면 | `feat/revision-lifecycle-ui` | sonnet | T12, T14 |
| T16 | 관리 화면 | `feat/admin-screens` | sonnet | T6, T9 (T13~T15와 병렬) |
| T17 | 배포 · Keycloak 화면 | `feat/deploy` | sonnet | T16 |
| T18 | 끝까지 한 바퀴(스모크) · 단계 정리 | `chore/phase1-smoke` | 메인 세션 | 모두 |

---
## Task 1: backend 뼈대

브랜치 `feat/backend-skeleton` · model sonnet

**Files:**
- Create: `backend/requirements.txt`(fastapi · uvicorn · pydantic-settings · sqlalchemy · asyncpg · aiosqlite · alembic · pyjwt · python-multipart) · `backend/requirements-dev.txt`(첫 줄 `-r requirements.txt`, pytest · pytest-xdist · ruff) · `backend/ruff.toml` · `backend/alembic.ini` · `backend/alembic/env.py` · `backend/alembic/script.py.mako` · `backend/alembic/versions/0001_baseline.py`(표 없음) · `backend/app/__init__.py` · `app/settings.py` · `app/clock.py` · `app/models.py` · `app/db.py` · `app/errors.py` · `app/main.py` · `backend/tests/__init__.py` · `tests/conftest.py` · `tests/test_skeleton.py` · `backend/CLAUDE.md` · `.env.example`
- Modify: `CLAUDE.md`(Commands — backend 명령) · `README.md`(설치 · 실행, bash · PowerShell)
- 출처: sop-archivist `backend/app/settings.py` · `db.py`(v1 스키마 가드는 빼고) · `clock.py` · `main.py`(lifespan · 422 처리기) · `alembic/env.py` · `alembic.ini` · `ruff.toml` · `tests/conftest.py`(env 고정 · 작업자마다 DB 파일)

**Interfaces — Produces:**
- `app.settings.settings: Settings` — `database_url: str = "sqlite+aiosqlite:///./dev.db"`
- `app.clock.now() -> datetime` · `KST`
- `app.models.Base` — `MetaData(naming_convention={"ix": "ix_%(column_0_label)s", "uq": "uq_%(table_name)s_%(column_0_name)s", "ck": "ck_%(table_name)s_%(constraint_name)s", "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s", "pk": "pk_%(table_name)s"})` (sqlite 배치 ALTER가 제약 이름을 찾게)
- `app.db.engine` · `SessionLocal` · `get_session() -> AsyncGenerator[AsyncSession, None]` · `run_migrations(database_url: str | None = None) -> None`(동기 — lifespan이 `asyncio.to_thread`로, sqlite는 연결마다 `PRAGMA foreign_keys=ON`)
- `app.errors.raise_rule(status: int, code: str, **context: str | int) -> NoReturn` — `HTTPException(status, detail={"code": code, **context})`
- `app.main.app` — `FastAPI(title="SOP MD Editor", docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=…)`, `GET /api/health -> {"status": "ok"}`, 422 본문은 `type · loc · msg`만
- `tests/conftest.py` — DB `backend/test_smde_<작업자>.db`, `client`(세션 범위 `TestClient`, lifespan 포함), 마커 `slow` 등록

- [x] **Step 1: venv와 실패하는 시험**

```python
# tests/test_skeleton.py
def test_health(client):
    assert client.get("/api/health").json() == {"status": "ok"}

def test_sqlite_foreign_keys_on(client):
    assert asyncio.run(_read_pragma("foreign_keys")) == 1   # SessionLocal로 PRAGMA를 읽는 작은 도우미

def test_models_match_migrations(client):
    assert asyncio.run(_compare_metadata()) == []           # alembic.autogenerate.compare_metadata(마이그레이션된 DB, Base.metadata)
```
Run: `cd backend && /opt/homebrew/bin/python3.11 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt && .venv/bin/python -m pytest -q` — Expected: FAIL(모듈 없음)

- [x] **Step 2: 뼈대 구현** — 위 Interfaces 그대로. `ruff.toml`은 sop-archivist 것에서 `extend-immutable-calls`를 FastAPI 것만 남긴다.
- [x] **Step 3: 통과 확인** — `.venv/bin/python -m pytest -q && .venv/bin/ruff check app tests` — Expected: 3 passed, ruff 깨끗
- [x] **Step 4: `backend/CLAUDE.md`** — 역할 · 구조 목록(이후 작업이 한 줄씩) · 불변식(Global Constraints의 backend 몫) · `@../rules/languages/python.md` · `@../rules/backend/config.md`. 루트 `CLAUDE.md` Commands와 `README.md`에 venv · 시험 · `uvicorn app.main:app --reload --port 8787`(bash · PowerShell).
- [x] **Step 5: 커밋** — `feat(backend): FastAPI skeleton with an Alembic baseline — FastAPI 뼈대와 Alembic 기준선`

## Task 2: 인증 · 직원 · `/api/me`

브랜치 `feat/auth-directory` · model sonnet

**Files:**
- Create: `app/auth.py`(sop-archivist 그대로 — `request.state.login_id` 줄만 뺀다) · `app/sysadmin.py` · `app/directory.py` · `app/dev_users.py` · `app/routers/__init__.py` · `routers/auth.py` · `routers/me.py` · `routers/directory.py` · `alembic/versions/0002_directory.py` · `tests/test_auth.py` · `tests/test_directory.py`
- Modify: `app/models.py`(Employee · Department) · `app/settings.py`(`auth_mode` · `keycloak_issuer` · `keycloak_audience` · `keycloak_client_id` · `dev_user = "dev.admin"` · `app_sysadmins` + `resolved_auth_mode()` · `sysadmin_login_ids()`) · `app/main.py`(라우터 · dev 모드면 lifespan에서 `seed_dev_directory`) · `tests/conftest.py`(+`sysadmin` 픽스처 — `settings.app_sysadmins = "dev.admin"`, 뒤 작업 시험이 쓴다) · `.env.example` · `backend/CLAUDE.md`

**Interfaces — Produces:**
- `get_current_user(...) -> str` — dev는 `X-Dev-User`(없으면 `DEV_USER`), keycloak은 RS256 · issuer · (aud) · `azp == KEYCLOAK_CLIENT_ID`
- `is_sysadmin(login_id: str) -> bool` · 의존성 `require_sysadmin(login_id = Depends(get_current_user)) -> str`(아니면 403 `not_admin`)
- 표 `employees`(`login_id` PK · `name` · `korean_name` · `department` · `korean_dept` · `dept_code` · `active` · `source` `hr|dev` · 시각 둘) · `departments`(`dept_code` PK · `parent_dept_code` · `level` · `name` · `name_ko` · `updated_at`) — sop-archivist `app/models.py`의 칸 부분 집합
- `find_employees(session, q: str, limit: int) -> list[Employee]`(활성만, `login_id` · `name` · `korean_name`에 대소문자 없이 포함) · `get_active_employee(session, login_id: str) -> Employee | None` · `list_departments(session) -> list[Department]`
- `DEV_USERS` = dev.admin(TEAM-IT1) · qa.lead(DIV-QA) · qa.member(TEAM-QA1) · prod.member(TEAM-PROD1), 부서는 sop-archivist `DEV_DEPARTMENTS` 그대로, `seed_dev_directory(session) -> None`(없을 때만)
- `GET /api/auth/mode -> {"mode", "keycloakIssuer", "keycloakClientId"}` · `GET /api/me -> MeOut{login_id, name, korean_name, department, is_sysadmin, auth_mode}` · `GET /api/directory/employees?q=&limit=20`(1..50) `-> [EmployeeOut{login_id, name, korean_name, department}]` · `GET /api/directory/departments -> [DepartmentOut{dept_code, name, name_ko}]`

- [x] **Step 1: 실패하는 시험**

```python
def test_me_in_dev_mode_trusts_header(client):
    body = client.get("/api/me", headers={"X-Dev-User": "qa.member"}).json()
    assert (body["login_id"], body["name"], body["auth_mode"]) == ("qa.member", "QA Member", "dev")

def test_keycloak_rejects_token_of_another_client(client, keycloak):   # keycloak 픽스처: RSA 키, settings를 keycloak 모드 · client id "sop-md-editor-frontend"로, auth._jwk_client를 그 키로 바꾼다
    other = keycloak.sign(azp="bpm-frontend", preferred_username="qa.member")
    r = client.get("/api/me", headers={"Authorization": f"Bearer {other}"})
    assert r.status_code == 401 and r.json()["detail"] == "token was issued to another client"
    ok = keycloak.sign(azp="sop-md-editor-frontend", preferred_username="qa.member")
    assert client.get("/api/me", headers={"Authorization": f"Bearer {ok}"}).json()["login_id"] == "qa.member"
    assert client.get("/api/me").status_code == 401

def test_auth_mode_has_only_public_keys(client):
    assert set(client.get("/api/auth/mode").json()) == {"mode", "keycloakIssuer", "keycloakClientId"}

def test_directory_search(client):
    ids = {e["login_id"] for e in client.get("/api/directory/employees", params={"q": "QA"}).json()}
    assert {"qa.lead", "qa.member"} <= ids and "dev.admin" not in ids

def test_require_sysadmin(monkeypatch):   # 시험 안의 작은 FastAPI 앱에 require_sysadmin 라우트
    monkeypatch.setattr(settings, "app_sysadmins", "dev.admin")
    assert probe.get("/p", headers={"X-Dev-User": "dev.admin"}).status_code == 200
    r = probe.get("/p", headers={"X-Dev-User": "qa.member"})
    assert r.status_code == 403 and r.json()["detail"]["code"] == "not_admin"
```
Run: `.venv/bin/python -m pytest tests/test_auth.py tests/test_directory.py -q` — Expected: FAIL

- [x] **Step 2: 구현** — 위 Interfaces. 리비전 `alembic revision --autogenerate --rev-id 0002 -m "directory"` 생성물을 읽고 다듬는다.
- [x] **Step 3: 통과 확인** — 전체 `pytest -q -n auto` · `ruff check app tests`
- [x] **Step 4: 커밋** — `feat(auth): dev header and Keycloak azp check with a dev directory — dev 헤더 · Keycloak azp 대조 · dev 직원 목록`

## Task 3: 방언 핵심 (순수)

브랜치 `feat/dialect-core` · model opus

**Files:**
- Create: `app/dialect/__init__.py` · `types.py` · `parser.py` · `front_matter.py` · `markers.py` · `tables.py` · `inline_icons.py` · `tree.py` · `html.py` · `check.py` · `labels.py` · `offsets.py` · `tests/dialect/__init__.py` · `test_parse.py` · `test_block_ids.py` · `test_tables.py` · `test_tree_html.py` · `test_check_dialect.py` · `test_offsets.py`
- Modify: `requirements.txt`(+`markdown-it-py==4.4.0` · `mdit-py-plugins==0.8.0` · `pyyaml==6.0.3`) · 설계 §6.2 표(D1~D5를 "2026-12-21 1단계 계획에서 정함"으로 — 루트 체크리스트 "방언 문법을 바꾸면") · `backend/CLAUDE.md`

**Interfaces — Produces** (`app/dialect/types.py`):
```python
Severity = Literal["block", "warn"]
BlockKind = Literal["heading", "paragraph", "table", "fence"]
Align = Literal["", "left", "center", "right"]
DocTree = dict[str, Any]          # JSON 나무 — 아래 표

@dataclass(frozen=True)
class TextEdit:  start: int; end: int; text: str        # Python 글자 위치. API로 낼 때 offsets.to_utf16_edit

@dataclass(frozen=True)
class Issue:                                            # code는 첫 인자 글자 그대로(T11 시험이 AST로 모은다)
    code: str; severity: Severity; line: int
    args: Mapping[str, str | int] = field(default_factory=dict)
    block_id: str | None = None; fix: tuple[TextEdit, ...] = ()

@dataclass(frozen=True)
class BlockRef:  kind: BlockKind; id: str | None; line_start: int; line_end: int; marker: tuple[int, int] | None
                 # line_end는 제외(markdown-it map). marker = 지울 때의 자리(제목·문단: 앞 공백부터 "}"까지, 표·울타리: 표지 줄 전체와 "\n")
@dataclass(frozen=True)
class StrayMarker:  id: str; span: tuple[int, int]; line: int      # 문단 가운데 표지 · 표나 울타리 앞이 아닌 표지 줄
@dataclass(frozen=True)
class IconView:  key: str; resolved_key: str; status: Literal["official", "provisional", "merged"]; name: str
@dataclass(frozen=True)
class GridCell:  text: str; colspan: int = 1; rowspan: int = 1; covered: bool = False
@dataclass(frozen=True)
class TableGrid:  aligns: tuple[Align, ...]; rows: tuple[tuple[GridCell, ...], ...]; header_rows: int = 1
@dataclass(frozen=True)
class ParsedDocument:
    source: str; lines: tuple[str, ...]; line_starts: tuple[int, ...]
    front_matter: Mapping[str, str]; tokens: Sequence[Token]
    blocks: tuple[BlockRef, ...]; strays: tuple[StrayMarker, ...]; issues: tuple[Issue, ...]   # issues = 파싱 중에 난 것(front matter · 표 병합)
```
함수:
- `normalize_source(source: str) -> str` — `\r\n` · `\r` → `\n`
- `parse_document(source: str) -> ParsedDocument` — `MarkdownIt("commonmark", {"html": True, "linkify": False, "typographer": False}).enable(["table", "strikethrough"])` + `front_matter_plugin` + `container_plugin`(`why` · `note` · `warning`).
  - 표지만 있는 줄(`MARKER_LINE_RE = r"^([ \t>]*)\{#(b-[a-z0-9]{4,12})\}[ \t]*$"`)은 파싱 전에 표지 글자만 지워(줄 수 · 머리 그대로) 기억해 두고, 바로 다음 줄에서 시작하는 표 · 울타리에 붙인다 — 못 붙이면 stray.
  - 제목 · 문단 표지는 core 규칙(`after("block")`)이 인라인 글 끝 `r"[ \t]*\{#(b-[a-z0-9]{4,12})\}[ \t]*$"`을 떼어 여는 토큰 `attrs["id"]`에. 같은 블록 줄 안의 다른 표지는 stray.
  - 아이콘은 core 규칙(`after("text_join")`)이 `text` 토큰을 `:icon[<키>]`(`ICON_KEY_PATTERN = r"[a-z0-9][a-z0-9-]{0,39}"`)로 갈라 `icon` 토큰(`meta["key"]`)을 만든다 — markdown-it의 text 규칙이 `:`에서 멈추지 않아 인라인 규칙으로는 안 된다.
- `read_front_matter(text: str) -> tuple[dict[str, str], Issue | None]` — `yaml.load(text, Loader=yaml.BaseLoader)`(BaseLoader는 파이썬 객체를 만들지 않고 모든 값을 글자로 — `safe_load`보다 좁다. 다른 Loader 금지), 글자 → 글자 사전이 아니면 `Issue("front_matter_invalid", "block", 0)`
- `new_block_id() -> str` · `ensure_block_ids(parsed: ParsedDocument, *, make_id: Callable[[], str] = new_block_id) -> list[TextEdit]` — 오름차순 · 겹치지 않음 · 되풀이하면 `[]`. ① 표지 없는 블록에 넣기(제목 · 문단: 마지막 글 줄 끝에 `" {#b-xxxx}"` — setext 제목은 밑줄 앞 줄 / 표 · 울타리: 첫 줄 머리(`[ \t>]*`)를 베낀 `"<머리>{#b-xxxx}\n"`을 첫 줄 앞에) ② 같은 표지의 둘째부터 새 표지로 바꾸기 ③ stray 지우기. 새 표지는 원문의 표지와 겹치지 않게 다시 뽑는다
- `apply_edits(source: str, edits: Sequence[TextEdit]) -> str`
- `split_table_row(line: str) -> list[str]` — 바깥 `|`를 떼고 이스케이프 안 된 `|`로 가른 날 조각(길이 0 조각 = 병합 표시, 공백 조각 = 빈 칸)
- `read_table_grid(lines: Sequence[str], header_line: int, body_lines: Sequence[int]) -> tuple[TableGrid, list[Issue]]` · `format_table(grid: TableGrid, *, indent: str = "") -> str` · `validate_grid(grid: TableGrid) -> list[str]`(꼴 오류 설명 — T7 API 경계가 쓴다)
- `build_doc_tree(parsed: ParsedDocument) -> DocTree` · `iter_text_nodes(tree: DocTree) -> Iterator[tuple[str, int]]`(글, 블록 줄 — T8 글꼴 검사)
- `render_html(tree: DocTree, *, icons: Mapping[str, IconView], asset_ids: AbstractSet[str] | None = None) -> str`
- `check_dialect(parsed: ParsedDocument) -> list[Issue]`(`parsed.issues` 포함)
- `to_utf16_index(text: str, index: int) -> int` · `from_utf16_index(text: str, u16: int) -> int` · `to_utf16_edit(source: str, edit: TextEdit) -> TextEdit`
- `CONTAINER_LABELS = {"why": {"en": "Why", "ko": "Why"}, "note": {"en": "Note", "ko": "참고"}, "warning": {"en": "Warning", "ko": "주의"}}`(`labels.py`, 임시 — 인쇄 꼴과 함께 바꾼다)

**병합 표 읽기**(시험이 다 못 정하는 알고리즘):
```
열 수 = 구분 줄 조각 수. 줄마다 조각을 열 수에 맞춰 자르거나 빈 칸으로 채운다(GFM과 같다)
(r, c) 조각이 ""(길이 0)이면: c == 0 → 빈 칸 + table_merge_no_left / 아니면 owner(r, c-1)에 덮인 칸
(r, c) 조각.strip() == "^^"이면: 머리 줄이거나 몸 첫 줄 → 글자 그대로 + table_merge_no_above / 아니면 owner(r-1, c)에 덮인 칸
owner마다 (덮인 칸 ∪ 자기 자리)가 owner를 왼쪽 위로 하는 직사각형을 꽉 채워야 한다 → colspan · rowspan = 직사각형 크기
  아니면 table_merge_not_rectangle(그 줄)
표 하나에 병합 오류가 하나라도 있으면 그 표는 병합 없이(조각 그대로) 그린다
칸 글(GridCell.text) = 조각.strip(). 나무의 칸 인라인은 markdown-it 칸 토큰에서(덮인 칸은 버린다)
format_table: 덮인 칸은 owner와 같은 열이면 "^^", 아니면 ""(길이 0). 칸 글의 "|"는 "\|", 줄바꿈은 "<br>".
  열 너비는 칸 글 표시 너비(east_asian_width W·F = 2)로 맞추고, 길이 0 조각은 맞추지 않는다
```

**나무 꼴(D6)** — 뿌리 `{"meta": {front matter}, "lang": meta.lang 또는 "", "blocks": [...]}`:

| 블록 `t` | 칸 | 인라인 `t` | 칸 |
|---|---|---|---|
| `heading` | `level` `line` `id` `c` | `text` | `v` |
| `para` | `line` `id` `c` | `strong` · `em` · `strike` | `c` |
| `figure`(문단에 그림 하나만) | `line` `id` `asset` `c`(캡션) | `code` | `v` |
| `list` | `line` `ordered` `start` `items: [{line, blocks}]` | `link` | `href`(http · https · mailto만, 아니면 null) `c` |
| `quote` | `line` `blocks` | `icon` | `key` |
| `box` | `line` `kind` `label` `blocks` | `img` | `asset`(`asset:a-…`가 아니면 null) `alt` |
| `table` | `line` `id` `aligns` `header_rows` `rows: [{line, cells: [{c, cs, rs}]}]`(덮인 칸 없음) | `br` · `soft` | — |
| `flowchart` · `code` | `line` `id` (`lang`) `v` | `raw` | `v` |
| `hr` · `raw` | `line` (`v`) | | |

**HTML 꼴** — 블록 여는 태그에 `data-line="<줄>"`(표 `<tr>` · 목록 `<li>`에도) · 표지가 있으면 `data-block-id`. 클래스 접두 `md-`: `<figure class="md-figure"><img class="md-img" data-asset-id alt><figcaption>` · `<div class="md-box md-box-<kind>"><div class="md-box-label">` · `<table class="md-table">`(`colspan` · `rowspan` · `style="text-align:…"`) · `<pre class="md-flowchart">` · `<pre class="md-code">` · `<div class="md-raw">`. 아이콘 `<img class="md-icon" data-icon-key="<resolved_key>" data-icon-status="<status>" alt="<name>">`, 사전에 없는 키 `<span class="md-icon-missing" data-icon-key="<key>">:icon[<key>]</span>`, `asset_ids`에 없는 그림 `<span class="md-missing" data-asset-id="…">`. 링크 `<a href rel="noopener noreferrer" target="_blank">`. 모든 글 · 속성은 `html.escape(…, quote=True)`, `raw`는 이스케이프한 글을 `<span class="md-raw">`에.

**검사 코드**(`check_dialect`): `raw_html` block · `indented_code` block · `code_fence` block(`lang`) · `flowchart_pending` block · `image_not_asset` block(`src`) · `why_outside_list` warn(번호 목록 항목 밖의 `::: why`) · `icon_malformed` warn(`:icon[`가 글로 남음) · `front_matter_invalid` block · `table_merge_no_left` · `table_merge_no_above` · `table_merge_not_rectangle` block. 표지 중복 · stray는 저장이 고치므로 검사로 내지 않는다.

- [x] **Step 1: 실패하는 시험** (대표 단언 — 파일마다 같은 꼴로)

```python
def test_parse_reads_trailing_markers():
    p = parse_document("## 6.2 원료 칭량 {#b-x7k2}\n\n칭량은 ±0.5% 이내로 한다. {#b-q81m}\n")
    assert [(b.kind, b.id, b.line_start) for b in p.blocks] == [("heading", "b-x7k2", 0), ("paragraph", "b-q81m", 2)]
    assert build_doc_tree(p)["blocks"][0]["c"] == [{"t": "text", "v": "6.2 원료 칭량"}]

def test_parse_reads_marker_line_before_table_and_fence():   # 맨 앞 · "1. 단계" 안 3칸 들여쓰기 · "> " 인용 안, 셋 다
    p = parse_document(TABLE_FENCE_SRC)
    assert {b.id: b.kind for b in p.blocks} == {"b-tab1": "table", "b-l001": "paragraph", "b-fen1": "fence", "b-qt01": "table"}

def test_front_matter_keeps_strings():
    assert parse_document("---\ndoc_no: 001\nrev: 04\n---\n").front_matter == {"doc_no": "001", "rev": "04"}
    assert parse_document("---\na:\n  b: 1\n---\n").issues[0].code == "front_matter_invalid"

def test_ensure_adds_markers_once():          # 제목 · setext 제목 · 문단 · 표 · 울타리 · 목록 문단 → 모두 표지, 되풀이하면 []
    out = apply_edits(SRC, ensure_block_ids(parse_document(SRC), make_id=ids("b-0001", "b-0002", "b-0003", "b-0004", "b-0005", "b-0006")))
    assert all(b.id for b in parse_document(out).blocks) and ensure_block_ids(parse_document(out)) == []
    assert "제목 {#b-0002}\n=====" in out

def test_ensure_renews_duplicate():
    src = "가 {#b-aaaa}\n\n나 {#b-aaaa}\n"
    assert apply_edits(src, ensure_block_ids(parse_document(src), make_id=ids("b-cccc"))) == "가 {#b-aaaa}\n\n나 {#b-cccc}\n"

def test_ensure_drops_mid_paragraph_marker():
    src = "앞 {#b-aaaa}\n뒤 {#b-bbbb}\n"
    assert apply_edits(src, ensure_block_ids(parse_document(src))) == "앞\n뒤 {#b-bbbb}\n"

def test_ensure_removes_orphan_marker_line():
    src = "{#b-aaaa}\n\n문단 {#b-bbbb}\n"
    assert apply_edits(src, ensure_block_ids(parse_document(src))) == "\n문단 {#b-bbbb}\n"

def test_split_table_row_keeps_zero_length():
    assert split_table_row("| a || b | |") == [" a ", "", " b ", " "]
    assert split_table_row(r"| a \| b | c |") == [r" a \| b ", " c "]

def test_grid_colspan_and_rowspan():
    lines = ["| 구분 | 값 || 비고 |", "|---|---|---|---|", "| a | x || c |", "| ^^ | y | z | d |"]
    grid, issues = read_table_grid(lines, 0, [2, 3])
    assert issues == [] and grid.rows[0][1].colspan == 2 and grid.rows[0][2].covered
    assert grid.rows[1][0].rowspan == 2 and grid.rows[2][0].covered and grid.rows[1][1].colspan == 2

def test_grid_invalid_merges_fall_back_unmerged():   # Review Focus 5
    for lines, code in [(["|| a |", "|---|---|"], "table_merge_no_left"),
                        (["| ^^ | a |", "|---|---|"], "table_merge_no_above"),
                        (["| a | b | c |", "|---|---|---|", "| x || y |", "| ^^ | z | w |"], "table_merge_not_rectangle")]:
        grid, issues = read_table_grid(lines, 0, list(range(2, len(lines))))
        assert issues[0].code == code
        assert all(c.colspan == c.rowspan == 1 and not c.covered for row in grid.rows for c in row)

def test_format_table_round_trips():
    grid, _ = read_table_grid(MERGED_LINES, 0, [2, 3])
    assert read_table_grid(format_table(grid).splitlines(), 0, [2, 3])[0] == grid

def test_render_html():   # data-line · data-block-id · 표지 글 없음 · <script> 이스케이프 · 아이콘 넷 · colspan/rowspan · figure · 표 칸 <br>만 줄바꿈
    html = render_html(build_doc_tree(parse_document(SRC)), icons=ICONS, asset_ids={"a-abcd1234"})
    assert 'data-line="2" data-block-id="b-q81m"' in html and "{#b-" not in html and "&lt;script&gt;" in html
    assert 'data-icon-key="goggles" data-icon-status="merged"' in html and 'class="md-icon-missing"' in html
    assert 'colspan="2"' in html and 'rowspan="2"' in html and 'data-asset-id="a-abcd1234"' in html

@pytest.mark.parametrize(("src", "code", "severity", "line"), [
    ("<div>x</div>\n", "raw_html", "block", 0), ("문단 <b>x</b>\n", "raw_html", "block", 0),
    ("    코드\n", "indented_code", "block", 0), ("```python\nx\n```\n", "code_fence", "block", 0),
    ("```mermaid\nflowchart TD\n```\n", "flowchart_pending", "block", 0),
    ("![a](http://x/y.png)\n", "image_not_asset", "block", 0),
    ("::: why\n이유\n:::\n", "why_outside_list", "warn", 0), ("아이콘 :icon[Goggles]\n", "icon_malformed", "warn", 0)])
def test_check_dialect(src, code, severity, line):
    assert [(i.code, i.severity, i.line) for i in check_dialect(parse_document(src))] == [(code, severity, line)]

def test_br_only_inside_table_cell():
    assert check_dialect(parse_document("| a |\n|---|\n| x<br>y |\n")) == []

def test_utf16():
    assert to_utf16_index("😀가", 1) == 2 and from_utf16_index("😀가", 3) == 2
    assert to_utf16_edit("😀 a", TextEdit(3, 3, "x")) == TextEdit(4, 4, "x")
```
Run: `.venv/bin/python -m pytest tests/dialect -q` — Expected: FAIL

- [x] **Step 2: 구현** — 위 Interfaces · 알고리즘 · 꼴. `app/dialect`는 DB · FastAPI를 들이지 않는다.
- [x] **Step 3: 통과 확인** — `pytest tests/dialect -q` · `ruff check app tests`
- [x] **Step 4: 설계 §6.2 고치기** — 블록 표지 행을 D1로(날짜와 함께, 지우지 않고), 표 행에 `<br>`(D2), 문서 머리 행에 칸 목록(D3), 장 · 조항 행에 단계 규칙(D4), 방언 밖 줄에 D5.
- [x] **Step 5: 커밋** — `feat(dialect): one parser for markers, merged tables, icons and the doc tree — 표지 · 병합 표 · 아이콘 · 문서 나무를 한 파서로`

## Task 4: 템플릿 규칙 · 조항 번호

브랜치 `feat/template-rules` · model sonnet

**Files:**
- Create: `app/templates/__init__.py` · `models.py` · `rules.py` · `numbering.py` · `service.py` · `router.py` · `defaults/sop.json` · `defaults/wi.json` · `alembic/versions/0003_template_rule_sets.py` · `tests/templates/__init__.py` · `test_rules.py` · `test_numbering.py` · `test_template_api.py`
- Modify: `app/main.py`(라우터, lifespan에서 `seed_default_rule_sets`) · `backend/CLAUDE.md`

**Interfaces:**
- Consumes: T3 `ParsedDocument` · `Issue` · `TextEdit` · `build_doc_tree`, T2 `require_sysadmin`
- Produces:
  - 표 `template_rule_sets`(`id` · `kind` str(20) · `version` int · `rules` JSON · `skeleton` JSON `{"en": str, "ko": str}` · `created_by` · `created_at`, 유일 `(kind, version)`). 활성 = 그 종류의 가장 큰 `version`
  - `SectionRule(key: str, names: Mapping[str, str], required: bool)` · `RuleSet(kind, front_matter_required: tuple[str, ...], front_matter_severity, sections: tuple[SectionRule, ...], sections_severity, numbering_severity)` · `RuleError(ValueError)`(`.path`)
  - `parse_rules(raw: Mapping[str, Any]) -> RuleSet` · `check_template(parsed, rules: RuleSet, *, lang: str, kind: str) -> list[Issue]`(번호 검사 포함) · `build_skeleton(skeleton: str, *, title: str, lang: str, kind: str, dept: str) -> str`(`{title}` · `{dept}`는 `json.dumps(…, ensure_ascii=False)` — YAML 큰따옴표 글, `{kind}` · `{lang}`은 그대로)
  - `read_clause_number(text: str) -> tuple[tuple[int, ...], bool, int] | None`(마디, 끝 점, 번호 글 길이 — `CLAUSE_NUMBER_RE = r"^(\d+(?:\.\d+)*)(\.?)(?=\s)"`) · `check_numbering(parsed, *, severity: Severity) -> list[Issue]` · `renumber_clauses(parsed) -> list[TextEdit]` · `PARAGRAPH_CLAUSE_MIN_DEPTH = 7`
  - `get_active_rule_set(session, kind) -> TemplateRuleSet | None` · `get_rule_set(session, rule_set_id) -> TemplateRuleSet` · `list_kinds(session) -> list[tuple[str, int]]` · `list_rule_sets(session)` · `create_rule_set_version(session, *, kind, rules, skeleton, actor) -> TemplateRuleSet` · `seed_default_rule_sets(session) -> None`(행이 없는 종류만 v1, `created_by="seed"`)
  - `GET /api/doc-kinds -> [{"kind", "version"}]` · `GET /api/templates/{kind} -> RuleSetOut{id, kind, version, rules, skeleton, created_by, created_at}` · `GET /api/admin/templates -> [RuleSetOut]` · `POST /api/admin/templates/{kind}/versions {rules, skeleton} -> RuleSetOut`(관리자, 422 `rules_invalid` + `path` · `message`. 행이 없는 종류면 그 종류의 v1 — 관리자가 종류를 더하는 길, `kind`는 `^[A-Z][A-Z0-9]{0,19}$`)

**규칙 JSON**(`defaults/sop.json` — 임시, 설계 §8-1 회사 템플릿이 오면 새 판. 장 이름은 sop-archivist `template_rules.py` `SOP_SECTION_NAMES`):
```json
{"rules": {"kind": "SOP",
  "front_matter": {"required": ["doc_no", "title", "rev"], "severity": "block"},
  "sections": {"severity": "block", "items": [
    {"key": "purpose", "names": {"en": "Purpose", "ko": "목적"}, "required": true},
    {"key": "scope", "names": {"en": "Scope", "ko": "적용 범위"}, "required": true},
    {"key": "definitions", "names": {"en": "Definitions", "ko": "용어 정의"}, "required": false},
    {"key": "responsibilities", "names": {"en": "Responsibilities", "ko": "책임"}, "required": true},
    {"key": "general_requirements", "names": {"en": "General Requirements", "ko": "일반 요구사항"}, "required": false},
    {"key": "procedures", "names": {"en": "Procedures", "ko": "절차"}, "required": true},
    {"key": "document_relationships", "names": {"en": "Document Relationships", "ko": "관련 문서"}, "required": false},
    {"key": "attachments", "names": {"en": "Attachments", "ko": "첨부"}, "required": false},
    {"key": "appendices", "names": {"en": "Appendices", "ko": "부록"}, "required": false}]},
  "numbering": {"severity": "block"}},
 "skeleton": {"en": "---\ndoc_no: \"\"\ntitle: {title}\ntype: {kind}\nlang: {lang}\nrev: \"\"\ndept: {dept}\n---\n\n# 1 Purpose\n\n# 2 Scope\n\n# 3 Responsibilities\n\n# 4 Procedures\n",
              "ko": "(같은 꼴, 장 이름 목적 · 적용 범위 · 책임 · 절차)"}}
```
`wi.json`: `front_matter` 같음, `sections.items: []`, `numbering` block, 뼈대 장 하나 `# 1 Instruction` / `# 1 작업 지시`.

**판정**(`check_template`):
- front matter: 필수 칸이 없거나 빈 글 → `front_matter_missing`(규칙 severity, 줄 0, `key`). `type`이 있고 `kind`와 다르면 `front_matter_type` block(`expected` · `found`), `lang`이 원문 언어와 다르면 `front_matter_lang` block.
- 장: `#` 제목에서 번호를 뗀 이름(casefold · 공백 접기)을 `names[lang]`과 맞춘다. 필수 장이 없으면 `section_missing`(`name`, 줄 0), 맞춘 장의 차례가 규칙 차례를 거스르는 제목마다 `section_order`(그 줄, `name`), 규칙에 없는 `#` 제목은 `section_extra` warn. `items`가 비면 보지 않는다.
- 번호(`check_numbering` — `check_template`이 `numbering_severity`로 부른다):
```
항목 = 번호로 시작하는 제목(1–6단계) + 7마디 이상 번호로 시작하는 문단(목록 항목 안은 아님), 문서 차례
prev = [], seen = set(); 항목마다 d = len(parts)
  제목이고 d != level → number_level_mismatch warn {level, depth}
  d > len(prev) + 1 → number_skip_level {found}
  아니면 expected = prev[:d-1] + [prev[d-1] + 1 if len(prev) >= d else 1]
       parts in seen → number_duplicate {found}   /   parts != expected → number_out_of_order {expected, found}
  seen.add(parts); prev = parts        # 틀린 번호에서 이어 센다 — 오류 하나가 줄줄이 번지지 않게
```
- `renumber_clauses`: 목표 마디 d = 제목은 `level`, 문단은 적힌 마디, 제목만 `len(counters) + 1`을 넘지 않게(적힌 마디가 `len(counters) + 1`보다 깊은 번호 문단은 그대로 두고 세지 않는다 — 줄이면 조항이 아니게 되어 겹친다, `number_skip_level`은 사람이 고친다). `counters = counters[:d]` 뒤 길이가 d면 끝을 +1, d-1이면 1을 붙인다. 번호 글(끝 점 꼴 유지)이 달라진 곳만 고침.

- [x] **Step 1: 실패하는 시험**

```python
def test_parse_rules_rejects():
    with pytest.raises(RuleError) as e:
        parse_rules(with_sections_severity("stop"))
    assert e.value.path == "sections.severity"        # 같은 꼴로: 중복 key → "sections.items[1].key", names에 ko 없음 → "sections.items[0].names"

def test_check_template_sections():   # ko: "# 1 목적 / # 2 책임 / # 3 적용 범위 / # 4 절차 / # 5 기타"
    issues = codes(check_template(parse_document(KO_ORDER_WRONG), SOP_RULES, lang="ko", kind="SOP"))
    assert ("section_order", "block", 4) in issues and ("section_extra", "warn", 8) in issues
    assert ("section_missing", "block", 0) in codes(check_template(parse_document(KO_NO_PROCEDURES), SOP_RULES, lang="ko", kind="SOP"))

def test_check_template_front_matter():   # doc_no 없음 → front_matter_missing {key: doc_no}, type WI → front_matter_type, lang en → front_matter_lang

def test_numbering_flags():
    src = "# 1 A\n\n## 1.1 B\n\n## 1.3 C\n\n## 1.3 D\n\n# 3 E\n"
    assert [(i.code, i.line, dict(i.args)) for i in check_numbering(parse_document(src), severity="block")] == [
        ("number_out_of_order", 4, {"expected": "1.2", "found": "1.3"}),
        ("number_duplicate", 6, {"found": "1.3"}),
        ("number_out_of_order", 8, {"expected": "2", "found": "3"})]

def test_renumber_fixes_and_keeps_markers():
    src = "# 1 A {#b-a001}\n\n## 1.1 B {#b-a002}\n\n## 1.3. C {#b-a003}\n\n# 3 E {#b-a004}\n"
    assert apply_edits(src, renumber_clauses(parse_document(src))) == \
        "# 1 A {#b-a001}\n\n## 1.1 B {#b-a002}\n\n## 1.2. C {#b-a003}\n\n# 2 E {#b-a004}\n"

def test_numbered_paragraph_depth_seven():   # "###### 1.1.1.1.1.1 F" 밑 문단 "1.1.1.1.1.1.1 a", "1.1.1.1.1.1.3 b" → number_out_of_order expected "1.1.1.1.1.1.2"

def test_build_skeleton_quotes_title():
    out = build_skeleton(SOP_SKELETON_EN, title='Weighing: "raw"', lang="en", kind="SOP", dept="")
    assert parse_document(out).front_matter["title"] == 'Weighing: "raw"'

def test_seed_is_idempotent(client):      # lifespan + 한 번 더 seed → list_kinds == [("SOP", 1), ("WI", 1)]
def test_admin_new_version(client, sysadmin):   # dev.admin → 201 version 2 · GET /api/templates/SOP version 2 · qa.member 403 not_admin · 틀린 규칙 422 rules_invalid path
```
- [x] **Step 2: 구현** · **Step 3: 통과 확인**(전체 `pytest -q -n auto` · ruff)
- [x] **Step 4: 커밋** — `feat(templates): rule sets with section, front matter and clause number checks — 장 · 머리 칸 · 조항 번호 검사 규칙 묶음`

## Task 5: 문서 · 판 · 원문 · 저장 기록

브랜치 `feat/documents` · model opus

**Files:**
- Create: `app/text_input.py` · `app/documents/__init__.py` · `models.py` · `schemas.py` · `service.py` · `router.py` · `alembic/versions/0004_documents.py` · `tests/documents/__init__.py` · `test_documents_api.py` · `test_save.py` · `test_snapshots.py` · `test_author.py`
- Modify: `app/main.py` · `backend/CLAUDE.md`

**Interfaces:**
- Consumes: T2 `get_current_user` · `is_sysadmin` · `get_active_employee` · `list_departments`, T3 `normalize_source` · `parse_document` · `ensure_block_ids` · `apply_edits` · `to_utf16_edit`, T4 `get_active_rule_set` · `build_skeleton`
- Produces:
  - `text_input.py`: `has_unstorable_char(text: str) -> bool`(NUL · 짝 없는 서로게이트) · `StoredText = Annotated[str, AfterValidator(…)]`(걸리면 422) · `MAX_SOURCE_CHARS = 500_000`
  - 표(시각은 tz-aware, FK는 `ON DELETE CASCADE` — `rule_set_id`만 빼고(참조일 뿐, 2026-12-21 T5 검토)):
    - `documents`: `id` · `kind` str(20) · `dept_code` str(100)? · `doc_no` str(100)? · `title` str(300) · `created_by` · `created_at`
    - `revisions`: `id` · `document_id` · `seq`(유일 `(document_id, seq)`) · `state` CHECK `draft|frozen|published` · `rule_set_id` FK `template_rule_sets` · `rev_label` str(50)? · `created_by` · `created_at` · `frozen_at`? · `frozen_by`? · `published_at`? · `approved_on` Date? · `effective_on` Date?
    - `revision_sources`: `id` · `revision_id` · `lang` CHECK `ko|en`(유일 `(revision_id, lang)`) · `source` Text · `version` int(1부터) · `author_login` · `updated_by` · `updated_at`
    - `source_snapshots`: `id` · `source_id` · `version` · `source` Text · `reason` CHECK `created|autosave|restore|author|freeze` · `saved_by` · `saved_at`(색인 `(source_id, saved_at)`) · `window_started_at`?(autosave 창 시작 — 처음 만들 때만 정한다)
    - `revision_events`: `id` · `revision_id` · `kind` CHECK `created|author|restore|freeze|unfreeze|publish` · `actor` · `at` · `payload` JSON(원문 글 금지)
  - 서비스(`Lang = Literal["ko", "en"]`, `SNAPSHOT_COALESCE = timedelta(minutes=10)`):
    ```python
    @dataclass(frozen=True) class SaveResult: version: int; source: str; id_edits: list[TextEdit]; saved_at: datetime
    async def create_document(session, *, actor, kind, lang: Lang, title, dept_code: str | None) -> tuple[Document, Revision]
    async def list_documents(session, *, q: str | None, kind: str | None) -> list[DocumentRow]     # 문서마다 마지막 판, updated_at 내림차순
    async def load_document(session, document_id) -> Document            # 404 document_not_found
    async def load_revision(session, revision_id) -> Revision             # 404 revision_not_found
    async def load_source(session, revision_id, lang) -> RevisionSource   # 404 source_not_found
    def can_write_source(revision: Revision, source: RevisionSource, login_id: str) -> bool   # 판정 한 곳: draft이고 작성자
    async def save_source(session, *, revision_id, lang, actor, source: str, base_version: int) -> SaveResult
    async def change_author(session, *, revision_id, lang, actor, new_author: str) -> RevisionSource
    async def list_snapshots(session, *, revision_id, lang) -> list[SourceSnapshot]
    async def load_snapshot(session, snapshot_id) -> SourceSnapshot       # 404 snapshot_not_found
    async def restore_snapshot(session, *, revision_id, lang, actor, snapshot_id, base_version) -> SaveResult
    async def record_event(session, revision_id, kind, actor, payload: Mapping[str, Any]) -> None
    ```
  - API(읽기는 로그인한 누구나 — D10):
    - `POST /api/documents` `CreateDocumentIn{kind, lang, title: StoredText 1..300, dept_code?}` → 201 `{document_id, revision_id}` (422 `kind_unknown` · `unknown_department`)
    - `GET /api/documents?q=&kind=` → `[DocumentRowOut{id, doc_no, title, kind, dept_code, revision: {id, seq, state, rev, authors: [{lang, login_id, name}], updated_at}}]`
    - `GET /api/documents/{id}` → `DocumentOut{…, revisions: [RevisionOut]}` · `GET /api/revisions/{rid}` → `RevisionOut{id, document: {id, doc_no, title, kind}, seq, state, rev, rule_set: {id, version}, frozen_at, published_at, approved_on, effective_on, sources: [SourceMetaOut{lang, version, author_login, author_name, updated_at, updated_by}]}`
    - `GET /api/revisions/{rid}/sources/{lang}` → `SourceOut{lang, source, version, author_login, author_name, updated_at, can_write}`
    - `PUT /api/revisions/{rid}/sources/{lang}` `{source: StoredText ≤ MAX_SOURCE_CHARS, base_version ≥ 1}` → `SaveSourceOut{version, id_edits: [TextEditOut], saved_at}` — `id_edits`는 **보낸 글(CRLF를 바꾼 뒤) 기준 UTF-16**
    - `PUT /api/revisions/{rid}/sources/{lang}/author {login_id}` → `SourceMetaOut`
    - `GET /api/revisions/{rid}/sources/{lang}/snapshots` → `[SnapshotOut{id, version, reason, saved_by, saved_at}]` · `GET /api/snapshots/{sid}` → `{…, source}` · `POST /api/revisions/{rid}/sources/{lang}/restore {snapshot_id, base_version}` → `SaveSourceOut`
    - `GET /api/revisions/{rid}/events` → `[EventOut{kind, actor, at, payload}]`

**저장 차례**(`save_source` — 이 차례가 판정이다):
```
1 normalize_source   2 판 · 원문 읽기(PG는 FOR UPDATE)
3 state != draft → 409 revision_not_draft / 작성자 아님 → 403 not_author / version != base → 409 version_conflict {current_version}
4 parsed = parse_document(글); edits = ensure_block_ids(parsed); 최종 = apply_edits(글, edits)
5 UPDATE … SET source, version = base + 1 WHERE id = ? AND version = base — 0행이면 409 version_conflict
6 저장 기록: 이 사람의 마지막 autosave 기록의 window_started_at이 now - 10분보다 뒤면 그 행을 덮고(source · version · saved_at = now, window_started_at은 그대로), 아니면 autosave 새 행(window_started_at = now)
7 사본: revision.rev_label = fm.rev or None, 이 판이 문서의 마지막 판이면 document.doc_no = fm.doc_no or None · title = fm.title[:300]
8 commit → SaveResult(id_edits = edits)
```
`create_document`: 활성 규칙(없으면 422 `kind_unknown`)의 뼈대 → `build_skeleton` → 표지 달기 → 판 1(draft) · 원문(작성자 = actor) · 기록 `created` · 사건 `created`. `change_author`: draft만(409 `revision_not_draft`), 지금 작성자나 관리자만(403 `not_author`), 활성 직원만(422 `unknown_employee`), 바꾸기 전 기록 `author`, 사건 `author {from, to}`. `restore_snapshot`: 저장과 같은 가드, 지금 글을 기록 `restore`로 먼저 남기고 그 기록의 글로 저장 차례 4부터, 사건 `restore {snapshot_id}`.

- [x] **Step 1: 실패하는 시험**

```python
def test_create_document_from_skeleton(client):
    ids = post_doc(client, "qa.member", kind="SOP", lang="ko", title="원료 칭량", dept_code="TEAM-QA1")
    src = get_source(client, ids, "qa.member")
    assert (src["version"], src["author_login"], src["can_write"]) == (1, "qa.member", True)
    parsed = parse_document(src["source"])
    assert parsed.front_matter["title"] == "원료 칭량" and ensure_block_ids(parsed) == []
    assert list_docs(client)[0]["revision"]["state"] == "draft"

def test_create_rejects_unknown_kind_and_department(client):   # 422 kind_unknown, 422 unknown_department

def test_save_only_by_author(client):
    r = put_source(client, ids, "prod.member", SRC, base=1)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "not_author"
    assert get_source(client, ids, "prod.member")["can_write"] is False

def test_save_conflict(client):
    assert put_source(client, ids, "qa.member", SRC, base=1).json()["version"] == 2
    r = put_source(client, ids, "qa.member", SRC, base=1)
    assert r.status_code == 409 and r.json()["detail"] == {"code": "version_conflict", "current_version": 2}

def test_save_returns_utf16_id_edits(client):
    sent = FRONT + "😀 새 문단\n"
    edits = put_source(client, ids, "qa.member", sent, base=1).json()["id_edits"]
    assert apply_utf16_edits(sent, edits) == get_source(client, ids, "qa.member")["source"]   # 도우미: utf-16-le로 바꿔 고침을 얹는다
    assert edits[0]["start"] == utf16_len(sent.rstrip("\n"))

def test_save_dedupes_copied_ids(client):   # Review Focus 2
    saved = save_and_read(client, ids, FRONT + "가 {#b-aaaa}\n\n가 {#b-aaaa}\n")
    markers = re.findall(r"\{#(b-[a-z0-9]+)\}", saved)
    assert saved.count("{#b-aaaa}") == 1 and len(markers) == len(set(markers))

def test_save_rejects_unstorable(client):   # "\u0000" → 422, 본문 '{"source": "\\\ud800", "base_version": 1}' → 422, 500_001자 → 422

def test_save_updates_list_caches(client):  # fm doc_no "SOP-QA-001" · rev "4" → 목록 doc_no · revision.rev

def test_snapshots_coalesce(client, monkeypatch):   # service.now를 t0, t0+5분, t0+9분, t0+11분으로 → autosave 기록 1, 1, 1, 2(창은 첫 기록부터 고정) · t0, t0+5분, t0+16분 → 1, 1, 2 (created 1 따로)

def test_restore_snapshot(client):   # created 기록으로 되돌리면 글이 처음과 같고 version +1, reason restore 기록이 되돌리기 전 글을 갖는다

def test_change_author(client, sysadmin):
    # qa.member → qa.lead: qa.member 저장 403, qa.lead 200 / prod.member가 바꾸기 403 / dev.admin(관리자) 200
    # 없는 사람 422 unknown_employee / 사건 kind "author" payload {"from": "qa.member", "to": "qa.lead"}

def test_validation_error_hides_input(client):   # title 400자 → 422 detail 항목 키가 {"type", "loc", "msg"}뿐
```
- [x] **Step 2: 구현** — 리비전 `0004`(CHECK 제약 이름 · FK cascade를 생성물에서 확인)
- [x] **Step 3: 통과 확인** — 전체 `pytest -q -n auto` · ruff
- [x] **Step 4: 커밋** — `feat(documents): documents, revisions and per-language sources with optimistic saves — 문서 · 판 · 언어별 원문과 낙관적 저장`

## Task 6: 아이콘 사전 · 그림 자산

브랜치 `feat/icons-assets` · model sonnet

**Files:**
- Create: `app/media/__init__.py` · `images.py` · `models.py` · `icons.py` · `assets.py` · `router.py` · `alembic/versions/0005_icons_assets.py` · `tests/images.py`(`make_png(width=1, height=1) -> bytes` — zlib · struct, Pillow 없이) · `tests/media/__init__.py` · `test_images.py` · `test_icons_api.py` · `test_assets_api.py`
- Modify: `app/main.py` · `backend/CLAUDE.md`

**Interfaces:**
- Consumes: T3 `IconView` · `ICON_KEY_PATTERN`(키 정규식은 이것 하나), T5 `load_document` · 원문 표, T2 `require_sysadmin`
- Produces:
  - `images.py`: `sniff_image(data: bytes) -> str | None`(PNG `\x89PNG\r\n\x1a\n` · JPEG `\xff\xd8\xff` · SVG = UTF-8로 읽히고 앞 1,024자 안에 `<svg`, `<!DOCTYPE` · `<!ENTITY`가 있으면 거절) · `MAX_ICON_BYTES = 512 * 1024` · `MAX_ASSET_BYTES = 10 * 1024 * 1024` · `ICON_TYPES = {"image/png", "image/svg+xml"}` · `ASSET_TYPES = ICON_TYPES | {"image/jpeg"}` · `IMAGE_HEADERS = {"Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:", "X-Content-Type-Options": "nosniff"}`
  - 표 `icons`(`key` str(40) PK · `name_ko` · `name_en` str(200) · `media_type` · `image` LargeBinary · `sha256` · `status` CHECK `provisional|official|merged` · `merged_into` FK `icons.key`? · `created_by` · `created_at` · `decided_by`? · `decided_at`?) · `assets`(`id` str(10) PK `a-` + 8자 · `document_id` FK CASCADE · `filename` str(255) · `media_type` · `data` LargeBinary · `sha256` · `size` · `created_by` · `created_at`)
  - `list_icons(session) -> list[Icon]` · `register_icon(session, *, actor, key, name_ko, name_en, data: bytes) -> Icon`(422 `icon_key_invalid` · `image_invalid`, 409 `icon_exists`, 413 `file_too_large`) · `promote_icon(session, *, actor, key) -> Icon`(provisional만, 409 `icon_not_provisional`) · `merge_icon(session, *, actor, key, into) -> Icon`(422 `icon_merge_self`, `into`가 official이 아니면 409 `icon_not_official`, `key`로 합쳐져 있던 아이콘도 `into`를 가리키게) · `load_icon_views(session, lang: str) -> dict[str, IconView]`(merged는 끝의 official로, 이름은 그 언어) · `read_icon_image(session, key) -> tuple[str, bytes]`(merged면 끝의 그림)
  - `generate_asset_id() -> str` · `create_asset(session, *, actor, document_id, filename, data) -> Asset`(그 문서 draft 판 원문의 작성자만, 403 `not_author`) · `load_asset_ids(session, document_id) -> set[str]` · `read_asset(session, asset_id) -> Asset`(404 `asset_not_found`)
  - API: `GET /api/icons -> [IconOut{key, name_ko, name_en, status, merged_into, created_by}]` · `POST /api/icons`(multipart `key` · `name_ko` · `name_en` · `file`) → 201 `IconOut` · `GET /api/icons/{key}/image` · `POST /api/admin/icons/{key}/promote` · `POST /api/admin/icons/{key}/merge {into}` · `POST /api/documents/{document_id}/assets`(multipart `file`) → 201 `AssetOut{id, media_type, filename, size}` · `GET /api/assets/{asset_id}`. 그림 응답에는 `IMAGE_HEADERS`. 올린 파일은 한도 + 1바이트까지만 읽는다.

- [x] **Step 1: 실패하는 시험**

```python
def test_sniff_image():
    assert sniff_image(make_png()) == "image/png" and sniff_image(b"<svg xmlns='http://www.w3.org/2000/svg'/>") == "image/svg+xml"
    assert sniff_image(b"hello") is None and sniff_image(b"<!DOCTYPE svg [<!ENTITY x 'y'>]><svg/>") is None

def test_register_icon_is_provisional(client):   # qa.member가 goggles 등록 → 201 status "provisional"
def test_icon_key_rules(client):                 # "Goggles" → 422 icon_key_invalid, 같은 키 두 번 → 409 icon_exists, 글 파일 → 422 image_invalid, 512 KiB + 1 → 413 file_too_large
def test_promote_requires_admin(client, sysadmin):   # qa.member 403 not_admin, dev.admin 200 official, 두 번째 409 icon_not_provisional

def test_merge_resolves_alias(client, sysadmin):
    # a(provisional) → b(official)로 합치고, 그 뒤 b를 c(official)로 합친다
    views = load_views(client)
    assert (views["a"].resolved_key, views["a"].status) == ("c", "merged") and views["b"].resolved_key == "c"
    # provisional로 합치기 → 409 icon_not_official, 자기 자신 → 422 icon_merge_self

def test_asset_upload_by_author_only(client):    # 작성자 201 id "a-" + 8자, prod.member 403 not_author, 10 MiB + 1 → 413
def test_images_served_sandboxed(client):        # GET 아이콘 · 자산 → Content-Security-Policy에 "sandbox", X-Content-Type-Options "nosniff"
```
- [x] **Step 2: 구현** · **Step 3: 통과 확인**(전체 · ruff) · **Step 4: 커밋** — `feat(media): icon dictionary with provisional icons and document image assets — 임시 아이콘이 있는 아이콘 사전과 문서 그림 자산`

## Task 7: 미리보기 · 검사 · 번호 · 표 API

브랜치 `feat/preview-checks` · model sonnet

**Files:**
- Create: `app/checks/__init__.py` · `collect.py` · `router.py` · `tests/synthetic.py` · `tests/checks/__init__.py` · `test_collect.py` · `test_preview_api.py`
- Modify: `app/main.py` · `backend/CLAUDE.md`

**Interfaces:**
- Consumes: T3 전부, T4 `parse_rules` · `check_template` · `renumber_clauses` · `get_rule_set`, T5 `load_revision` · `text_input`, T6 `load_icon_views` · `load_asset_ids`
- Produces:
  ```python
  def check_icons(tree: DocTree, icons: Mapping[str, IconView], source: str) -> list[Issue]
      # 사전에 없음 → Issue("icon_unknown", "block", 줄, {"key"}), provisional → icon_provisional warn,
      # merged → icon_merged warn {"key", "into"} + fix = 원문의 ":icon[<key>]"를 모두 ":icon[<into>]"로 (키마다 이슈 하나, 첫 자리 줄)
  def check_assets(tree: DocTree, asset_ids: AbstractSet[str]) -> list[Issue]      # Issue("asset_missing", "block", 줄, {"asset"})
  def collect_checks(parsed: ParsedDocument, tree: DocTree, *, lang, kind, rules: RuleSet, icons, asset_ids) -> list[Issue]
      # check_dialect + check_template + check_icons + check_assets (T8이 check_glyphs를 더한다), 정렬: (line, block 먼저, code)
  @dataclass(frozen=True) class SourceContext: lang: str; kind: str; rules: RuleSet; icons: Mapping[str, IconView]; asset_ids: AbstractSet[str]
  async def load_source_context(session, revision: Revision, lang: str) -> SourceContext   # 규칙은 판의 rule_set_id(옛 판은 옛 규칙)
  @dataclass(frozen=True) class PreviewResult: source: str; html: str; issues: list[Issue]; blocks: tuple[BlockRef, ...]
  def preview_source(source: str, ctx: SourceContext) -> PreviewResult
  def build_long_source(chars: int = 200_000) -> str     # tests/synthetic.py — 합성 SOP(장 · 조항 · 문단 · 병합 표 10×6 · 아이콘), T8도 쓴다
  ```
  - `POST /api/revisions/{rid}/preview {lang, source: StoredText ≤ MAX}` → `PreviewOut{html, checks: [IssueOut], blocks: [BlockOut{id, kind, line_start, line_end}]}` — 읽을 수 있는 누구나(저장하지 않는다)
  - `POST /api/revisions/{rid}/renumber {lang, source}` → `{edits: [TextEditOut]}`
  - `POST /api/dialect/tables/parse {markdown ≤ 100,000자}` → `{grid: GridOut, issues: [IssueOut]}`(표 하나 — 앞의 표지 줄은 된다, 아니면 422 `not_a_table`) · `POST /api/dialect/tables/format {grids: [GridIn] ≤ 50}` → `{markdown: [str]}`(`validate_grid`가 걸리면 422 `grid_invalid`)
  - `IssueOut{code, severity, line, args, block_id, fix: [TextEditOut]}` · `GridOut`/`GridIn{aligns, header_rows, rows: [[{text, colspan, rowspan, covered}]]}` — 모든 위치는 요청 글 기준 UTF-16

- [x] **Step 1: 실패하는 시험**

```python
def test_collect_orders_and_combines():   # 사전에 없는 아이콘 · 빠진 장 · 원시 HTML → (line, severity) 차례
def test_icon_checks():
    issues = check_icons(tree_of(":icon[old] 와 :icon[old]\n"), {"old": IconView("old", "new", "merged", "옛")}, SRC)
    assert issues[0].code == "icon_merged" and apply_edits(SRC, issues[0].fix) == ":icon[new] 와 :icon[new]\n"
def test_asset_missing():                  # ![x](asset:a-zzzzzzzz) 를 올리지 않았으면 asset_missing block
def test_preview_api(client):              # html에 data-block-id, blocks의 id 목록, checks에 section_missing
def test_renumber_api_utf16(client):       # 제목 앞 "😀" — edits 위치가 UTF-16
def test_tables_api_round_trip(client):    # 병합 표 parse → format → parse의 grid가 같다
def test_tables_format_rejects_invalid_grid(client):   # 줄 길이가 다르면 422 grid_invalid

@pytest.mark.slow
def test_preview_long_document_fast(client):   # Review Focus 4
    source = build_long_source(200_000)
    started = time.perf_counter()
    assert preview(client, source).status_code == 200 and time.perf_counter() - started < 2.0

def test_preview_rejects_oversize(client):     # 500_001자 → 422
```
- [x] **Step 2: 구현** · **Step 3: 통과 확인**(전체 · ruff, `-m slow`도 한 번) · **Step 4: 커밋** — `feat(checks): preview, checks, renumber and table grid endpoints — 미리보기 · 검사 · 번호 다시 매기기 · 표 격자 API`

## Task 8: PDF

브랜치 `feat/pdf` · model opus

**Files:**
- Create: `app/pdf/__init__.py` · `build.py` · `glyphs.py` · `models.py` · `service.py` · `router.py` · `styles/lib.typ` · `styles/sop.typ` · `styles/wi.typ` · `fonts/NanumGothic-Regular.ttf` · `fonts/NanumGothic-Bold.ttf` · `fonts/NotoSansKR-Variable.ttf` · `fonts/OFL-NanumGothic.txt` · `fonts/OFL-NotoSansKR.txt` · `font_coverage.json` · `backend/scripts/__init__.py` · `scripts/build_font_coverage.py` · `alembic/versions/0006_revision_pdfs.py` · `tests/pdf/__init__.py` · `test_glyphs.py` · `test_pdf_build.py` · `test_pdf_api.py`
- Modify: `requirements.txt`(+`typst==0.15.2`) · `requirements-dev.txt`(+`pypdf==7.4.2` · `fonttools==4.69.1`) · `app/checks/collect.py`(+`check_glyphs`) · `app/main.py` · `backend/CLAUDE.md` · 설계 §6.8(글꼴 줄 — D7, 날짜와 함께)

글꼴 들이기(개발 맥에서 한 번 — 빌드 때 받지 않는다):
```bash
F=backend/app/pdf/fonts
cp ~/Documents/sop-archivist/backend/app/sop/assets/fonts/NanumGothic-Regular.ttf $F/
cp ~/Documents/sop-archivist/backend/app/sop/assets/fonts/OFL.txt $F/OFL-NanumGothic.txt
curl -fsSL -o $F/NanumGothic-Bold.ttf https://github.com/google/fonts/raw/main/ofl/nanumgothic/NanumGothic-Bold.ttf
curl -fsSL -o $F/NotoSansKR-Variable.ttf "https://github.com/google/fonts/raw/main/ofl/notosanskr/NotoSansKR%5Bwght%5D.ttf"
curl -fsSL -o $F/OFL-NotoSansKR.txt https://github.com/google/fonts/raw/main/ofl/notosanskr/OFL.txt
```

**Interfaces:**
- Consumes: T3 `build_doc_tree` · `iter_text_nodes`, T5 판 · 원문, T6 `load_icon_views` · `read_icon_image` · `read_asset`, T7 `collect_checks` · `tests/synthetic.build_long_source`
- Produces:
  ```python
  FONT_DIR: Path; STYLE_DIR: Path
  PDF_MAX_CONCURRENCY = 2            # 동시 조판 수 — 단일 워커 CPU, 넘으면 차례를 기다린다
  def load_font_coverage() -> frozenset[int]          # font_coverage.json(맞붙은 [시작, 끝] 목록), lru_cache
  def check_glyphs(tree: DocTree) -> list[Issue]      # 덮지 못하는 글자마다 첫 자리 하나: Issue("glyph_missing", "block", 줄, {"char": "𝄞", "code": "U+1D11E"}), \t \n \v \f \r · 구분 글자(Zs · Zl · Zp) · 서식 글자(Cf) · 이체 선택자만 보지 않는다 — 그 밖의 제어 글자(Cc)는 Typst가 빈 네모로 찍어 같은 이슈로 알린다(2026-12-21 T8 검토)
  def build_pdf(tree: DocTree, *, kind: str, draft: bool, files: Mapping[str, tuple[str, bytes]]) -> bytes
      # 동기 — 임시 폴더에 styles · doc.json · files/를 쓰고 typst.compile(main, root=폴더, font_paths=[FONT_DIR], ignore_system_fonts=True)
      # files 열쇠: "asset:<id>" · "icon:<원문 키>" → (확장자, 바이트)
  @dataclass(frozen=True) class RenderedPdf: data: bytes; filename: str; draft: bool
  async def render_revision_pdf(session, *, revision_id: int, lang: str) -> RenderedPdf   # 얼린 · 발행 판은 보관본, 초안은 asyncio.to_thread(build_pdf) — 세마포어 안에서
  async def store_revision_pdf(session, *, revision_id: int, lang: str, data: bytes, actor: str) -> None   # T14 얼림이 부른다
  async def load_stored_pdf(session, *, revision_id: int, lang: str) -> bytes | None
  def build_pdf_filename(meta: Mapping[str, str], lang: str, draft: bool) -> str   # "SOP-QA-001_Rev4_ko.pdf", 초안 "…_ko_DRAFT.pdf", doc_no 없으면 "document"
  # scripts/build_font_coverage.py
  def compute_font_coverage(font_dir: Path) -> list[list[int]]   # 모든 *.ttf cmap의 합집합을 맞붙은 구간으로
  ```
  - 표 `revision_pdfs`(`id` · `revision_id` FK CASCADE · `lang` · `data` LargeBinary · `sha256` · `created_by` · `created_at`, 유일 `(revision_id, lang)`)
  - `GET /api/revisions/{rid}/pdf?lang=ko` → `application/pdf`, `Content-Disposition: attachment; filename*=UTF-8''<이름>`. Typst 오류(`typst.TypstError` · `RuntimeError`)는 로그에 예외 이름 · 판 id만 남기고 422 `pdf_failed`.

**인쇄 꼴 계약**(각 `.typ` 머리에 "임시 인쇄 꼴 — 회사 템플릿 원본(설계 §8-1)이 오면 이 파일을 바꾼다"):
- `<kind 소문자>.typ`가 `#let data = json("doc.json")`(`{"tree": DocTree, "draft": bool, "files": {"asset:a-…": "files/a-….png", "icon:goggles": "files/icon-goggles.svg"}}`)을 읽고 `#import "lib.typ": render-blocks`.
- 쪽: A4, 여백 20mm(위 30mm), 머리 3칸 표 `doc_no | title | "Rev. " + rev`(선 0.5pt), 바닥 가운데 `<쪽> / <전체>`. 글: `set text(font: ("NanumGothic", "Noto Sans KR"), fallback: false, size: 10pt, lang: tree.lang)`. 초안이면 `set page(background: rotate(-45deg, text(72pt, fill: luma(88%))[DRAFT]))`. `set document(title: meta.title)`.
- `lib.typ` `render-blocks(blocks, files)` · `render-inlines(nodes, files)`가 T3 나무 꼴을 그대로 옮긴다 — 표 `table(columns: n, table.header(..), ..)` + `table.cell(colspan:, rowspan:)`, 아이콘 `box(height: 1em, baseline: 15%, image(path))`(파일이 없으면 `[key]` 글), 그림 `figure(image(path, width: 80%), caption: …, numbering: none)`, 상자 `block(stroke: (left: 2pt + luma(60%)), inset: 6pt)[#strong(label) …]`, 흐름도 "[flowchart — 4단계]" 상자 + 원문, 코드 `raw(v, block: true)`(글꼴 `("DejaVu Sans Mono", "NanumGothic", "Noto Sans KR")`), `raw` · `soft` = 글 · 빈칸, `br` = `linebreak()`, 링크 `link(href)[…]`(href가 null이면 글만).

- [x] **Step 1: 글꼴 들이기와 덮는 글자 표** — 위 명령 → `.venv/bin/python -m scripts.build_font_coverage` → `font_coverage.json`
- [x] **Step 2: 실패하는 시험**

```python
def test_font_coverage_file_matches_fonts():
    assert compute_font_coverage(FONT_DIR) == json.loads((PDF_DIR / "font_coverage.json").read_text())

def test_glyph_check_flags_uncovered():   # Review Focus 3
    assert [(i.code, i.line, dict(i.args)) for i in check_glyphs(tree_of("음표 𝄞\n"))] == [("glyph_missing", 0, {"char": "𝄞", "code": "U+1D11E"})]
    assert check_glyphs(tree_of("25℃ 10㎖ 5㎎ μ ① é ≒\n")) == []

def test_pdf_prints_gmp_symbols():        # Review Focus 3
    text = pdf_text(build_pdf(tree_of(FRONT + "온도 25℃ ± 2℃, 10㎖, 5㎎, μ, ①, é\n"), kind="SOP", draft=False, files={}))
    assert all(c in text for c in "℃±㎖㎎μ①é") and "\x00" not in text

def test_pdf_draft_header_and_watermark(client):   # fm doc_no SOP-QA-001 · rev 4 · 본문 "원료 칭량" 저장 → GET pdf
    r = client.get(f"/api/revisions/{rid}/pdf", params={"lang": "ko"}, headers=QA)
    page = pdf_text(r.content)
    assert r.headers["content-type"] == "application/pdf" and all(s in page for s in ["SOP-QA-001", "Rev. 4", "DRAFT", "원료 칭량"])
    assert "SOP-QA-001_Rev4_ko_DRAFT.pdf" in r.headers["content-disposition"]

def test_pdf_embeds_icons_and_assets(client):   # 아이콘(make_png) 등록 · 자산 올림 → 첫 쪽 page.images가 둘 이상
def test_pdf_invalid_merge_table():             # Review Focus 5 — 직사각형이 아닌 병합 표도 조판되고 칸 글이 모두 나온다

@pytest.mark.slow
def test_pdf_long_document():                   # Review Focus 4 — build_long_source(200_000) 조판 10초 안
def test_pdf_failure_is_422(client, monkeypatch):   # build_pdf가 typst.TypstError → 422 pdf_failed
```
- [x] **Step 3: 구현** — `collect_checks`에 `check_glyphs(tree)`를 더한다. · **Step 4: 통과 확인**(전체 · `-m slow` · ruff) · **Step 5: 설계 §6.8 글꼴 줄** · **Step 6: 커밋** — `feat(pdf): Typst PDF from the shared doc tree with covered fonts — 같은 문서 나무에서 Typst PDF, 글자를 덮는 글꼴`

## Task 9: frontend 뼈대

브랜치 `feat/frontend-skeleton` · model sonnet

**Files:**
- Create: `frontend/package.json`(`"name": "sop-md-editor-frontend"`, `"version": "0.1.0"`, scripts `dev: next dev -p 3787` · `build` · `start` · `lint: eslint` · `test: vitest run`) · `package-lock.json` · `next.config.ts`(`output: "standalone"`, `env.APP_VERSION`, `turbopack.root`, `/api/:path*` → `BACKEND_URL ?? "http://localhost:8787"`) · `tsconfig.json`(strict, `@/*`) · `eslint.config.mjs` · `postcss.config.mjs` · `vitest.config.ts` · `public/.gitkeep` · `src/app/layout.tsx` · `src/app/page.tsx`(임시 — T10이 바꾼다) · `src/app/globals.css` · `src/styles/tokens.css` · `src/app/fonts.ts` · `src/app/fonts/PretendardVariable.woff2` · `src/app/fonts/licenses/` · `src/lib/id.ts` · `clipboard.ts` · `api.ts`(오류 문구 `describeApiError` 포함 — `api-errors.ts`로 나누지 않음, 2026-12-21 T9 검토) · `auth-mode.ts` · `dev-auth.ts` · `i18n.tsx` · `i18n-messages.ts` · `use-me.ts` · `src/components/providers.tsx` · `top-bar.tsx` · `ui/button.tsx` · `ui/modal.tsx` · 시험 `src/lib/id.test.ts` · `api.test.ts` · `i18n-messages.test.ts` · `dev-auth.test.ts` · `frontend/CLAUDE.md`
- Modify: 루트 `CLAUDE.md`(Commands — frontend) · `README.md`
- 출처: sop-archivist `frontend/next.config.ts` · `eslint.config.mjs`(effect · 타이머 규칙만, 기준선 파일 없이 `src/lib/use-*.ts` · 시험만 허용) · `vitest.config.ts` · `src/lib/id.ts` · `clipboard.ts` · `auth-mode.ts` · `dev-auth.ts` · `src/styles/tokens.css`(색 · 글꼴 토큰만) · `src/app/fonts/`(Pretendard + 라이선스)

**Interfaces — Produces:**
```ts
export function genId(): string
export async function copyText(text: string): Promise<boolean>
export class ApiError extends Error { status: number; code: string | null; context: Record<string, unknown> }
export function setTokenSource(source: (() => Promise<string | null>) | null): void   // keycloak 모드에서 T17이 꽂는다
export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T>       // JSON, 204 → undefined, 실패 → ApiError({detail: {code, …}} 또는 {detail: string})
export async function apiFetchBlob(path: string, init?: RequestInit): Promise<{ blob: Blob; fileName: string | null }>   // Content-Disposition filename*
export function describeApiError(error: unknown, t: Translate): string    // rule.<code> 문구 → 없으면 status.<n> → network
export interface AuthModeInfo { mode: "dev" | "keycloak"; keycloakIssuer: string; keycloakClientId: string }
export async function fetchAuthMode(): Promise<AuthModeInfo>
export const LOCAL_USERS: readonly { loginId: string; name: string }[]     // backend DEV_USERS와 같은 값
export function readDevUser(): string; export function writeDevUser(loginId: string): void   // localStorage "smde.devUser", 기본 "dev.admin"
export type Lang = "en" | "ko"; export type Translate = (key: string, args?: Record<string, string | number>) => string
export function I18nProvider(props: { children: ReactNode }): ReactNode; export function useT(): Translate; export function useLang(): [Lang, (lang: Lang) => void]   // "smde.lang", 기본 "en"
export const MESSAGES: Record<Lang, Record<string, string>>
export interface Me { login_id: string; name: string; korean_name: string; department: string; is_sysadmin: boolean; auth_mode: "dev" | "keycloak" }
export function useMe(): { me: Me | null; error: unknown; reload: () => void }
```
- `apiFetch`: dev 모드면 `X-Dev-User: readDevUser()`, 토큰 소스가 있으면 `Authorization: Bearer`.
- 상단 막대(`top-bar-*` testid): 이름 `app.name`(가칭 "SOP Editor") · `APP_VERSION` · dev 모드 사용자 고르기 · 언어 · 내 이름.

- [x] **Step 1: 설치와 Next 16 문서 읽기** — `npm install` 뒤 `node_modules/next/dist/docs/`의 app router · layout · `next/font/local` 부분을 읽는다(sop-archivist `frontend/AGENTS.md` — 학습한 Next와 다르다). sop-archivist `docs/lessons/react-ts-patterns.md`도.
- [x] **Step 2: 실패하는 시험**

```ts
it("falls back without randomUUID", () => { vi.stubGlobal("crypto", { getRandomValues: webcrypto.getRandomValues.bind(webcrypto) }); expect(genId()).toMatch(/^[0-9a-f]{32}$/); });
it("sends the dev user and reads rule codes", async () => {
  mockFetch(409, { detail: { code: "version_conflict", current_version: 2 } });
  await expect(apiFetch("/api/x")).rejects.toMatchObject({ status: 409, code: "version_conflict", context: { current_version: 2 } });
  expect(lastRequest().headers.get("X-Dev-User")).toBe("dev.admin");
});
it("returns undefined for 204", ...); it("uses the token source when set", ...);
it("has the same keys in en and ko", () => { expect(Object.keys(MESSAGES.ko).sort()).toEqual(Object.keys(MESSAGES.en).sort()); });
it("round-trips the dev user", ...);
```
- [x] **Step 3: 구현** · **Step 4: 확인** — `npm run lint && npx tsc --noEmit -p tsconfig.json && npx vitest run && npm run build`(빌드 경고 0)
- [x] **Step 5: `frontend/CLAUDE.md`** — 역할 · 구조 · 불변식(판정 사본 금지 · effect는 공용 훅 · genId/copyText · testid · en/ko 한 쌍) · `@../rules/languages/typescript.md` · `@../rules/frontend/identifiers.md`. 루트 Commands · README에 `npm install && npm run dev`(:3787).
- [x] **Step 6: 커밋** — `feat(frontend): Next.js skeleton with dev auth, API client and en/ko messages — dev 인증 · API 클라이언트 · en/ko 문구를 갖춘 Next 뼈대`

## Task 10: 문서 목록 · 만들기 · 작성자 넘기기

브랜치 `feat/document-list` · model sonnet

**Files:**
- Create: `src/lib/api-documents.ts` · `src/lib/documents-model.ts` · `src/components/documents/document-list.tsx` · `new-document-modal.tsx` · `revision-list.tsx` · `author-change-modal.tsx` · `src/app/documents/[id]/page.tsx` · `src/lib/documents-model.test.ts`
- Modify: `src/app/page.tsx` · `src/lib/i18n-messages.ts` · `frontend/CLAUDE.md`

**Interfaces:**
- Consumes: T5 API 꼴 그대로(타입 이름 `DocumentRow` · `DocumentDetail` · `RevisionSummary` · `SourceMeta` · `SourceView` · `SaveSourceResult` · `TextEdit` · `Snapshot`), T2 직원 · 부서, T4 `/api/doc-kinds`
- Produces (`api-documents.ts` — T11 · T15가 쓴다): `type DocLang = "ko" | "en"`(문서 언어 — 화면 언어 `Lang`과 따로) · `listDocuments(params)` · `createDocument(input)` · `getDocument(id)` · `getRevision(rid)` · `getSource(rid, lang)` · `saveSource(rid, lang, body, signal?)` · `changeAuthor(rid, lang, loginId)` · `listSnapshots(rid, lang)` · `getSnapshot(sid)` · `restoreSnapshot(rid, lang, body)` · `listDocKinds()` · `listDepartments()` · `searchEmployees(q)`
- `documents-model.ts`: `buildCreateInput(form: NewDocumentForm): { input: CreateDocumentInput } | { error: "kind" | "lang" | "title" }`(언어 기본값 없음 — D21, 제목 앞뒤 공백 떼고 1..300) · `formatRevisionLabel(rev: RevisionSummary, t: Translate): string`("Rev. 4 · Draft", rev 없으면 "Rev. — · Draft") · `filterDocuments(rows, q): DocumentRow[]`(문서 번호 · 제목, 대소문자 없이)
- 화면: `/` 목록(`docs-list` · `docs-row-<id>` · 찾기 `docs-search` · `new-doc-open`) → 만들기 창(`new-doc-kind` · `new-doc-lang-ko` · `new-doc-lang-en` · `new-doc-title` · `new-doc-dept` · `new-doc-submit`) → 만들면 `/documents/<id>/revisions/<rid>`로. `/documents/[id]`: 머리(번호 · 제목 · 종류) · 판 목록(`revision-row-<rid>` — 상태 · Rev. · 날짜 · 언어별 작성자 · 열기) · 작성자 바꾸기(`author-change-<rid>-<lang>` → 직원 찾기 창, 지금 작성자나 관리자에게만 보인다 — 거절은 서버가 한다)

- [x] **Step 1: 실패하는 시험** — `buildCreateInput`(언어 안 고름 → `{error: "lang"}`, 공백 제목 → `{error: "title"}`), `formatRevisionLabel`, `filterDocuments`
- [x] **Step 2: 구현** · **Step 3: 확인**(lint · tsc · vitest · build) · **Step 4: 커밋** — `feat(documents-ui): document list, new document and author handover — 문서 목록 · 새 문서 · 작성자 넘기기`

## Task 11: 편집기 · 자동 저장 · 충돌 · 읽기 전용

브랜치 `feat/editor-autosave` · model opus

**Files:**
- Create: `src/lib/use-codemirror.ts` · `src/lib/cm-markers.ts` · `src/lib/editor-sync.ts` · `src/lib/autosave-model.ts` · `src/lib/use-autosave.ts` · `src/components/editor/source-editor.tsx` · `save-status.tsx` · `conflict-banner.tsx` · `src/app/documents/[id]/revisions/[rid]/page.tsx`(`?lang=ko|en` — 원문이 하나뿐이면 그 언어) · `src/lib/editor-sync.test.ts` · `src/lib/autosave-model.test.ts` · `backend/tests/test_invariants.py`
- Modify: `frontend/package.json`(+`codemirror 6.0.2` · `@codemirror/lang-markdown 6.5.3` · `@codemirror/view 6.44.3` · `@codemirror/state 6.7.6`) · `src/lib/i18n-messages.ts`(그때 `main`에 있는 모든 `raise_rule` · `Issue` 코드의 `rule.<code>` · `check.<code>` 문구, en · ko) · `frontend/CLAUDE.md`

**Interfaces:**
- Consumes: T10 `getSource` · `saveSource` · `SourceView` · `SaveSourceResult`, T5 저장 규칙(`id_edits` = 보낸 글 기준 UTF-16)
- Produces:
```ts
// editor-sync.ts — 서버가 단 표지를 그 사이 사용자가 친 글 위로 옮긴다
export function mapServerEdits(edits: readonly TextEdit[], sentLength: number, changesSinceSend: ChangeSet): ChangeSpec[]
  // edits는 보낸 글 기준. 그 뒤 바뀐 자리와 닿는(ChangeSet.touchesRange) 고침은 버리고(다음 저장에서 서버가 다시 단다),
  // 나머지는 changesSinceSend.mapPos(start, 1) · mapPos(end, -1)로 옮긴다. 오름차순 · 겹치지 않게
export const serverEditAnnotation: AnnotationType<true>   // 이 거래는 dirty · 되돌리기 기록에 넣지 않는다(Transaction.addToHistory.of(false))
// cm-markers.ts
export function blockMarkerExtension(): Extension        // {#b-…}를 Decoration.mark({class: "cm-block-marker"})로 흐리게 + EditorView.atomicRanges — 커서가 표지 안에 들어가지 않는다
// use-codemirror.ts
export function useCodeMirror(opts: { initial: string; readOnly: boolean; extensions: Extension[]; onDocChange: (update: ViewUpdate) => void }): { ref: RefCallback<HTMLDivElement>; view: EditorView | null }
// autosave-model.ts
export type SaveState = "idle" | "dirty" | "saving" | "saving-dirty" | "conflict" | "readonly" | "error"
export type SaveEvent = { type: "edit" } | { type: "send" } | { type: "saved"; version: number } | { type: "conflict"; currentVersion: number } | { type: "failed" } | { type: "readonly" }
export function nextSaveState(state: SaveState, event: SaveEvent): SaveState
export function shouldWarnOnLeave(state: SaveState): boolean     // dirty · saving · saving-dirty · error · conflict
export const AUTOSAVE_DELAY_MS = 3000   // 마지막 타자 뒤 기다림 — 줄이면 저장 기록 · 요청이 늘어난다
export const AUTOSAVE_RETRY_MS = 10000  // 실패 뒤 다시 시도 간격
// use-autosave.ts
export function useAutosave(opts: { revisionId: number; lang: DocLang; view: EditorView | null; initialVersion: number; canWrite: boolean }): { state: SaveState; savedAt: string | null; saveNow: () => void; currentVersion: number | null }
```
- 저장 흐름: 타자 → `dirty` → `AUTOSAVE_DELAY_MS` 조용하면 보냄(보낸 글 · 그때의 `ChangeSet.empty(len)`을 기억, 보내는 동안의 고침은 `changes.compose`로 쌓음) → 답 `id_edits`를 `mapServerEdits`로 얹음(`serverEditAnnotation`) → 그 사이 친 글이 있으면 `saving-dirty → dirty`로 다시. 한 번에 요청 하나. 탭이 숨으면(`visibilitychange`) 곧바로 보냄, `beforeunload`는 `shouldWarnOnLeave`. `Ctrl/Cmd+S` = `saveNow`.
- 충돌(409 `version_conflict`): 자동 저장을 멈추고 막대 `editor-conflict` — "다른 곳에서 고쳤습니다" + `editor-conflict-reload`(서버 글로 다시 열기, 내 글은 버림 — 확인 창) · `editor-conflict-copy`(내 글을 `copyText`). 403 · `can_write = false` · draft 아님 → `readonly`(편집기 읽기 전용 + 까닭 한 줄 `editor-readonly-reason`).
- 저장 상태 `editor-save-status`: Saved hh:mm · Saving… · Unsaved · Offline — retrying.
- `backend/tests/test_invariants.py`(Review Focus 밖, 규칙 "거절 코드 = 화면 문구"): `app/` 아래 `raise_rule(` 둘째 인자와 `Issue(` 첫 인자 글자를 AST로 모아, `frontend/src/lib/i18n-messages.ts`의 en · ko 두 쪽에 `rule.<code>` / `check.<code>`가 있는지 본다 — 빠지면 "add rule.<code> to frontend/src/lib/i18n-messages.ts (en and ko)".

- [x] **Step 1: 실패하는 시험**

```ts
it("maps server markers after text typed while saving", () => {
  const sent = "가\n\n나\n";
  const typed = ChangeSet.of([{ from: 0, insert: "앞 " }], sent.length);
  const out = mapServerEdits([{ start: 1, end: 1, text: " {#b-aaaa}" }], sent.length, typed);
  expect(applyChanges("앞 " + sent, out)).toBe("앞 가 {#b-aaaa}\n\n나\n");
});
it("drops a server edit that the user's later typing touched", () => {
  const typed = ChangeSet.of([{ from: 1, insert: "!" }], 5);
  expect(mapServerEdits([{ start: 1, end: 1, text: " {#b-aaaa}" }], 5, typed)).toEqual([]);
});
it("maps through UTF-16 positions with emoji", ...);
it("walks the save states", () => {
  expect(nextSaveState("idle", { type: "edit" })).toBe("dirty");
  expect(nextSaveState("saving", { type: "edit" })).toBe("saving-dirty");
  expect(nextSaveState("saving-dirty", { type: "saved", version: 3 })).toBe("dirty");
  expect(nextSaveState("saving", { type: "conflict", currentVersion: 4 })).toBe("conflict");
  expect(nextSaveState("conflict", { type: "edit" })).toBe("conflict");
  expect(shouldWarnOnLeave("saving-dirty")).toBe(true);
});
```
```python
def test_rule_codes_have_messages():   # 위 설명대로 — 처음엔 문구가 없어 FAIL
```
- [x] **Step 2: 구현** — 위 Interfaces. 편집기 화면 배치는 T12가 미리보기를 넣을 왼쪽 칸만 먼저.
- [x] **Step 3: 확인** — frontend lint · tsc · vitest · build, backend `pytest tests/test_invariants.py -q`
- [x] **Step 4: 커밋** — `feat(editor): CodeMirror source editor with autosave, conflicts and read-only — 자동 저장 · 충돌 · 읽기 전용을 갖춘 원문 편집기`

## Task 12: 미리보기 · 검사 칸 · PDF 받기

브랜치 `feat/editor-preview` · model opus

**Files:**
- Create: `src/lib/api-preview.ts` · `src/lib/use-preview.ts` · `src/lib/preview-html.ts` · `src/lib/use-media-blobs.ts` · `src/lib/scroll-sync-model.ts` · `src/lib/use-scroll-sync.ts` · `src/lib/check-model.ts` · `src/components/editor/preview-pane.tsx` · `check-panel.tsx` · `pdf-button.tsx` · `src/app/preview.css`(`md-*` 꼴) · 시험 `preview-html.test.ts` · `scroll-sync-model.test.ts` · `check-model.test.ts`
- Modify: `package.json`(+`dompurify 3.5.2`) · 편집 화면(두 칸) · `i18n-messages.ts`

**Interfaces:**
- Consumes: T7 `PreviewOut` · `IssueOut` · renumber, T8 `GET …/pdf`, T6 그림 주소, T11 `view` · `serverEditAnnotation`
- Produces:
```ts
export const PREVIEW_DELAY_MS = 400   // 마지막 타자 뒤 미리보기 요청 — 줄이면 서버 부하, 늘리면 늦게 보인다
export function usePreview(opts: { revisionId: number; lang: DocLang; view: EditorView | null }): { html: string; checks: Issue[]; blocks: BlockInfo[]; pending: boolean; error: unknown }
  // 요청마다 번호를 달고 늦게 온 옛 답은 버린다, 새 요청이 나가면 옛 요청을 AbortController로 끊는다
export function sanitizePreviewHtml(html: string): string
  // DOMPurify — 허용: 서버가 내는 태그 · class · data-line · data-block-id · data-icon-key · data-icon-status · data-asset-id · colspan · rowspan · style(text-align만) · href(http/https/mailto) · rel · target · alt
export function useMediaBlobs(root: HTMLElement | null, html: string): void
  // img[data-asset-id] · img.md-icon[data-icon-key]의 그림을 apiFetchBlob으로 받아 object URL을 꽂는다(keycloak 모드도 헤더 인증), 주소마다 한 번, 떠날 때 revoke
export interface Issue { code: string; severity: "block" | "warn"; line: number; args: Record<string, string | number>; block_id: string | null; fix: TextEdit[] }   // api-preview.ts — T7 IssueOut 그대로
export interface BlockInfo { id: string | null; kind: "heading" | "paragraph" | "table" | "fence"; line_start: number; line_end: number }
export interface LineAnchor { line: number; top: number }
export function findPreviewTop(anchors: readonly LineAnchor[], line: number): number   // 앞뒤 기준 사이를 줄 비율로
export function findSourceLine(anchors: readonly LineAnchor[], top: number): number
export function useScrollSync(view: EditorView | null, previewRoot: HTMLElement | null, html: string): void   // 한쪽을 굴리면 다른 쪽, 되먹임은 한 프레임 막는다
export function groupChecks(checks: readonly Issue[]): { block: Issue[]; warn: Issue[] }
export function describeCheck(issue: Issue, t: Translate): string   // check.<code> + args
```
- `src/app/preview.css`: 임시 아이콘 `.md-icon[data-icon-status="provisional"]`은 점선 테두리, 합쳐진 아이콘은 보통 모양(설계 §6.6 "다른 모양"), 빠진 그림 · 아이콘은 경고 색 상자.
- 화면: 왼쪽 원문 · 오른쪽 미리보기(`preview-pane`), 아래 검사 칸(`check-panel` — 막음 n · 경고 n, 줄 `check-item-<i>`을 누르면 그 줄로 커서 · 굴림, `fix`가 있으면 `check-fix-<i>` — 미리보기를 보낸 글 이후 고친 것은 T11 `mapServerEdits`와 같은 방식으로 옮겨 얹는다(사용자 고침이라 dirty · 되돌리기에 들어간다)). 칸 위 단추 `renumber-run`(번호 다시 매기기 — 결과를 한 번의 고침으로) · `pdf-download`(PDF, 초안은 DRAFT, 받는 중 막음, 실패는 `describeApiError`).
- 미리보기에서 블록을 누르면 원문 그 줄로(`data-line`).

- [x] **Step 1: 실패하는 시험**

```ts
it("strips scripts and event handlers", () => {
  const out = sanitizePreviewHtml('<p data-line="0">a<img src=x onerror=alert(1)><script>x</script></p><a href="javascript:x">l</a>');
  expect(out).not.toMatch(/onerror|script|javascript/);
  expect(out).toContain('data-line="0"');
});
it("keeps table spans and icon data", ...);
it("interpolates between anchors", () => {
  const a = [{ line: 0, top: 0 }, { line: 10, top: 200 }];
  expect(findPreviewTop(a, 5)).toBe(100); expect(findSourceLine(a, 150)).toBe(7);
  expect(findPreviewTop(a, 30)).toBe(200); expect(findPreviewTop([], 3)).toBe(0);
});
it("groups block before warn", ...);
```
- [x] **Step 2: 구현** · **Step 3: 확인**(lint · tsc · vitest · build) · **Step 4: 커밋** — `feat(editor): server preview, check panel and PDF download — 서버 미리보기 · 검사 칸 · PDF 받기`

## Task 13: 넣기 도우미

브랜치 `feat/insert-helpers` · model opus

**Files:**
- Create: `src/lib/insert-model.ts` · `src/lib/table-grid-model.ts` · `src/lib/paste-model.ts` · `src/lib/cm-slash-menu.ts` · `src/lib/cm-paste.ts` · `src/lib/cm-icon-preview.ts` · `src/lib/api-media.ts` · `src/components/editor/insert-toolbar.tsx` · `table-grid-dialog.tsx` · `icon-picker.tsx` · `icon-register-dialog.tsx` · `image-dialog.tsx` · 시험 `insert-model.test.ts` · `table-grid-model.test.ts` · `paste-model.test.ts`
- Modify: `package.json`(+`turndown 7.2.5` · devDependencies `@types/turndown 5.0.6`) · 편집 화면 · `i18n-messages.ts` · 설계 §6.3(붙여넣기 줄 — D22)

**Interfaces:**
- Consumes: T7 `/api/dialect/tables/parse|format` · 미리보기 `blocks`(표 자리), T6 아이콘 · 자산 API, T11 `view`
- Produces:
```ts
export type InsertKind = "heading" | "numbered" | "bullet" | "why" | "note" | "warning" | "table" | "image" | "icon" | "hr"
export function buildInsertion(kind: InsertKind, ctx: { lineText: string; lineFrom: number; selection: { from: number; to: number }; level?: number; payload?: string }): { changes: ChangeSpec; selection: { anchor: number } }
  // 빈 줄이 아니면 다음 줄에. why · note · warning = "::: why\n\n:::"(목록 항목 안이면 내용 들여쓰기만큼, 커서는 가운데 줄), 고른 글이 있으면 감싼다
export function readListContentIndent(lineText: string): number | null   // "1. " → 3, "10. " → 4, "- " → 2, 목록 아님 null
// cm-icon-preview.ts — 원문의 :icon[키] 뒤에 작은 그림(Decoration.widget, 1em). 보기일 뿐 — 없는 키 · 상태 판정은 검사 칸
export function iconPreviewExtension(readIconUrl: (key: string) => string | null): Extension   // 그림 주소는 T12 use-media-blobs의 blob 주소 저장소에서
// table-grid-model.ts — T7 GridOut JSON 그대로(칸 이름도 snake_case)
export interface GridCell { text: string; colspan: number; rowspan: number; covered: boolean }
export interface TableGrid { aligns: ("" | "left" | "center" | "right")[]; header_rows: number; rows: GridCell[][] }
export interface Cell { row: number; col: number }
export function createGrid(rows: number, cols: number): TableGrid
export function mergeCells(grid: TableGrid, from: Cell, to: Cell): TableGrid | null    // 고른 직사각형이 다른 병합을 자르면 null
export function splitCell(grid: TableGrid, at: Cell): TableGrid
export function insertRow(grid: TableGrid, at: number, where: "before" | "after"): TableGrid   // 병합을 가로지르면 rowspan +1
export function deleteRow(grid: TableGrid, at: number): TableGrid                              // owner 줄이면 다음 줄이 owner를 이어받는다
export function insertColumn(...); export function deleteColumn(...)                           // 열도 같은 규칙
export function setCellText(grid: TableGrid, at: Cell, text: string): TableGrid
// paste-model.ts
export function convertPastedHtml(html: string): { markdown: string; droppedImages: number }
  // turndown(ATX 제목, "-" 목록, 울타리) + 표 규칙: 단순 표는 GFM 표, 칸 안 줄바꿈 "<br>", 표 안 표는 칸 글을 " / "로 펴고 줄은 "\n"
  // 칸 안 "|"는 "\|", <img>는 버리고 세며, 남는 HTML 태그는 글만
```
- 넣기 막대(`insert-*`): 제목(1–6 고르기) · 번호 목록 · 점 목록 · Why · 참고 · 주의 · 표 · 그림 · 아이콘 · 가로줄. 같은 항목을 줄 첫머리 `/` 메뉴(`cm-slash-menu` — 글자로 거르기, ↑↓ Enter Esc)로.
- 표 창(`table-grid-dialog`): 커서가 표 안이면 `blocks`에서 그 표 줄을 찾아 `/tables/parse` → 격자 편집(칸 글 · 병합 · 나누기 · 행열 넣기 · 지우기, 병합 오류가 있던 표는 그 문구를 위에) → `/tables/format` → 그 줄 범위를 한 번에 바꿈(표지 줄은 그대로). 밖이면 행 · 열 수를 골라 새 표.
- 아이콘 고르기(`icon-picker`): 사전 목록(이름 ko/en · 키로 거르기, 상태 표시 — provisional 점선, merged는 목록에서 빼고 끝 아이콘으로) → `:icon[<key>]`. 없으면 `icon-register-open` → 키 · 두 이름 · 파일 → 등록(임시) 뒤 바로 넣기.
- 그림(`image-dialog` · 파일 끌어 놓기 · 붙여넣은 그림): `POST /api/documents/{id}/assets` → `![<캡션>](asset:<id>)`. 작성자가 아니면 단추가 없다.
- 붙여넣기: 그림 파일 → 자산, `text/html` → `convertPastedHtml`(버린 그림 수 알림 `paste-dropped-images`), 변환이 던지면 글만 붙이고 알림. 글만 오면 손대지 않는다.

- [x] **Step 1: 실패하는 시험**

```ts
it("reads list content indent", () => { expect(readListContentIndent("1. 단계")).toBe(3); expect(readListContentIndent("10. x")).toBe(4); expect(readListContentIndent("- x")).toBe(2); expect(readListContentIndent("x")).toBeNull(); });
it("puts a why box inside the list item", () => {
  const r = buildInsertion("why", { lineText: "1. 칭량한다", lineFrom: 0, selection: { from: 7, to: 7 } });
  expect(applyChange("1. 칭량한다", r.changes)).toBe("1. 칭량한다\n\n   ::: why\n   \n   :::");
});
it("refuses a merge that cuts another merge", () => { const g = mergeCells(createGrid(3, 3), c(0, 0), c(1, 1))!; expect(mergeCells(g, c(1, 1), c(1, 2))).toBeNull(); });
it("grows a row span when inserting inside it", ...); it("hands the owner on when its row is deleted", ...);
it("converts a Word table with merged cells to rows", () => {
  const { markdown } = convertPastedHtml('<table><tr><td>a</td><td>b<br>c</td></tr><tr><td><table><tr><td>x</td><td>y</td></tr></table></td><td>|</td></tr></table>');
  expect(markdown).toBe("| a | b<br>c |\n| --- | --- |\n| x / y | \\| |");
});
it("counts dropped images", () => { expect(convertPastedHtml('<p>a<img src="data:x"></p>').droppedImages).toBe(1); });
```
(병합 칸이 든 Word 표는 병합을 풀어 칸마다 같은 글을 두지 않고 owner 칸에만 글 — 사용자가 표 창에서 다시 병합한다. 시험 하나 더.)
- [x] **Step 2: 구현** · **Step 3: 확인**(lint · tsc · vitest · build) · **Step 4: 설계 §6.3 붙여넣기 줄(D22)** · **Step 5: 커밋** — `feat(editor): insert toolbar, slash menu, table grid, icons, images and paste — 넣기 막대 · / 메뉴 · 표 격자 · 아이콘 · 그림 · 붙여넣기`

## Task 14: 얼림 · 발행 · 다음 판 · 블록 비교 API

브랜치 `feat/revision-lifecycle-api` · model opus

**Files:**
- Create: `app/documents/lifecycle.py` · `app/documents/compare.py` · `tests/documents/test_lifecycle.py` · `tests/documents/test_compare.py`
- Modify: `app/documents/router.py` · `schemas.py`(`RevisionOut.actions`) · `backend/CLAUDE.md`

**Interfaces:**
- Consumes: T5 서비스 · 표, T7 `collect_checks` · `load_source_context`, T8 `build_pdf` · `store_revision_pdf` · 세마포어, T3 `build_doc_tree` · `render_html`
- Produces:
```python
RevisionAction = Literal["freeze", "unfreeze", "publish", "open_next"]
def list_revision_actions(revision: Revision, sources: Sequence[RevisionSource], *, login_id: str, sysadmin: bool, is_latest: bool) -> list[RevisionAction]
    # 판정 한 곳(D10): freeze = draft, unfreeze · publish = frozen — 셋 다 그 판 원문의 작성자 중 하나나 관리자 /
    # open_next = published · is_latest · 로그인한 누구나
def check_freeze_extras(parsed_by_lang: Mapping[str, ParsedDocument], *, document: Document, previous: Revision | None, taken_doc_nos: AbstractSet[str]) -> list[Issue]
    # freeze_doc_no(doc_no 빔) · freeze_rev(rev 빔) · rev_not_changed(앞 판과 rev 같음 {rev}) · doc_no_taken(다른 문서가 같은 doc_no {doc_no}) — 모두 block, 줄 0
async def freeze_revision(session, *, revision_id, actor) -> Revision
    # 가드(409 revision_not_draft, 403 not_allowed) → 언어마다 collect_checks + check_freeze_extras
    # → block이 하나라도 있으면 409 checks_blocking + {"issues": [{lang, code, line, args}]}
    # → 언어마다 build_pdf(draft=False) → store_revision_pdf → 기록 freeze → state frozen · frozen_at · frozen_by → 사건 freeze {pdf_sha256: {lang: …}}
async def unfreeze_revision(session, *, revision_id, actor, reason: str) -> Revision   # 409 not_frozen, 보관 PDF 지움, 사건 unfreeze {reason}
async def publish_revision(session, *, revision_id, actor, approved_on: date, effective_on: date) -> Revision   # 409 not_frozen, 422 dates_order(effective < approved), 사건 publish {approved_on, effective_on}
async def open_next_revision(session, *, document_id, actor) -> Revision
    # 마지막 판이 published가 아니면 409 revision_open, seq + 1 · 활성 규칙 묶음 · 언어마다 원문 복사(작성자 = actor, 표지 그대로) · 기록 created · 사건 created {from_revision}
# compare.py
@dataclass(frozen=True) class BlockDiff: status: Literal["same", "changed", "added", "removed", "moved"]; block_id: str | None; old_source: str | None; new_source: str | None; old_html: str | None; new_html: str | None; words: list[tuple[Literal["same", "add", "del"], str]] | None
def compare_documents(old: ParsedDocument, new: ParsedDocument, *, icons) -> list[BlockDiff]
    # 표지로 짝짓고(표지 없는 블록은 added/removed), 새 글 차례로 늘어놓되 지운 것은 옛 자리 뒤에.
    # old_source · new_source = 블록 원문 줄(표지는 뺀다 — 원문 비교), old_html · new_html = 그 블록 미리보기(미리보기 비교, 설계 §6.1 "둘 다")
    # 짝의 원문이 다르면 changed + 원문 낱말 비교(difflib.SequenceMatcher, 낱말 = 정규식 \s+|[^\s]+), 같고 짝 차례가 거꾸로면 moved
    # front matter는 block_id "front-matter"인 가짜 블록 하나
def render_block_html(parsed: ParsedDocument, block_id: str, *, icons) -> str
```
  - API: `POST /api/revisions/{rid}/freeze` → `RevisionOut` · `POST …/unfreeze {reason 1..500}` · `POST …/publish {approved_on, effective_on}` · `POST /api/documents/{id}/revisions` → 201 `RevisionOut` · `GET /api/compare?lang=&old=rev-<id>|snap-<id>&new=rev-<id>|snap-<id>` → `{old: {label}, new: {label}, blocks: [BlockDiffOut]}`(같은 문서끼리만, 아니면 422 `compare_other_document`). `RevisionOut`에 `actions: [RevisionAction]`(T5의 꼴에 칸 하나 더 — 화면은 이것만 보고 단추를 그린다).

- [x] **Step 1: 실패하는 시험**

```python
def test_freeze_blocked_lists_issues(client):     # 장이 빠진 원문 → 409 checks_blocking, issues에 {"lang": "ko", "code": "section_missing", ...}, 상태 draft 그대로
def test_freeze_stores_pdf_and_locks(client):     # 깨끗한 원문 → frozen, GET pdf 머리 "DRAFT" 없음 · 파일 이름 _DRAFT 없음, 저장 409 revision_not_draft
def test_freeze_extras():
    issues = check_freeze_extras({"ko": parse_document(FM_REV_3)}, document=doc, previous=rev_with_label("3"), taken_doc_nos={"SOP-QA-001"})
    assert {i.code for i in issues} == {"rev_not_changed", "doc_no_taken"}
def test_actions_by_role(client, sysadmin):       # draft: 작성자 ["freeze"], 다른 사람 [] / frozen: 작성자 · 관리자 ["unfreeze", "publish"], 다른 사람 [] / published 마지막 판: 누구나 ["open_next"], 옛 판 []
def test_publish_dates(client):                    # effective < approved → 422 dates_order, 맞으면 published · 사건 publish
def test_open_next_copies_sources(client):         # 판 2 draft, 원문이 판 1 글과 같고 표지 그대로, 작성자 = 연 사람, 판 1이 published 아니면 409 revision_open
def test_unfreeze_requires_reason(client):         # reason 빈 글 422, 풀면 draft · 보관 PDF 없음 · 사건 unfreeze {reason}

def test_compare_blocks():
    old = parse_document("# 1 A {#b-a001}\n\n칭량한다. {#b-p001}\n\n지울 글 {#b-p002}\n")
    new = parse_document("# 1 A {#b-a001}\n\n정확히 칭량한다. {#b-p001}\n\n새 글 {#b-p003}\n")
    diffs = compare_documents(old, new, icons={})
    assert [(d.block_id, d.status) for d in diffs] == [("front-matter", "same"), ("b-a001", "same"), ("b-p001", "changed"), ("b-p003", "added"), ("b-p002", "removed")]
    assert ("add", "정확히") in diffs[2].words
def test_compare_detects_move(): ...
def test_compare_api_snapshot_vs_revision(client): ...   # snap-<id> 대 rev-<id>, 다른 문서 422 compare_other_document
```
- [x] **Step 2: 구현** · **Step 3: 통과 확인**(전체 · ruff, T11이 먼저 합쳐졌으면 `test_invariants`도 — 새 코드 `not_allowed` · `checks_blocking` · `not_frozen` · `dates_order` · `revision_open` · `compare_other_document` · `freeze_*` 문구 en · ko를 이 브랜치에서 `i18n-messages.ts`에) · **Step 4: 커밋** — `feat(revisions): freeze, publish, next revision and block compare — 얼림 · 발행 · 다음 판 · 블록 비교`

## Task 15: 판 흐름 화면 · 기록 · 비교 화면

브랜치 `feat/revision-lifecycle-ui` · model sonnet

**Files:**
- Create: `src/lib/api-revisions.ts` · `src/lib/compare-model.ts` · `src/components/revisions/revision-actions.tsx` · `freeze-blocked-dialog.tsx` · `publish-dialog.tsx` · `unfreeze-dialog.tsx` · `published-banner.tsx` · `history-panel.tsx` · `src/app/documents/[id]/compare/page.tsx` · `src/lib/compare-model.test.ts`
- Modify: 편집 화면 · 문서 화면 · `i18n-messages.ts`

**Interfaces:**
- Consumes: T14 API · `RevisionOut.actions`, T5 기록 · 사건, T12 검사 칸(얼림 막힘 목록을 같은 꼴로)
- Produces: `BlockDiff`(T14 `BlockDiffOut` 그대로) · `freezeRevision` · `unfreezeRevision` · `publishRevision` · `openNextRevision` · `compareSources(lang, oldRef, newRef)` · `listEvents(rid)` · `groupUnchanged(blocks: BlockDiff[], keep = 1): (BlockDiff | { folded: number })[]`(같은 블록이 이어지면 앞뒤 `keep`개만 남기고 접기)
- 화면: 편집 화면 머리에 상태 띠(Draft · Frozen · Published) + `revision-action-<action>` 단추(서버 `actions` 그대로). 얼림이 409 `checks_blocking`이면 막힘 창(`freeze-blocked` — 언어 · 줄 · 문구, 누르면 그 언어 원문 그 줄로). 발행 창은 승인일 · 시행일. 발행 판은 읽기 전용 + 띠 `published-banner` — en "For reference only — the current version is in EQUIS." · ko "참고용 — 현행본은 EQUIS". 기록 칸(`history-panel` — 저장 기록 목록 · 사건 목록, 기록마다 "지금과 비교" · 작성자만 "되돌리기" `history-restore-<id>` 확인 창). 비교 화면 `/documents/[id]/compare?lang&old&new` — 왼쪽 옛 · 오른쪽 새, 보기 둘 `compare-mode-source`(원문 낱말) · `compare-mode-preview`(미리보기 HTML), 블록 상태 색 띠(토큰 색), 낱말 `<ins>` · `<del>`, 접힌 같은 블록 "n개 같음" 펴기.

- [x] **Step 1: 실패하는 시험** — `groupUnchanged`(같음 5개 사이 바뀜 하나, keep 1 → `[same, {folded: 3}, same, changed, …]`), 판 단추가 `actions`만 따르는지(빈 배열이면 단추 없음)
- [x] **Step 2: 구현** · **Step 3: 확인**(lint · tsc · vitest · build) · **Step 4: 커밋** — `feat(revisions-ui): revision actions, history and block compare screens — 판 단추 · 기록 · 블록 비교 화면`

## Task 16: 관리 화면 — 템플릿 · 아이콘

브랜치 `feat/admin-screens` · model sonnet

**Files:**
- Create: `src/lib/api-admin.ts` · `src/lib/admin-model.ts` · `src/app/admin/page.tsx` · `src/components/admin/templates-tab.tsx` · `icons-tab.tsx` · `src/lib/admin-model.test.ts`
- Modify: `top-bar.tsx`(관리자만 Admin 고리) · `i18n-messages.ts`

**Interfaces:**
- Consumes: T4 `/api/admin/templates` · `POST …/versions`, T6 아이콘 목록 · promote · merge
- Produces: `filterIcons(icons, { q, status }): Icon[]` · `listMergeTargets(icons, key): Icon[]`(official만, 자기 제외) · `parseRulesJson(text): { ok: true; value: unknown } | { ok: false; message: string }`
- 화면 `/admin`(관리자가 아니면 "권한 없음" 한 줄 — 거절은 서버가): 탭 `admin-tab-templates` — 종류마다 판 목록 · 규칙 JSON · 뼈대 en/ko 보기, "새 판"(지금 판을 복사한 글 상자 둘 → 저장 → 422 `rules_invalid`면 `path` · `message`를 위에) / `admin-tab-icons` — 상태 거르기(기본 provisional), 행마다 그림 · 키 · 이름 둘 · 만든 사람 · `icon-promote-<key>` · `icon-merge-<key>`(대상 고르기 → 확인 창 "원문은 그대로, 검사에 바꿀 키가 뜬다").

- [x] **Step 1: 실패하는 시험** — `filterIcons` · `listMergeTargets` · `parseRulesJson`(깨진 JSON → `ok: false`)
- [x] **Step 2: 구현** · **Step 3: 확인** · **Step 4: 커밋** — `feat(admin): template rule versions and icon promotion screens — 템플릿 규칙 판 · 아이콘 정식화 화면`

## Task 17: 배포 · Keycloak 로그인

브랜치 `feat/deploy` · model sonnet

**Files:**
- Create: `backend/Dockerfile` · `backend/.dockerignore` · `frontend/Dockerfile` · `frontend/.dockerignore` · `nginx/default.conf` · `docker-compose.yml` · `ci/deploy.sh` · `ci/test-deploy.sh` · `.gitlab-ci.yml` · `frontend/src/lib/keycloak-login.ts` · `frontend/src/app/login/page.tsx` · `frontend/src/components/auth-provider.tsx` · `frontend/src/lib/keycloak-login.test.ts` · `docs/deploy/setup-once.md`
- Modify: `frontend/package.json`(+`oidc-client-ts ^3.5.0` · `react-oidc-context ^3.3.1`) · `providers.tsx` · `api.ts`(401이면 조용한 갱신 뒤 한 번만 다시) · `.env.example` · `README.md` · `docs/README.md`(목록) · 루트 `CLAUDE.md`(Operations 표 — 포트 · 프로젝트 이름)
- 출처: sop-archivist `backend/Dockerfile` · `frontend/Dockerfile` · `nginx/default.conf` · `docker-compose.yml` · `ci/deploy.sh` · `ci/test-deploy.sh` · `.gitlab-ci.yml` · `frontend/src/lib/keycloak-login.ts` · `src/app/login/page.tsx` · `docs/deploy/setup-once.md` — **읽기만**, 이름 · 포트 · 클라이언트를 바꿔 옮긴다. 먼저 sop-archivist `rules/backend/docker.md`를 읽는다.

**Interfaces — Produces:**
- 이미지: backend `python:3.11-slim`(`MALLOC_ARENA_MAX=2`, `uvicorn app.main:app --host 0.0.0.0 --port 8000`, `--workers` 없음, 글꼴 · 스타일 파일 포함) · frontend `node:24.22.1-alpine`(standalone) · `nginx:1.27-alpine` · `postgres:16-alpine` — `# syntax=` 없음
- compose `name: sop-md-editor`, proxy `"${APP_PORT:?APP_PORT is required}:80"`, backend `environment:`에 Settings의 모든 칸(`VAR: ${VAR:-}`, int · bool은 Settings와 같은 폴백), `deploy.resources.limits.memory: 1G`, db 상태 검사 · 이름 붙은 볼륨, `env_file` 없음
- nginx: `/api` → backend, 나머지 → frontend, `client_max_body_size 12m`(자산 10 MiB + 여유), gzip JSON · CSS · JS, X-Frame-Options · frame-ancestors 없음(Keycloak 조용한 갱신 iframe)
- `ci/deploy.sh <prod|dev> <배포 폴더>`: `set -euo pipefail`(`-x` 금지), `.env` 가드 — `APP_PORT` 숫자 · 7777 · 4444 · 9900 · 9901 · 9910이 아님, prod는 `AUTH_MODE=keycloak` · `KEYCLOAK_CLIENT_ID` 있음 → `env -i PATH="$PATH" HOME="$HOME" docker compose --project-name sop-md-editor(-dev) --env-file <폴더>/.env up -d --build`. `DRY_RUN=1`이면 compose 명령만 찍는다(값 출력 금지). `down` · `prune` · `--remove-orphans` · `compose config` 출력 금지.
- `ci/test-deploy.sh`: 가드마다 거절되는지 `DRY_RUN=1`로(가짜 `.env`를 임시 폴더에)
- `.gitlab-ci.yml`: `test`(backend pytest · ruff, frontend lint · tsc · vitest · build) 자동, `deploy-dev` · `deploy-production` 수동 ▶, `ci/deploy.sh`를 부른다
- frontend: `buildOidcSettings(info: AuthModeInfo, origin: string): UserManagerSettings`(redirect `<origin>/login`, `crypto.subtle`이 없으면 `disablePKCE: true`) · `/login`(콜백 · 조용한 갱신) · `AuthProvider`(keycloak 모드면 로그인 · `setTokenSource`)
- `docs/deploy/setup-once.md`: 서버 폴더 · `.env` 칸 목록(값 없이) · Keycloak 클라이언트 `sop-md-editor-frontend`(public, Valid redirect · post logout `http://<server-ip>:<APP_PORT>/*`, Web origins `http://<server-ip>:<APP_PORT>`) · GitLab 러너 연결 · 첫 배포 확인

- [x] **Step 1: 실패하는 시험** — `keycloak-login.test.ts`(subtle 없음 → `disablePKCE: true`, redirect `<origin>/login`), `bash ci/test-deploy.sh`(가드 넷이 거절)
- [x] **Step 2: 구현** · **Step 3: 확인** — frontend 전부, `bash ci/test-deploy.sh`
- [x] **Step 4: 로컬 compose로 한 번** (controller ran it 2026-12-21) — 맥 docker:
```bash
T=$(mktemp -d)   # 스크래치 .env: APP_PORT=4787, AUTH_MODE=dev, DEV_USER=dev.admin, APP_SYSADMINS=dev.admin, POSTGRES_PASSWORD=<임의>
docker compose -p smde-local --env-file "$T/.env" up -d --build
curl -fsS http://localhost:4787/api/health
curl -fsS -H "X-Dev-User: qa.member" -X POST http://localhost:4787/api/documents -H 'content-type: application/json' -d '{"kind":"SOP","lang":"ko","title":"시험"}'
curl -fsS -H "X-Dev-User: qa.member" -o "$T/a.pdf" "http://localhost:4787/api/revisions/1/pdf?lang=ko" && file "$T/a.pdf"
docker build --platform linux/amd64 backend   # 서버 아키텍처로 휠이 다 받아지는지
docker compose -p smde-local down -v          # 이 시험 스택만 — 서버에서는 down 금지
```
Expected: health `{"status":"ok"}`, PDF `PDF document`, amd64 빌드 성공
- [x] **Step 5: 커밋** — `feat(deploy): compose stack, guarded deploy script and Keycloak login — compose 스택 · 가드 있는 배포 스크립트 · Keycloak 로그인`

## Task 18: 끝까지 한 바퀴 스모크 · 1단계 마무리

브랜치 `chore/phase1-smoke` · **메인 세션**(하위 에이전트 없음 — 서버 · 브라우저를 띄운다)

**Files:**
- Create: `frontend/scripts/pw-smoke.mjs` · `frontend/scripts/README.md`(실행법, bash · PowerShell)
- Modify: 루트 `CLAUDE.md`(Commands — 스모크) · `README.md` · 1단계가 끝나면 설계(결정 D1~D22 옮기기) · `PROGRESS.md` · `docs/README.md`(이 계획 줄 지우기)
- Delete(사용자 확인 뒤): `docs/plans/2026-12-21-phase1-one-language.md`

- [ ] **Step 1: 스모크 스크립트** — `npm i --no-save playwright-core@1.66.1`, 시스템 Chrome(`channel: "chrome"`), `BASE_URL`(기본 `http://localhost:3787`). 단계마다 이름을 찍고 실패하면 `.dev/smoke/<단계>.png`:
  1. dev 사용자 qa.member → 새 문서(SOP · ko · 제목) → 편집 화면
  2. 원문 끝에 장 · 조항 · Why 상자 · 아이콘 `:icon[goggles]`(임시 등록) · 표 창으로 2×3 병합 표 · 그림(`make_png` 같은 작은 PNG) → 저장 상태 "Saved" · 미리보기에 표 `colspan` · 아이콘 그림 · 그림
  3. 일부러 `## 9.9` 번호 → 검사 칸 `number_out_of_order` → 번호 다시 매기기 → 사라짐
  4. 두 번째 탭에서 같은 원문을 고쳐 저장 → 첫 탭 저장 → 충돌 막대 → 내 글 복사 · 다시 열기
  5. prod.member로 같은 판 → 읽기 전용 · 까닭 한 줄
  6. PDF 받기 → `%PDF` · 파일 이름 `_DRAFT`
  7. 얼림(막히면 막힘 창 → 고치고 다시) → frozen · 저장 안 됨 → 발행(날짜 둘) → 참고용 띠 → 다음 판 → 판 1과 블록 비교(같음 접힘)
  8. dev.admin → 관리 · 아이콘 goggles 정식화
- [ ] **Step 2: 돌리기** — backend `uvicorn … --port 8787`(새 sqlite), frontend `npm run dev`(:3787) → `node frontend/scripts/pw-smoke.mjs` — Expected: 단계 여덟 모두 ok. 실패하면 고친 뒤 실패 단계만 다시(기대값을 낮추지 않는다).
- [ ] **Step 3: 커밋** — `test(smoke): end-to-end smoke for the one-language loop — 한 언어 한 바퀴 스모크`
- [ ] **Step 4: 보고** — 바뀐 화면 스크린숏을 넣은 HTML 보고(폰 기준) → 사용자 확인
- [ ] **Step 5: 마무리(사용자 확인 뒤)** — 결정 D1~D22를 설계로(설계 §6 해당 절과 §7 "빌더에게 맡기는 것"의 답으로), 이 계획 파일 · 인덱스 줄 지우기, `PROGRESS.md` 요약 한 줄. 커밋 `docs: close phase 1 and move its decisions into the spec — 1단계 마무리, 결정은 설계로`
