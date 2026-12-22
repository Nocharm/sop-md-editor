# frontend/scripts

## pw-smoke.mjs — 한 언어 한 바퀴 + 두 언어 + 백업 탭 + 직원 동기화 탭 스모크

브라우저(시스템 Chrome + playwright-core)로 1단계 한 바퀴(1~8)와 2단계 두 언어(9~11), 관리 백업 탭(12), 관리 직원 동기화 탭(13)을 열세 단계로 돈다. 단계마다 `ok <번호> <이름>` 또는 `FAIL <번호> <이름>: <까닭>`을 찍고, 실패하면 그 화면을 `.dev/smoke/<번호>-<이름>.png`(저장소 루트 기준, git이 무시)에 남기고 멈춘다(종료 코드 1).

1. new-document — qa.member로 새 SOP 문서(ko) 만들기 → 편집 화면
2. insert-blocks — 장 `# 5` · 조항 `## 5.1` · Why 상자(안에 글과 아이콘 `:icon[goggles]`, 임시 등록) · 병합 표 · 그림 넣기 → Saved · 미리보기에 `colspan` · 아이콘 · 그림, 표와 그림은 상자 밖
3. renumber — `## 9.9` → `number_out_of_order` → 번호 다시 매기기 → `5.2`, 경고 사라짐
4. conflict — 둘째 탭이 먼저 저장 → 첫 탭 충돌 막대 → 내 글 복사 · 다시 열기
5. read-only-other-user — prod.member는 읽기 전용 + 까닭
6. pdf-draft — PDF 받기(`%PDF` · 파일 이름 `_DRAFT`)
7. freeze-publish-next-compare — 얼림(막히면 머리 칸을 채우고 다시) → 읽기 전용 → 발행 → 참고용 띠 · 그림과 아이콘이 그대로 보임 → 다음 판 → 판 1과 비교(같음 접힘)
8. admin-promote-icon — dev.admin이 아이콘 goggles를 정식으로
9. add-language — 7단계가 연 판 2(ko)에 `+ English` → `lang=en` · 영어 원문의 블록 표지 차례가 한국어와 같음 → 첫 장 제목에서 `Alt+L` → 한국어 편집기가 짝 줄(API `pair-line`과 같음)로, 글자는 들어가지 않음
10. pair-view — 영어 문단에만 수 하나(` 30 min`) → 짝 보기 → 살펴볼 행 수 ≥ 1 → `Next`로 숫자 다름 행까지 → 그 행 영어 칸 두 번 누름 → 영어 편집기가 그 줄로
11. two-set-pdf — 영어 장 이름 번역 · 두 언어 Rev. 2 · 영어에만 문단 하나 → 얼림이 한국어 `pair_missing` 하나로 막힘 → 그 줄 누름 → 한국어 검사 알약의 고치기 → 얼림 → PDF 이름 `_en-ko.pdf` · API로 받은 PDF가 `%PDF`
12. admin-backups — 스크립트가 `backend/smoke-backups/`에 새 심장박동 파일 `.alive-sop-md-editor`와 알려진 바이트의 `sop-md-editor_20261222-060000.dump`를 만든다 → dev.admin 관리 → Backups → 상태 돎 · 그 파일 줄 → 받기 바이트가 같음 → 지금 백업 → 기다리는 줄(사이드카가 없어 집히지 않음) · API `pending`이 waiting
13. admin-directory-sync — dev.admin 관리 → 직원 동기화(Directory sync) → 설정됨 · 자동 꺼짐 → 미리 보기(가짜 HR의 normal 장면: 새 직원 8 · 새 부서 4) → 지금 동기화(새 DB · normal 장면은 비활성 · 부서 지움이 없어 확인 창이 뜨지 않아야 한다) → 만든 수 8 · 기록 맨 위 줄이 수동(manual) · 성공 → API `/api/directory/employees?q=hr.alpha`가 hr.alpha를 찾음 → 동기화 뒤 고아 부서 응답이 빈 목록 · 빈 상태

### 돌리기 (처음 한 번 + 매번)

**새 DB**로 시작한다 — 아이콘 키 `goggles`와 문서 번호가 겹치면 2 · 7 · 8단계가 실패한다. 터미널 넷 — 가짜 HR 서버(13단계), backend, frontend, 스모크.

```bash
# 터미널 1 — 가짜 HR 서버 :9787(13단계, backend/ 에서 — 합성 직원 · 부서, 표준 라이브러리만)
cd backend
.venv/bin/python -m scripts.fake_hr_server --port 9787

# 터미널 2 — backend :8787, 새 sqlite 파일
cd backend
rm -f smoke.db
rm -rf smoke-backups   # 12단계가 폴더를 새로 만든다 — 지난 요청 줄은 DB와 함께 사라진다
DATABASE_URL=sqlite+aiosqlite:///./smoke.db AUTH_MODE=dev APP_SYSADMINS=dev.admin APP_BACKUP_DIR=./smoke-backups N8N_HR_URL=http://127.0.0.1:9787/webhook/hr N8N_HR_TOKEN=fake-hr-token .venv/bin/uvicorn app.main:app --port 8787

# 터미널 3 — frontend :3787
cd frontend
npm install && npm run dev

# 터미널 4 — 스모크(처음 한 번 playwright-core를 저장소에 기록 없이 설치)
cd frontend
npm i --no-save playwright-core@1.66.1
cd ..
node frontend/scripts/pw-smoke.mjs
```

```powershell
# 터미널 1 — 가짜 HR 서버 :9787(13단계, backend\ 에서)
cd backend
.venv\Scripts\python -m scripts.fake_hr_server --port 9787

# 터미널 2 — backend :8787, 새 sqlite 파일
cd backend
Remove-Item -ErrorAction SilentlyContinue smoke.db
Remove-Item -Recurse -ErrorAction SilentlyContinue smoke-backups   # 12단계가 폴더를 새로 만든다
$env:DATABASE_URL = "sqlite+aiosqlite:///./smoke.db"; $env:AUTH_MODE = "dev"; $env:APP_SYSADMINS = "dev.admin"; $env:APP_BACKUP_DIR = "./smoke-backups"
$env:N8N_HR_URL = "http://127.0.0.1:9787/webhook/hr"; $env:N8N_HR_TOKEN = "fake-hr-token"   # 13단계 — HR_SYNC_ENABLED는 켜지 않는다
.venv\Scripts\uvicorn app.main:app --port 8787

# 터미널 3 — frontend :3787
cd frontend
npm install; npm run dev

# 터미널 4 — 스모크
cd frontend
npm i --no-save playwright-core@1.66.1
cd ..
node frontend/scripts/pw-smoke.mjs
```

### 옵션

| 환경 변수 | 뜻 |
|---|---|
| `BASE_URL` | 프런트 주소(기본 `http://localhost:3787`) — `/api`도 이 주소로 간다(Next 프록시) |
| `HEADED=1` | 창을 띄워 본다(기본은 headless) |
| `SHOTS=1` | 통과한 단계의 화면도 `.dev/smoke/shots/`에 남긴다(보고용 — 4a 충돌 막대 · 5a 다른 사람 읽기 전용 · 7a 얼림 막힘 · 7b 발행 화면 · 10a 짝 보기 숫자 다름 행 · 11a 두 언어 얼림 막힘 포함, 11단계의 PDF는 `11-two-set.pdf`) |

```bash
HEADED=1 BASE_URL=http://localhost:3787 node frontend/scripts/pw-smoke.mjs
```

```powershell
$env:HEADED = "1"; $env:BASE_URL = "http://localhost:3787"; node frontend/scripts/pw-smoke.mjs
```

### 알아 둘 것

- 시스템에 Chrome이 있어야 한다(`channel: "chrome"`). 3 · 4단계는 자동 저장 3초를 기다려 한 번 도는 데 1~2분 걸린다.
- 6 · 7 · 11단계는 서버가 Typst로 PDF를 조판한다 — backend 의존성이 깔려 있어야 한다.
- 9~11단계는 7단계가 연 판 2에서 이어 간다 — 한 단계만 따로 돌릴 수 없다. 12단계는 다른 단계와 독립이지만 backend에 `APP_BACKUP_DIR=./smoke-backups`가 있어야 한다(없으면 상태가 `off`로 실패). 13단계도 독립이지만 가짜 HR 서버와 backend `N8N_HR_URL` · `N8N_HR_TOKEN`이 있어야 하고(없으면 설정됨이 거짓이라 실패), `HR_SYNC_ENABLED`는 켜지 않는다(꺼짐을 확인한다). 새 DB여야 새 직원 8 · 새 부서 4가 맞는다 — 같은 DB에 두 번 돌리면 미리 보기 수가 달라 실패한다.
- 스크립트는 로그인 대신 dev 모드(`smde.devUser` · `X-Dev-User`)를 쓴다 — `AUTH_MODE=dev`가 아닌 서버에는 돌리지 않는다. 운영 · 개발 서버 DB에 돌리지 않는다(문서 · 아이콘이 남는다).
- 화면 문구는 영어(`smde.lang=en`)로 맞춰 읽는다.
