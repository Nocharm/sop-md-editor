# frontend/scripts

## pw-smoke.mjs — 한 언어 한 바퀴 스모크

브라우저(시스템 Chrome + playwright-core)로 1단계 한 바퀴를 여덟 단계로 돈다. 단계마다 `ok <번호> <이름>` 또는 `FAIL <번호> <이름>: <까닭>`을 찍고, 실패하면 그 화면을 `.dev/smoke/<번호>-<이름>.png`(저장소 루트 기준, git이 무시)에 남기고 멈춘다(종료 코드 1).

1. new-document — qa.member로 새 SOP 문서(ko) 만들기 → 편집 화면
2. insert-blocks — 장 `# 5` · 조항 `## 5.1` · Why 상자(안에 글과 아이콘 `:icon[goggles]`, 임시 등록) · 병합 표 · 그림 넣기 → Saved · 미리보기에 `colspan` · 아이콘 · 그림, 표와 그림은 상자 밖
3. renumber — `## 9.9` → `number_out_of_order` → 번호 다시 매기기 → `5.2`, 경고 사라짐
4. conflict — 둘째 탭이 먼저 저장 → 첫 탭 충돌 막대 → 내 글 복사 · 다시 열기
5. read-only-other-user — prod.member는 읽기 전용 + 까닭
6. pdf-draft — PDF 받기(`%PDF` · 파일 이름 `_DRAFT`)
7. freeze-publish-next-compare — 얼림(막히면 머리 칸을 채우고 다시) → 읽기 전용 → 발행 → 참고용 띠 · 그림과 아이콘이 그대로 보임 → 다음 판 → 판 1과 비교(같음 접힘)
8. admin-promote-icon — dev.admin이 아이콘 goggles를 정식으로

### 돌리기 (처음 한 번 + 매번)

**새 DB**로 시작한다 — 아이콘 키 `goggles`와 문서 번호가 겹치면 2 · 7 · 8단계가 실패한다. backend와 frontend는 저장소 루트에서 각각 터미널 하나씩.

```bash
# 터미널 1 — backend :8787, 새 sqlite 파일
cd backend
rm -f smoke.db
DATABASE_URL=sqlite+aiosqlite:///./smoke.db AUTH_MODE=dev APP_SYSADMINS=dev.admin .venv/bin/uvicorn app.main:app --port 8787

# 터미널 2 — frontend :3787
cd frontend
npm install && npm run dev

# 터미널 3 — 스모크(처음 한 번 playwright-core를 저장소에 기록 없이 설치)
cd frontend
npm i --no-save playwright-core@1.66.1
cd ..
node frontend/scripts/pw-smoke.mjs
```

```powershell
# 터미널 1 — backend :8787, 새 sqlite 파일
cd backend
Remove-Item -ErrorAction SilentlyContinue smoke.db
$env:DATABASE_URL = "sqlite+aiosqlite:///./smoke.db"; $env:AUTH_MODE = "dev"; $env:APP_SYSADMINS = "dev.admin"
.venv\Scripts\uvicorn app.main:app --port 8787

# 터미널 2 — frontend :3787
cd frontend
npm install; npm run dev

# 터미널 3 — 스모크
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
| `SHOTS=1` | 통과한 단계의 화면도 `.dev/smoke/shots/`에 남긴다(보고용 — 4a 충돌 막대 · 5a 다른 사람 읽기 전용 · 7a 얼림 막힘 · 7b 발행 화면 포함) |

```bash
HEADED=1 BASE_URL=http://localhost:3787 node frontend/scripts/pw-smoke.mjs
```

```powershell
$env:HEADED = "1"; $env:BASE_URL = "http://localhost:3787"; node frontend/scripts/pw-smoke.mjs
```

### 알아 둘 것

- 시스템에 Chrome이 있어야 한다(`channel: "chrome"`). 3 · 4단계는 자동 저장 3초를 기다려 한 번 도는 데 1~2분 걸린다.
- 6 · 7단계는 서버가 Typst로 PDF를 조판한다 — backend 의존성이 깔려 있어야 한다.
- 스크립트는 로그인 대신 dev 모드(`smde.devUser` · `X-Dev-User`)를 쓴다 — `AUTH_MODE=dev`가 아닌 서버에는 돌리지 않는다. 운영 · 개발 서버 DB에 돌리지 않는다(문서 · 아이콘이 남는다).
- 화면 문구는 영어(`smde.lang=en`)로 맞춰 읽는다.
