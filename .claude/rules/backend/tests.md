---
paths:
  - "backend/tests/**"
  - "backend/scripts/**"
---

# 시험과 개발용 스크립트

경로는 `backend/` 기준. 모듈마다의 시험은 그 모듈의 규칙 파일에 있다.

## 함께 쓰는 것

- `tests/conftest.py` — env를 import 전에 고정, DB는 `test_smde_<작업자>.db`, 세션 범위 `client`, `sysadmin` 픽스처(`APP_SYSADMINS=dev.admin`), `child_way`(자식 시험을 서버의 길과 윈도우의 길로 두 번 — `app/child_process.py`의 갈림을 바꾼다).
- `tests/documents/__init__.py` — 문서 API 시험 도우미(`post_doc` · `put_source` · `apply_utf16_edits` · `run_async` …).
- `tests/pdf/__init__.py` — PDF 글(쪽마다 `read_pdf_pages`) · 쪽 그림 수(`count_page_images`) · 줄이 시작하는 자리(`read_line_starts`, 들여쓰기) · 책갈피(`read_bookmarks`) 읽기(pypdf, dev 의존성) · 두 세트 머리 `FRONT` · `FRONT_EN` · 판 얼리기 도우미(`freeze_revision(stored=)`).
- `tests/pairs/__init__.py` — 짝 시험 도우미(`FRONT_EN` · `FRONT_KO` · `make_side` · `check_bodies`).
- `tests/review/block_text_cases.json` — 원문 · 미리보기 HTML · 블록 글 사례, **frontend 시험도 읽는다**(미리보기 HTML이나 글 규칙을 바꾸면 `.venv/bin/python -m tests.review.block_text_cases`로 다시 뽑는다).
- `tests/documents/draft_edits.json` — 초안을 고치는 사례(편집기가 보내는 글 · 저장의 고침 · 저장된 글), **frontend 시험도 읽는다**(표지 규칙을 바꾸면 `.venv/bin/python -m tests.documents.draft_edits`로 다시 뽑는다).
- `tests/word/view_samples.json` · `tests/imports/print_sample.json` — 보기용 사본 표본과, 합성 SOP의 사본 + 출력물 PDF. **frontend 시험이 진짜 그리개 · pdf.js로 읽는다**(사본의 꼴이나 합성 SOP를 바꾸면 `.venv/bin/python -m tests.word.view_samples` · `-m tests.imports.print_sample`로 다시 뽑는다).
- `tests/synthetic.py` — 긴 문서 `build_long_source` · 깨진 마크다운 `build_random_source` · 무작위 흐름도 `build_flowchart_source`(속성 시험) · 표지 달기 `mark_blocks`.

## 리눅스에서만 깨지는 시험

GitLab의 `backend-test`가 맥과 다르게 실패하면 러너와 같은 방식으로 돌려 본다 — 저장소 사본을 `docker run --rm -i -v <사본>:/repo python:3.11-slim bash < <작업 스크립트>`로. 1번 프로세스가 `sleep`인 컨테이너에 `docker exec`로 돌리면 고아 프로세스를 거두는 이가 없어 손자 프로세스 시험 넷이 거짓으로 실패한다.

## 저장소를 보는 시험

- `tests/test_invariants.py` — `app/` 아래 `raise_rule` 둘째 인자 · `Issue` 첫 인자를 AST로 모아 frontend `src/lib/i18n-messages.ts` en · ko에 `rule.<code>` · `check.<code>`가 있는지, 문구의 {변수}가 그 코드를 내는 모든 자리가 보내는 값인지 본다(코드는 글자 그대로 쓴다). Word 보고 코드(`audit.REPORT_LEVELS` · `compose.CHOICE_REPORT_LEVELS` · `reimport.REIMPORT_REPORT_LEVELS`)는 `import.<code>`, 끼울 수 있는 값은 text · count와 그 항목의 언어 이름 lang뿐. Word의 "수만 복사"가 싣는 수의 머리(`import-model.ts` `COUNT_NAME_PATTERN`)도 서버가 세는 이름과 맞댄다.
- `tests/test_deploy_config.py` — Settings의 모든 칸이 compose backend `environment:` · `.env.example`에 있는지, compose의 안전 설정(env_file 없음 · 메모리 상한 · APP_PORT 필수 · db 상태 검사) · 베이스 이미지 태그 · `# syntax=` 없음 · db-backup 사이드카(db와 같은 이미지 · 스크립트와 backend의 백업 마운트는 읽기 전용 · `APP_BACKUP_DIR`) · HR 응답 상한 × 25가(EQUIS 응답과 겹쳐도) backend 메모리 절반 안 · nginx `/api/admin/hr-sync`(기한이 부서 + 직원 피드보다 길고 나머지 지시어는 `/api/`와 같음) · `/api/imports`(기한이 줄 서기 + 자식 + 그림 검사보다 길고 본문이 Word 한도보다 큼, 나머지는 `/api/`와 같음) · DB에 넣는 가장 큰 파일 × 4가 db-backup 메모리 절반 안을 본다. 새 env는 이 시험이 세 곳을 대조한다.

## 스크립트 — `scripts/`

개발용이라 서버에서 돌리지 않는다(배포 이미지에 없다).

- `build_font_coverage`(fontTools — dev 의존성)
- `fake_hr_server`(가짜 HR 웹훅 — 합성 부서 넷 · 직원 여덟, 장면 normal · empty · count-mismatch · mass-leave, 실행법은 파일 머리)
- `fake_smtp_server`(가짜 SMTP — asyncio, 기본 127.0.0.1:9788, `--out` 폴더에 받은 그대로 `<n>.eml`(봉투는 `X-Envelope-*` 머리 줄), `--reject` 550 · `--tempfail` 451 · `--auth` PLAIN · `--tls starttls|tls` · `--data-delay`, 시험은 `start_server`를 빈 포트에 진짜 소켓으로 띄움 — 시험용 장면은 `FakeSmtpState`의 `rcpt_replies` · `drop_after` · `busy_after` · `ready_delay` 등)
- `fake_ai_server`(가짜 사내 AI — OpenAI 호환, 기본 127.0.0.1:9789, 구분 줄 안 `task`(translate · check · correct · terms · ping)로 답을 고르고 열쇠(`key`)는 받은 그대로 돌려주며 번역은 정해 둔 한글 낱말 · 숫자 뒤 단위만 영어로, `POST /_mode`로 503 · slow · fence · drop-number · cut · null을 돌리는 중에 바꿈, 시험은 `build_server(0)`을 빈 포트에 진짜 소켓으로 띄움 — 배선 확인용이지 품질 근거가 아니다. 번역은 `KO_TO_EN`의 낱말뿐이라 스모크 문서도 그 낱말로만 쓴다. 점검 보고서의 용어는 `SPLIT_TERMS`의 것만 찾는다 — 배지를 media와 medium으로 옮긴 짝이 있어야 하나가 나온다)
- `fake_equis_server`(가짜 EQUIS 조회 웹훅 — 합성 문서 여섯, 기본 127.0.0.1:9790, `POST /_mode`로 normal · approved · down · slow · unfiltered를 돌리는 중에 바꿈, 시험은 `build_server(0)`. 행에는 실제 표의 함정이 들어 있다 — `equis.md`)
- `make_import_samples`(스모크 23~26과 시연이 올리는 합성 Word 다섯과 SOP의 출력물 PDF — SOP(국문 → 영문 세트, 회사 문서처럼 머리말 표 · 스타일로 준 테두리 · 회색 머리 행) · WI · 거절 셋, `python -m scripts.make_import_samples --out <폴더>`, docx 짓기는 `tests/word/docx_factory.py` · `shapes.py`를 불러 쓰므로 저장소 안에서만(배포 이미지에는 tests · scripts가 없다), 바이트가 매번 같고, 진짜로 그려지는 EMF를 직접 쓴다 — 시험 쪽 `make_emf`는 머리만 있다). PDF는 `import_sample_print.py` · `.typ`가 그 Word를 읽어 Typst로 짠다 — 글을 따로 적지 않아 둘이 어긋나지 않고, 쪽은 Word가 나눴다고 적은 자리(`PAGE_STARTS`)에서 넘긴다.
