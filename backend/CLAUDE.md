# backend/CLAUDE.md

backend(FastAPI) 구조와 backend에만 걸리는 규칙. 이 폴더의 파일을 읽을 때 실린다. 개요 · 명령 · 배포 제약은 루트 [`CLAUDE.md`](../CLAUDE.md). 경로는 `backend/` 기준.

## 구조 (작업이 모듈을 더할 때 한 줄씩)

- `app/main.py` — FastAPI 앱(`/api` 아래), lifespan이 Alembic `upgrade head`를 스레드에서 돌린다, 422 본문은 type · loc · msg만, `GET /api/health`.
- `app/settings.py` — pydantic-settings `Settings`(`database_url` · 인증 `auth_mode` · `keycloak_*` · `dev_user` · `app_sysadmins`, `resolved_auth_mode()` · `sysadmin_login_ids()`). 새 env는 settings · `.env.example` · compose 세 곳.
- `app/db.py` — 비동기 엔진 · `SessionLocal` · `get_session` · `run_migrations`. sqlite는 연결마다 `PRAGMA foreign_keys=ON`.
- `app/models.py` — `Base`(제약 이름 규칙 고정 — sqlite 배치 ALTER용). 표를 더하면 리비전 필수.
- `app/clock.py` — `now()` · `KST`. 시각은 이것만(ruff banned-api).
- `app/auth.py` — `get_current_user`: dev는 `X-Dev-User`(없으면 `DEV_USER`), keycloak은 RS256 · issuer · `azp == KEYCLOAK_CLIENT_ID`(다른 앱 토큰 거절). `app/sysadmin.py` — `is_sysadmin` · `require_sysadmin`(403 `not_admin`).
- `app/directory.py` — `find_employees` · `get_active_employee` · `list_departments`. `app/dev_users.py` — dev 부서 · 사용자 시드(lifespan, dev 모드만). 표 `employees` · `departments`(리비전 `0002`).
- `app/routers/` — `auth`(`/api/auth/mode`) · `me`(`/api/me`) · `directory`(`/api/directory/employees` · `departments`).
- `app/errors.py` — `raise_rule(status, code, **context)`(context 값은 글 · 수, 그리고 얼림 막힘의 `issues` 목록).
- `app/dialect/` — 방언 핵심(순수 — stdlib · markdown-it · PyYAML만, `tests/dialect/test_parse.py`가 import를 본다). `parse_document`(표지 줄을 지우고 읽어 표 · 울타리 앞에 붙이기 · 제목 · 문단 끝 표지 · `:icon[키]` 토큰 · 병합 표 격자 · front matter는 `yaml.BaseLoader`만) · `ensure_block_ids` · `apply_edits` · `build_doc_tree`(D6 JSON 나무) · `render_html` · `check_dialect` · 표 `split_table_row` · `read_table_grid` · `format_table` · `validate_grid` · UTF-16 `offsets`. 검사 코드는 `Issue("<code>", …)` 첫 인자 글자 그대로.
- `app/templates/` — 문서 종류별 검사 규칙(표 `template_rule_sets`, 리비전 `0003`, 활성 = 가장 큰 version). `rules.py`(`parse_rules` → `RuleError.path` · `check_template` 장 / 머리 칸 / 번호 판정 · `build_skeleton`) · `numbering.py`(`read_clause_number` · `check_numbering` · `renumber_clauses`, 제목 + 7마디 번호 문단이 한 줄로 이어 센다) · `service.py`(판 쌓기 · lifespan `seed_default_rule_sets` — 행이 없는 종류만 v1) · `router.py`(`/api/doc-kinds` · `/api/templates/{kind}` · `/api/admin/templates`) · `defaults/sop.json` · `wi.json`(임시, 회사 템플릿이 오면 새 판).
- `app/ids.py` — API 경계 행 id: `PathId` · `BodyId`(1 ~ `MAX_ROW_ID` = 2³¹−1, 밖이면 422 — id 칸이 32비트 Integer라 Postgres가 DataError 500을 냈다) · `is_row_id`(글에서 읽은 id). 경로 · 본문의 id 칸은 이것을 쓴다.
- `app/text_input.py` — API 경계 글 칸: `StoredText`(NUL · 서로게이트면 422) · `has_unstorable_char` · `MAX_SOURCE_CHARS`(원문 50만 자). DB까지 가는 글 칸은 이것을 쓴다.
- `app/documents/` — 문서 · 판 · 언어별 원문 · 저장 기록 · 판 사건(표 `documents` · `revisions` · `revision_sources` · `source_snapshots` · `revision_events`, 리비전 `0004` — FK는 CASCADE, 규칙 묶음 참조만 빼고). `service.py`: **원문 쓰기 판정은 `can_write_source`(draft이고 작성자) 한 곳**, `save_source`의 저장 차례(판 → 원문 잠금 · draft · 작성자 · version → `ensure_block_ids`(해석 · 표지 달기는 `_mark_blocks`로 스레드에서, 잠금은 쥔 채 — 저장 · 되돌리기 같은 길) → 조건부 UPDATE → 같은 사람 autosave 기록을 창 시작 `window_started_at`부터 10분 안이면 덮기(창은 고정) → 목록 사본 rev · doc_no · title)가 판정이다, `restore_snapshot` · `change_author`(작성자나 관리자 → 재직자) · `record_event`(payload에 원문 글 금지). `router.py`: 읽기 · 만들기 · 비교는 로그인한 누구나(D10), `id_edits`는 보낸 글 기준 UTF-16, `RevisionOut.actions`는 `list_revision_actions` 그대로(화면은 이것만 보고 판 단추를 그린다).
  - `lifecycle.py` — 판 흐름(D8): **판 단추 판정은 `list_revision_actions` 한 곳**(얼림 = draft, 얼림 풀기 · 발행 = frozen — 그 판 원문의 작성자 중 하나나 관리자, 다음 판 = 마지막 판이 published면 누구나, 거절 403 `not_allowed`). `freeze_revision`의 차례가 판정이다: 판 FOR UPDATE(저장과 같은 잠금) → draft · 권한 → 언어마다 `collect_checks` + `check_freeze_extras`(doc_no · rev 필수 · 앞 판과 같은 rev · 다른 문서의 doc_no) → block이면 409 `checks_blocking {issues: [{lang, code, line, args}]}` → 물자국 없이 조판 → 상태를 조건부 UPDATE · 원문 version 대조(sqlite 경합) → 보관본 · `freeze` 기록 · 사건(`pdf_sha256`) → commit 하나(실패하면 draft 그대로). 얼림 풀기는 보관본을 지우고 사유 · 지운 sha256을 사건에, 발행은 승인일 ≤ 시행일(422 `dates_order`), 다음 판은 활성 규칙 묶음 · 원문 그대로 복사(작성자 = 연 사람, 마지막 판이 published가 아니면 409 `revision_open`).
  - `compare.py` — 블록 비교(설계 §6.1): 표지로 짝짓고 새 글 차례 + 지운 블록은 옛 글의 앞 짝 블록 뒤, 짝 차례는 가장 긴 증가 부분열 밖이면 moved, 원문이 다르면 changed + 낱말 비교(줄로 먼저 짝지어 바뀐 줄 안에서만 — 긴 표에서 제곱으로 느려지지 않게, 줄 수 곱 `LINE_DIFF_LIMIT` · 낱말 수 곱 `WORD_DIFF_LIMIT`을 넘는 덩이는 지움 하나 · 더함 하나). 블록마다 원문 줄(표지 뺀)과 미리보기 HTML(목록 · 인용 · 상자 안이면 그 블록으로 가는 감싸개만 남겨), 문서 머리는 가짜 블록 `front-matter`. `load_compare_text`: `rev-<id>`(판의 지금 원문) · `snap-<id>`(저장 기록, 다른 언어 원문의 기록이면 404, 32비트 밖 id도 404 — 패턴은 10자리까지). API `GET /api/compare`는 같은 문서끼리만(422 `compare_other_document`), 해석 · 비교는 스레드에서.
- `app/media/` — 아이콘 사전 · 문서 그림(표 `icons` · `assets`, 리비전 `0005`). `images.py`: `sniff_image`(올린 바이트의 머리로 PNG · JPEG · SVG 판별, SVG는 DOCTYPE · ENTITY 거절, 스크립트 · `foreignObject` · `on*=` · `javascript:`(글자 참조 · 공백을 풀어) · `#…` · `data:image/` 밖의 href가 있으면 422 `image_invalid` reason `svg_unsafe`) · `ensure_printable_image`(종류를 정한 뒤 머리의 크기로 화소 한도 `MAX_IMAGE_PIXELS` — SVG는 XML 파서로 읽어(UTF-8만, DTD · svgz · 깨진 XML 거절 — 파서에 DTD를 넘기지 않는다) 모든 속성의 data:를 usvg의 data: 풀개처럼 손질해 PNG · JPEG는 같은 한도, SVG는 `MAX_SVG_NESTING`겹까지, 그 밖은 reason `svg_inner_image` · 넘으면 `too_many_pixels` — 그다음 Typst가 `typst_slots` 안에서 직접 그려 보고, 못 그리면 422 `image_invalid` reason `unprintable`. 깨진 그림 · 압축 폭탄 하나가 문서 PDF 전체나 서버 메모리를 쓰러뜨리지 않게, 아이콘 · 문서 그림 모두) · 한도 · `IMAGE_HEADERS`(그림 응답은 늘 sandbox CSP + nosniff). `icons.py`: 누구나 provisional로 올리고 관리자가 official로 올리거나 합친다(합칠 때 옛 별칭도 옮겨 사슬 없음), `load_icon_views`가 방언 `IconView`를 만든다. `assets.py`: **올리기는 그 문서 draft 판 원문의 작성자만 — `can_write_source` 재사용**. `router.py`: 올린 파일은 한도 + 1바이트까지만 읽는다.
- `app/checks/` — 미리보기 · 검사 모음 · 번호 · 표 격자 API(저장하지 않는다, 로그인한 누구나). `collect.py`: `check_icons`(사전에 없음 · 임시 · 합쳐짐 + 고침) · `check_assets` · `collect_checks`(방언 + 템플릿 + 아이콘 + 그림 + 글꼴 `check_glyphs`, 정렬 줄 → block 먼저 → 코드) · `load_source_context`(규칙은 판의 묶음) · `preview_source`. `router.py`: `POST /api/revisions/{id}/preview` · `renumber` · `/api/dialect/tables/parse` · `format`. 위치는 요청 글(줄바꿈 `\n`으로 바꾼 뒤) 기준 UTF-16. 시험 자료 `tests/synthetic.py` `build_long_source`.
- `app/pdf/` — PDF(표 `revision_pdfs` 얼린 판 보관본, 리비전 `0006`). `build.py`: 나무(D6)를 `doc.json`으로 써 두고 인쇄 꼴 `styles/<kind 소문자>.typ`(+ 공용 나무 그리개 `lib.typ`, 임시 — 회사 템플릿이 오면 바꾼다)을 Typst로 조판, 글꼴은 `fonts/`만(본문 Pretendard → NanumGothic → Noto Sans KR, 시스템 글꼴 안 씀 · `fallback: false`), 동기라 스레드에서 · `has_print_form` · `FILE_EXTENSIONS` · `find_unprintable_image_error`(그림 하나만 그려 보는 판정 — 올리기가 부른다) · `typst_slots`(동시 Typst `PDF_MAX_CONCURRENCY` — 조판과 올린 그림 검사가 나눠 쓴다). `glyphs.py`: **글꼴 판정 한 곳** `check_glyphs`(덮지 못하는 글자 → `glyph_missing` 막음, 표 `font_coverage.json` — 글꼴을 바꾸면 `scripts.build_font_coverage`로 다시, 사설 영역은 표에 넣지 않음. 표 하나를 본문 · 코드 글꼴이 같이 쓰니 `fonts/`의 글꼴은 `sop.typ` · `wi.typ` 본문 목록과 `lib.typ` `code-fonts` 모두에). `service.py`: 초안은 요청마다 DRAFT 물자국으로 조판(`typst_slots` 안에서), 얼린 · 발행 판은 보관본(`store_revision_pdf` · `delete_stored_pdfs`는 commit하지 않는다 — 얼림 · 얼림 풀기가 부른다), Typst 오류는 로그에 클래스 이름 · 판 id만 남기고 422 `pdf_failed`(인쇄 꼴이 없는 종류는 reason `no_print_form`). `router.py`: `GET /api/revisions/{id}/pdf?lang=`(로그인한 누구나, `filename*=UTF-8''`).
- `scripts/` — 개발용 생성 스크립트(서버에서 안 돌림): `build_font_coverage`(fontTools — dev 의존성).
- `tests/test_invariants.py` — `app/` 아래 `raise_rule` 둘째 인자 · `Issue` 첫 인자를 AST로 모아 frontend `src/lib/i18n-messages.ts` en · ko에 `rule.<code>` · `check.<code>`가 있는지, 문구의 {변수}가 그 코드를 내는 모든 자리가 보내는 값인지 본다(코드는 글자 그대로 쓴다).
- `alembic/` — 기준선 `0001`(표 없음), `0002` 디렉터리, `0003` 템플릿 규칙, `0004` 문서, `0005` 아이콘 · 그림, `0006` PDF 보관본. 리비전은 `--rev-id 000N`, 생성물을 직접 읽는다.
- `tests/test_deploy_config.py` — Settings의 모든 칸이 compose backend `environment:` · `.env.example`에 있는지, compose의 안전 설정(env_file 없음 · 메모리 상한 · APP_PORT 필수 · db 상태 검사) · 베이스 이미지 태그 · `# syntax=` 없음을 본다. 새 env는 이 시험이 세 곳을 대조한다.
- `tests/conftest.py` — env를 import 전에 고정, DB는 `test_smde_<작업자>.db`, 세션 범위 `client`, `sysadmin` 픽스처(`APP_SYSADMINS=dev.admin`). `tests/documents/__init__.py` — 문서 API 시험 도우미(`post_doc` · `put_source` · `apply_utf16_edits` · `run_async` …). `tests/pdf/__init__.py` — PDF 글 · 그림 읽기(pypdf, dev 의존성) · 판 얼리기 도우미.

## 불변식

- 배포 런타임 Python 3.11(`ruff.toml` `target-version = "py311"`), 단일 워커, 기동 때 `upgrade head`.
- 시각은 `app.clock.now()`(KST, tz-aware)만.
- **원문 글자를 로그에 남기지 않는다** — id · 수 · 상태 코드 · 예외 클래스 이름만. DB 엔진은 `hide_parameters=True`.
- 방언 해석 · 판정은 backend 한 곳. 화면은 서버가 보낸 값을 그린다.
- API의 글 위치는 UTF-16 code unit, 줄은 0부터, 원문 줄바꿈은 `\n`만.
- 업무 규칙 거절은 `raise_rule`만 — 화면 문구는 `rule.<code>`, 검사는 `check.<code>`(en · ko, `tests/test_invariants.py`가 본다).
- 모델을 바꾸면 Alembic 리비전. 불리언 `server_default`는 `sa.false()` · `sa.true()`.
- 실서버 IP · 사내 호스트명 · 시크릿 · `.env` 금지. 시험 자료는 합성.

@../rules/languages/python.md
@../rules/backend/config.md
