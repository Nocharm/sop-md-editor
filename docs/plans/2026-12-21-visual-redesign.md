# 화면 모양 개편 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 1단계 화면을 sop-archivist와 다른 앱으로 보이게 — 배치 C(왼쪽 막대 · 큰 머리 · 접은 도구 줄 · 검사 알약), 모노 아연 토큰, 사람마다 포인트 색, 흑백 미리보기, PDF 본문 Pretendard.

**Architecture:** 색 · 모서리 · 글꼴은 `tokens.css` 한 파일과 `next/font/local`에서 바꾸고, 부품은 토큰 이름만 쓴다. 상단 막대를 왼쪽 막대(`Rail`)와 화면마다의 `PageHeader`로 바꾸고, 편집 화면은 판 단추를 머리로 올리고 검사 칸을 알약 + 펼침 판으로 옮긴다. 포인트 색은 `<html data-accent>` 하나로, 저장은 `localStorage`. PDF는 Typst 글꼴 목록 첫째만 바꾼다.

**Tech Stack:** Next.js 16 · React 19 · Tailwind 4 · vitest(jsdom) · Playwright 스모크(시스템 Chrome) · Typst(PyPI `typst`) · fontTools(dev).

**Spec:** [`docs/specs/2026-12-21-visual-redesign-design.md`](../specs/2026-12-21-visual-redesign-design.md)(V1~V10, 승인 2026-12-21). 제품 설계는 [`2026-12-21-sop-md-editor-design.md`](../specs/2026-12-21-sop-md-editor-design.md).

## Global Constraints

- 원시 색 값은 `frontend/src/styles/tokens.css`에만, **모두 6자리 hex**(`#rrggbb`) — 대비 시험이 이 파일을 읽는다. 부품은 Tailwind 토큰 이름(`bg-surface` · `text-ink-3` …)만.
- 글자 대비: 흰 바탕 위 글 · 단추 글 · 칩 글은 4.5:1 이상. `ink-4`는 글자에 쓰지 않는다(설계 6.1).
- 견본 id는 정확히 `indigo` · `green` · `amber` · `rose` · `slate` · `mono`, 기본 `indigo`, 저장 열쇠 `smde.accent`, 적용 속성 `<html data-accent="…">`.
- 포인트 색을 쓰지 않는 곳: 주 단추(`ink` 바탕), 상태 칩, 미리보기 안 문서 내용.
- 모서리 4px(`rounded-full`만 예외).
- 판 단추는 서버 `RevisionOut.actions`만 그린다 — 화면에 판정을 만들지 않는다(1단계 규칙).
- effect · 타이머는 `src/lib/use-*.ts`에만(ESLint), 모달은 네이티브 `<dialog>`, 새 의존성 없음(아이콘은 인라인 SVG).
- 글꼴 파일은 저장소에(서버 빌드는 밖에서 못 받는다), OFL 라이선스 파일과 출처 · 버전을 `licenses/README.md`에.
- testid는 지킨다. 부품을 옮겨 스모크가 한 번 더 눌러야 하면(메뉴 열기) 같은 커밋에서 스모크를 고치되 **단계 · 기대값은 낮추지 않는다**.
- 문구는 en · ko 한 쌍(`i18n-messages.test.ts`).
- 하위 에이전트는 서버 · 브라우저를 띄우지 않는다. 화면 확인 · 스모크는 메인 세션.
- sop-archivist는 읽기만.

## Review Focus

1. **긴 제목 · 긴 문서 번호**(120자 제목, 40자 번호) — 큰 머리에서 줄을 바꿔 감싸되 오른쪽 단추 · 저장 상태를 덮지 않는다. → T8 화면 확인(긴 제목 문서를 만들어 1080px · 1600px 그림).
2. **좁은 창 1080px** — 두 칸 편집 화면에서 머리 단추가 한 줄을 넘으면 감싸지고, 검사 알약이 미리보기 마지막 줄을 가리지 않는다(미리보기 아래 여백). → T5 단계(아래 여백 클래스) · T8 그림.
3. **키보드만으로** — 막대 · 메뉴 · 알약을 Tab으로 가고 Esc로 닫으면 포커스가 연 단추로 돌아간다. → T3 `use-dismiss` 시험.
4. **저장값이 깨졌거나 localStorage가 막힌 브라우저**(사생활 모드에서 접근이 throw) — 기본색으로 그리고 화면이 죽지 않는다. → T4 `accent.test.ts`(throw하는 storage) · 머리 스크립트 시험.
5. **검사 100개 이상** — 펼친 판이 화면 높이를 넘지 않고 안에서 굴러간다. → T5 `check-pill.test.tsx`(판에 높이 한도 · overflow 클래스) · T8 그림.

## 작업 차례 · 브랜치

차례대로 하나씩, 브랜치마다 `main`에 `--no-ff`로 합치고 지운다(1단계와 같다). 시작 전(T1 앞) 메인 세션이 지금 `main`으로 스모크를 `SHOTS=1`로 돌려 그림을 `.dev/smoke/before/`에 둔다 — 마지막 보고의 "지금" 그림이다.

| # | 브랜치 | 한 문장 |
|---|---|---|
| T1 | `feat/visual-1-tokens` | 모노 아연 토큰 · 포인트 견본 블록 · 상태 칩 · 검정 주 단추, 대비 시험 |
| T2 | `feat/visual-2-fonts-preview` | 원문 칸 JetBrains Mono, 미리보기는 흑백 · 문서 전용 토큰 |
| T3 | `feat/visual-3-rail-header` | 상단 막대를 왼쪽 막대와 화면 머리로 |
| T4 | `feat/visual-4-accent` | "나" 메뉴에서 포인트 색 고르기, 첫 그림 전에 적용 |
| T5 | `feat/visual-5-editor` | 편집 화면 — 머리 단추 · ⋯ · 접은 넣기 · 검사 알약 · 미리보기 끄기 |
| T6 | `feat/visual-6-screens` | 문서 목록 표 · 종류 거르기, 문서 · 비교 · 관리 · 로그인을 같은 머리로 |
| T7 | `feat/visual-7-pdf-font` | PDF 본문 Pretendard(Nanum · Noto는 뒤로) |
| T8 | (메인 세션) | 전체 시험 · 스모크 · 화면 그림 · 문서 정리 · 최종 검토 |

---

### Task 1: 모노 아연 토큰 · 상태 칩 · 주 단추

**Files:**
- Modify: `frontend/src/styles/tokens.css`, `frontend/src/app/globals.css`, `frontend/src/components/ui/button.tsx`
- Create: `frontend/src/components/ui/status-chip.tsx`, `frontend/src/styles/tokens.test.ts`, `frontend/src/components/ui/status-chip.test.tsx`
- Modify: `frontend/src/app/documents/[id]/revisions/[rid]/page.tsx`(`STATE_CLASS` 지우고 칩), `frontend/src/components/documents/document-list.tsx` · `revision-list.tsx`(상태를 글로만 보이는 자리를 칩으로)

**Interfaces:**
- Produces: 토큰 `--primary` · `--on-primary` · `--accent-soft` · `--accent-soft-ink` · `--status-{draft,frozen,published}-{bg,ink,line}` · `--rail` · `--rail-line` · `--radius`(4px), `[data-accent="<id>"]` 여섯 블록(각각 `--accent` · `--accent-hover` · `--on-accent` · `--accent-soft` · `--accent-soft-ink` · `--focus`), `:root` 기본 = indigo. Tailwind 이름 `primary` · `on-primary` · `accent-soft` · `accent-soft-ink` · `status-*` · `rail` · `rail-line`, `--radius-sm` · `--radius-md` · `--radius-lg`를 `var(--radius)`로.
- Produces: `StatusChip({ state: RevisionState; testId?: string }): JSX.Element` — `<span data-testid={testId} data-state={state}>` + `t("revision.state.<state>")`.
- `chrome-*` 토큰은 T3까지 남긴다(상단 막대가 아직 쓴다) — 값만 모노 아연에 맞춰(검정 막대).

- [x] **Step 1: 대비 시험을 먼저 쓴다** — `tokens.test.ts`가 `node:fs`로 `tokens.css`를 읽어 선택자 블록마다 `--이름: #hex`를 모은다(hex 아닌 값이면 실패 — "tokens.css colour values must be #rrggbb so the contrast test can read them"). WCAG 상대 휘도로 잰다:
  ```ts
  it.each(["--ink", "--ink-2", "--ink-3"])("%s on --bg is at least 4.5:1", (name) => expect(contrast(root[name], root["--bg"])).toBeGreaterThanOrEqual(4.5));
  it.each(ACCENT_IDS)("accent %s passes text, button and soft contrast", (id) => {
    const a = { ...root, ...accentBlocks[id] };
    expect(contrast(a["--accent"], "#ffffff")).toBeGreaterThanOrEqual(4.5);
    expect(contrast(a["--on-accent"], a["--accent"])).toBeGreaterThanOrEqual(4.5);
    expect(contrast(a["--accent-soft-ink"], a["--accent-soft"])).toBeGreaterThanOrEqual(4.5);
  });
  it.each(["draft", "frozen", "published"])("status %s chip text is at least 4.5:1", (s) => expect(contrast(root[`--status-${s}-ink`], root[`--status-${s}-bg`])).toBeGreaterThanOrEqual(4.5));
  it("primary button text is at least 4.5:1", () => expect(contrast(root["--on-primary"], root["--primary"])).toBeGreaterThanOrEqual(4.5));
  it("has exactly the six accent blocks", () => expect(Object.keys(accentBlocks).sort()).toEqual([...ACCENT_IDS].sort()));
  ```
  `ACCENT_IDS`는 이 시험 안의 배열로 둔다(T4가 `lib/accent.ts`로 옮겨 시험이 그것을 import).
- [x] **Step 2:** `npx vitest run src/styles/tokens.test.ts` — FAIL(블록 · 토큰 없음, oklch 값).
- [x] **Step 3: 토큰을 쓴다** — 설계 6.1 표 · 6.2 견본 시작 값, `warn` · `danger`도 hex로 옮긴다(지금 색에 가깝게). 상태 칩: draft 호박 · frozen 회청 · published 초록(흐린 바탕 · 진한 글 · 테두리). `globals.css` `@theme`에 새 이름과 반지름.
- [x] **Step 4:** `button.tsx` primary → `bg-primary text-on-primary`(포인트 색 아님), 호버는 `--primary` 기준 한 단계(토큰 `--primary-hover`를 더해도 된다).
- [x] **Step 5: 상태 칩** — `status-chip.test.tsx`: 세 상태의 `data-state` · en 글(Draft · Frozen · Published). 편집 화면 머리의 `revision-state` testid · `data-state`는 그대로(스모크가 기다린다).
- [x] **Step 6:** `npx vitest run && npm run lint && npx tsc --noEmit -p tsconfig.json` — 초록.
- [x] **Step 7: Commit** — `feat(ui): mono zinc tokens, status chips and a black primary button — 모노 아연 토큰 · 상태 칩 · 검정 주 단추`(+ PROGRESS 한 줄).

### Task 2: 원문 칸 JetBrains Mono · 흑백 미리보기

**Files:**
- Create: `frontend/src/app/fonts/JetBrainsMono-latin-wght.woff2`(npm `@fontsource-variable/jetbrains-mono@5.3.1`의 `files/jetbrains-mono-latin-wght-normal.woff2` — `npm pack`으로 받아 복사, 라이선스는 꾸러미의 `LICENSE`), `frontend/src/app/fonts/licenses/JetBrainsMono-OFL.txt`, `frontend/src/app/preview-css.test.ts`
- Modify: `frontend/src/app/fonts.ts`, `frontend/src/app/fonts/licenses/README.md`, `frontend/src/app/layout.tsx`(두 글꼴 변수), `frontend/src/styles/tokens.css`, `frontend/src/app/preview.css`

**Interfaces:**
- Produces: `fontMono`(`--font-jetbrains`), `--font-mono: var(--font-jetbrains), var(--font-pretendard), monospace`, 문서 전용 토큰 `--doc-ink` · `--doc-ink-2` · `--doc-line` · `--doc-rule`(Why 띠 — PDF `luma(60%)` ≈ `#999999`) · `--doc-sunken` · `--font-doc-mono`(`ui-monospace, "SF Mono", Consolas, monospace`).

- [x] **Step 1: 미리보기 흑백 지킴 시험** — `preview-css.test.ts`가 `preview.css`를 읽어: `var(--accent`가 없다, `var(--font-mono)`가 없다(`--font-doc-mono`만), 상태 색 토큰(`--status-`)이 없다. 실패 메시지에 고치는 법("use the --doc-* tokens: the preview must look like the greyscale PDF — design V4").
- [x] **Step 2:** 그 시험 FAIL 확인.
- [x] **Step 3:** `preview.css`의 링크 · Why 상자 띠(2px `--doc-rule`) · 코드 글꼴을 문서 토큰으로. 검사 표시(임시 아이콘 점선 · 빠진 그림 경고)는 `warn` · `danger` 그대로(설계 6.3 — 편집 도움 표시).
- [x] **Step 4:** `fonts.ts`에 `fontMono`(`display: "swap"`), `layout.tsx` `<html className>`에 두 변수, `licenses/README.md`에 출처 · 버전.
- [x] **Step 5:** `npx vitest run && npm run lint && npx tsc --noEmit -p tsconfig.json && npm run build` — 초록, build 경고 0(next dev를 먼저 내린다).
- [x] **Step 6: Commit** — `feat(ui): JetBrains Mono for the source pane and a greyscale preview — 원문 칸 고정폭 · 흑백 미리보기`.

### Task 3: 왼쪽 막대 · 화면 머리

**Files:**
- Create: `frontend/src/components/rail.tsx`, `frontend/src/components/rail.test.tsx`, `frontend/src/components/page-header.tsx`, `frontend/src/components/ui/icons.tsx`, `frontend/src/components/ui/menu.tsx`, `frontend/src/lib/use-dismiss.ts`, `frontend/src/lib/use-dismiss.test.tsx`
- Delete: `frontend/src/components/top-bar.tsx`
- Modify: `frontend/src/app/layout.tsx`(가로: `Rail` + `main`), `frontend/src/components/documents/document-list.tsx` · `frontend/src/app/documents/[id]/page.tsx` · `frontend/src/app/documents/[id]/revisions/[rid]/page.tsx` · `frontend/src/app/documents/[id]/compare/page.tsx` · `frontend/src/app/admin/page.tsx`(머리를 `PageHeader`로 — 기존 testid는 `PageHeader`의 `testId`로 넘긴다), `frontend/src/lib/i18n-messages.ts`(`top-bar.*` → `rail.*`), `frontend/src/styles/tokens.css` · `globals.css`(`chrome-*` 지움), `frontend/scripts/pw-smoke.mjs`(아래), `frontend/CLAUDE.md`(구조 줄)

**Interfaces:**
- Produces: `useDismiss(ref: RefObject<HTMLElement | null>, isOpen: boolean, onClose: () => void): void` — 열린 동안 바깥 `pointerdown` · `Escape`면 `onClose`(Escape는 연 단추로 포커스를 돌리는 것까지 `Menu`가 한다).
- Produces: `Menu({ trigger: (props) => ReactNode; children; align?: "start" | "end"; placement?: "below" | "above" | "right"; testId: string })` — 연 단추 `aria-expanded` · `aria-haspopup`, 판 `role="menu"` 아님(안에 select가 있다) → `role="dialog"` + `aria-label`. T5의 `⋯` · `+ Insert`도 이것을 쓴다.
- Produces: `PageHeader({ crumbs?: { label: string; href?: string }[]; title: ReactNode; meta?: ReactNode; actions?: ReactNode; testId?: string })`.
- Produces: testid `rail` · `rail-documents` · `rail-admin`(관리자만) · `rail-me`(단추) · `rail-me-menu` · `rail-user`(이름) · `rail-version` · `rail-lang` · `rail-dev-user`(dev 모드만). 막대 항목은 `aria-label` + 호버 툴팁(`title` 말고 보이는 툴팁 — 아이콘만 있는 표시는 설명 상자가 기본), 지금 화면 항목은 `bg-accent-soft text-accent-soft-ink`.

- [x] **Step 1: 시험 먼저** — `use-dismiss.test.tsx`: 바깥 누름 → 닫힘, 안쪽 누름 → 그대로, Escape → 닫힘, 닫힌 동안은 듣지 않음. `rail.test.tsx`(dom-harness): `is_sysadmin`일 때만 `rail-admin`, `rail-me`를 누르면 `rail-me-menu`, Escape로 닫히고 `rail-me`에 포커스, dev 모드만 `rail-dev-user`, `rail-lang`을 ko로 바꾸면 `<html lang="ko">`, 이름은 `displayPersonNameForLang`(이름이 비면 로그인 id), 지금 경로의 항목에 `aria-current="page"`.
- [x] **Step 2:** FAIL 확인.
- [x] **Step 3:** `use-dismiss.ts` · `menu.tsx` · `icons.tsx`(문서 · 관리 · 사람 · 더보기 · 펼침 · 검사, 가는 선 16px, `aria-hidden`) · `rail.tsx`(상단 막대의 모든 것을 옮긴다 — 새 기능 없음, 버전은 `rail-version` 툴팁 · 메뉴 안) · `page-header.tsx`.
- [x] **Step 4:** `layout.tsx`와 다섯 화면의 머리를 바꾼다. 경로(crumbs)는 문서 → 판 순, 큰 제목은 약 28px · 굵게, 메타 줄은 번호 · Rev. · 언어 · 상태 칩.
- [x] **Step 5: 스모크** — `pw-smoke.mjs`의 `top-bar-dev-user`를 읽는 자리(지금 178줄)를 `rail-me` 누르기 → `rail-dev-user` 값 읽기 → Escape로. 기대값 그대로.
- [x] **Step 6:** `npx vitest run && npm run lint && npx tsc --noEmit -p tsconfig.json` — 초록.
- [x] **Step 7: Commit** — `feat(ui): replace the top bar with a left rail and page headers — 상단 막대를 왼쪽 막대 · 화면 머리로`.

### Task 4: 포인트 색 고르기

**Files:**
- Create: `frontend/src/lib/accent.ts`, `frontend/src/lib/accent.test.ts`
- Modify: `frontend/src/app/layout.tsx`(`<head>` 인라인 스크립트), `frontend/src/components/rail.tsx` · `rail.test.tsx`(견본), `frontend/src/lib/i18n-messages.ts`(`rail.accent` · `accent.<id>` en · ko), `frontend/src/styles/tokens.test.ts`(`ACCENT_IDS`를 import)

**Interfaces:**
- Produces (`lib/accent.ts`): `ACCENT_IDS: readonly ["indigo","green","amber","rose","slate","mono"]` · `type AccentId` · `DEFAULT_ACCENT = "indigo"` · `ACCENT_STORAGE_KEY = "smde.accent"` · `normalizeAccent(value: string | null): AccentId` · `readAccent(): AccentId`(storage가 throw하면 기본) · `writeAccent(id: AccentId): void`(저장 — 실패해도 `data-accent`는 바꾼다 · 구독자 알림) · `useAccent(): [AccentId, (id: AccentId) => void]`(`useSyncExternalStore` — `i18n.tsx`의 `useLang`과 같은 꼴) · `ACCENT_BOOT_SCRIPT: string`(`ACCENT_IDS`로 지은 한 줄 IIFE — 저장값이 허용 값이면 `document.documentElement.dataset.accent`에, 아니면 기본, 전체를 `try/catch`).

- [x] **Step 1: 시험 먼저** — `accent.test.ts`: 모르는 값 · null → `indigo`, `writeAccent("green")` → storage `green` · `<html data-accent="green">`, storage가 throw하는 브라우저(`vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => { throw new Error("blocked"); })`)에서 `readAccent()` = `indigo`이고 `writeAccent`가 던지지 않음, `new Function(ACCENT_BOOT_SCRIPT)()`가 저장값 `rose`면 `rose`, `"<img>"`면 `indigo`. `rail.test.tsx`: 견본 여섯(`rail-accent-<id>`, `aria-pressed`, 이름 `aria-label`), 누르면 `data-accent` 바뀜.
- [x] **Step 2:** FAIL 확인.
- [x] **Step 3:** `accent.ts` · 머리 스크립트(`<script dangerouslySetInnerHTML={{ __html: ACCENT_BOOT_SCRIPT }} />`을 `<head>`에 — `<html suppressHydrationWarning>`은 이미 있다) · "나" 메뉴의 견본 줄(색 점 + 고른 것에 테두리).
- [x] **Step 4:** `npx vitest run && npm run lint && npx tsc --noEmit -p tsconfig.json` — 초록.
- [x] **Step 5: Commit** — `feat(ui): per-user accent colour kept in the browser — 사람마다 포인트 색(브라우저 저장)`.

### Task 5: 편집 화면 틀

**Files:**
- Create: `frontend/src/components/editor/check-pill.tsx`, `frontend/src/components/editor/check-pill.test.tsx`, `frontend/src/lib/revision-actions-model.ts`, `frontend/src/lib/revision-actions-model.test.ts`, `frontend/src/components/editor/insert-toolbar.test.tsx`
- Modify: `frontend/src/components/editor/source-editor.tsx` · `source-editor.test.tsx`, `frontend/src/app/documents/[id]/revisions/[rid]/page.tsx`, `frontend/src/components/revisions/revision-actions.tsx` · `revision-actions.test.tsx`, `frontend/src/components/editor/insert-toolbar.tsx`, `frontend/src/components/editor/check-panel.tsx`(판 안 내용으로), `frontend/src/lib/i18n-messages.ts`, `frontend/scripts/pw-smoke.mjs`, `frontend/CLAUDE.md`

**Interfaces:**
- Produces: `pickPrimaryAction(actions: readonly RevisionAction[]): { primary: RevisionAction | null; rest: RevisionAction[] }` — 차례 `freeze` → `publish` → `open_next` 가운데 `actions`에 있는 첫째가 주, 나머지(`unfreeze` 등)는 `rest`(받은 차례). 판정이 아니라 놓는 자리만 — 무엇이 있는지는 서버 `actions`.
- Produces: `RevisionActions`에 `variant?: "inline" | "split"`(기본 `inline` — 문서 페이지 판 목록은 그대로), `split`은 주 단추 + `⋯`(`revision-more` → 안에 `revision-action-<action>`). testid `revision-action-<action>`은 어느 자리든 그대로.
- Produces: `SourceEditorProps.header: { crumbs: PageHeaderProps["crumbs"]; title: ReactNode; meta: ReactNode }` — 판 화면이 지어 넘기고 `SourceEditor`가 `PageHeader`에 자기 단추(저장 상태 · `history-toggle` · `pdf-download` · 판 단추)를 얹어 그린다(자동 저장 `flush`가 이 안에 있어서). 원문을 읽는 동안은 판 화면이 단추 없는 `PageHeader`.
- Produces: `CheckPill({ checks; canFix; onSelect; onFix })` — `check-pill` 단추(`check-count-block` · `check-count-warn` testid는 알약 안으로), 누르면 `check-panel`(지금 `CheckPanel` 내용 그대로 — `check-item-<i>` · `check-fix-<i>` · `check-empty`). 막음이 있으면 알약 테두리 · 글 `danger`. 판은 화면 오른쪽 아래 고정, 높이 한도(`max-h-[60vh]`) · 안에서 굴림, 항목을 눌러도 열린 채, Escape · 바깥 누름으로 닫힘(`useDismiss`).
- 넣기 막대: 밖 — `insert-heading`(select 그대로) · `insert-numbered` · `insert-bullet` · `insert-why` · `insert-table` · `insert-icon`, 안(`insert-more` → `Menu`) — `insert-note` · `insert-warning` · `insert-image`(작성자만) · `insert-hr`. 오른쪽 `renumber-run` · `preview-toggle`(`aria-pressed`, 끄면 미리보기 칸을 숨기고 원문이 넓어진다 — 미리보기 계산 · 검사는 계속).

- [x] **Step 1: 시험 먼저** — `revision-actions-model.test.ts`: `["unfreeze","publish"]` → 주 `publish` · 나머지 `["unfreeze"]`, `["open_next"]` → 주 `open_next`, `[]` → 주 null. `check-pill.test.tsx`: 막음 1 · 경고 2면 알약 글과 `data-severity="block"`, 누르면 `check-panel`, 항목을 눌러도 열림, Escape로 닫힘 · 포커스가 알약으로, 판에 `max-h-[60vh]`와 `overflow-auto`. `insert-toolbar.test.tsx`: 밖 단추 여섯, `insert-more` 안에 넷(작성자 아니면 `insert-image` 없음), `disabled`면 밖 단추와 `insert-more` 모두 막힘. `revision-actions.test.tsx`에 split: 주 단추는 primary, `revision-more` 안에 `revision-action-unfreeze`.
- [x] **Step 2:** FAIL 확인.
- [x] **Step 3:** 구현. 편집 화면 높이는 창 높이에 맞춰(머리 · 도구 줄을 뺀 나머지), 두 칸 아래에 알약 높이만큼 여백(Review Focus 2). 띠들(남긴 글 · 로그인 끝 · 충돌 · 읽기 전용 · 발행 판)은 머리 아래 지금 차례 그대로.
- [x] **Step 4:** `source-editor.test.tsx`의 검사 · 넣기 · 판 단추 시험을 새 자리로(알약 열기 · `insert-more` 열기) — **기대값은 그대로**.
- [x] **Step 5: 스모크** — `insert-image` 앞에 `insert-more` 누르기(지금 224줄), `check-panel`에서 글을 찾기 전에 `check-pill` 누르기(지금 257줄). 단계 · 기대값 그대로.
- [x] **Step 6:** `npx vitest run && npm run lint && npx tsc --noEmit -p tsconfig.json` — 초록.
- [x] **Step 7: Commit** — `feat(editor): header actions, folded insert menu and a checks pill — 편집 화면 틀(배치 C)`.

### Task 6: 문서 목록 표 · 나머지 화면 맞추기

**Files:**
- Modify: `frontend/src/components/documents/document-list.tsx`, `frontend/src/lib/documents-model.ts` · `documents-model.test.ts`, `frontend/src/components/documents/revision-list.tsx`, `frontend/src/app/documents/[id]/compare/page.tsx`, `frontend/src/app/admin/page.tsx` · `frontend/src/components/admin/*.tsx`(색 · 모서리 클래스만), `frontend/src/app/login/page.tsx`, `frontend/src/components/ui/modal.tsx`, `frontend/src/lib/i18n-messages.ts`

**Interfaces:**
- Produces: `filterDocumentsByKind(rows: readonly DocumentListRow[], kind: string | null): DocumentListRow[]`(null = 모두) — 화면 편의, 서버 판정 아님. 종류 목록은 이미 읽는 종류 API에서.
- 목록 표 열: 번호 · 제목 · 종류 · Rev. · 상태 칩 · 작성자(언어마다) · 고친 때 — 모두 지금 `row.revision`에 있는 값. 행 전체가 고리(`docs-row-<id>` 그대로), 종류 거르기 `docs-kind-filter`, New document는 머리 오른쪽 주 단추(`docs-new` 등 기존 testid 그대로).

- [x] **Step 1: 시험 먼저** — `documents-model.test.ts`에 `filterDocumentsByKind`(null → 전부, "SOP" → SOP만, 찾기와 함께 쓰면 둘 다 맞는 것만).
- [x] **Step 2:** FAIL 확인.
- [x] **Step 3:** 목록 표 · 거르기, 문서 페이지 판 목록 · 비교 · 관리 · 로그인 · 모달을 토큰 · `PageHeader` · `StatusChip`으로. 작성자 넘기기는 문서 페이지에 그대로(설계 6.6).
- [x] **Step 4:** `npx vitest run && npm run lint && npx tsc --noEmit -p tsconfig.json` — 초록.
- [x] **Step 5: Commit** — `feat(ui): document table with a kind filter and the remaining screens on the new header — 문서 목록 표 · 나머지 화면`.

### Task 7: PDF 본문 Pretendard

**Files:**
- Create: `backend/app/pdf/fonts/Pretendard-Regular.otf` · `Pretendard-Bold.otf` · `OFL-Pretendard.txt`(npm `pretendard@1.3.9` — `npm pack` 뒤 `dist/public/static/Pretendard-Regular.otf` · `Pretendard-Bold.otf`, 라이선스 `dist/LICENSE.txt`. 화면 woff2와 같은 버전)
- Modify: `backend/app/pdf/styles/sop.typ` · `wi.typ`(`font: ("Pretendard", "NanumGothic", "Noto Sans KR")`), `backend/scripts/build_font_coverage.py`(`*.ttf` + `*.otf`), `backend/app/pdf/font_coverage.json`(다시 뽑음), `backend/tests/pdf/test_glyphs.py`, `backend/tests/pdf/`의 조판 시험 하나, `docs/specs/2026-12-21-sop-md-editor-design.md` §6.8 글꼴 줄 · §9 D7 행(날짜와 함께), `backend/CLAUDE.md`(글꼴 줄이 있으면)

**Interfaces:**
- Consumes: `compute_font_coverage(font_dir) -> list[list[int]]` · `load_font_coverage() -> frozenset[int]`(그대로).

- [x] **Step 1: 시험 먼저**
  ```python
  def test_coverage_table_is_up_to_date():
      assert load_font_coverage() == expand(compute_font_coverage(FONT_DIR))  # expand: 구간 → 글자 집합

  def test_coverage_never_drops_a_font_file():
      table = load_font_coverage()
      for path in sorted(FONT_DIR.glob("*.[ot]tf")):
          assert cmap_codes(path) <= table, path.name  # 글꼴 파일 하나라도 표 밖 글자가 있으면 실패

  def test_body_font_is_pretendard_first():
      for name in ("sop.typ", "wi.typ"):
          assert '("Pretendard", "NanumGothic", "Noto Sans KR")' in (STYLES_DIR / name).read_text(encoding="utf-8")
  ```
  조판 시험: 한글 · 영문 · `≒ ㎖ ℃ ①` 한 문단을 조판한 PDF 바이트에 `Pretendard` 글꼴 이름이 있다.
- [x] **Step 2:** `.venv/bin/python -m pytest tests/pdf -q` — FAIL.
- [x] **Step 3:** 글꼴 파일 · 라이선스, `.typ` 두 파일, 덮는 글자 스크립트(`*.otf`도), `.venv/bin/python -m scripts.build_font_coverage`로 표를 다시 뽑는다.
- [x] **Step 4:** `.venv/bin/python -m pytest tests/ -q -n auto && .venv/bin/ruff check app/ tests/ scripts/` — 초록.
- [x] **Step 5:** 설계 §6.8 글꼴 줄 · D7 행을 "2026-12-21 화면 개편(V8)에서 본문 첫 글꼴을 Pretendard로, Nanum · Noto는 뒤로 남김(Noto에 없고 Nanum에만 있는 글자 65자)"로 고친다.
- [x] **Step 6: Commit** — `feat(pdf): Pretendard first for the PDF body, Nanum and Noto kept as fallbacks — PDF 본문 Pretendard`.

### Task 8: 끝까지 확인 · 문서 정리 · 최종 검토 (메인 세션)

- [x] **Step 1:** backend `pytest -n auto` · ruff, frontend `vitest` · lint · tsc · `npm run build`(경고 0), `ci/test-deploy.sh` — 모두 초록.
- [x] **Step 2:** 새 sqlite로 backend :8787 · frontend :3787을 띄워 `SHOTS=1 node frontend/scripts/pw-smoke.mjs` — 8/8.
- [x] **Step 3: 화면 그림** — 1600px · 1080px에서 문서 목록 · 문서 · 편집(초안 · 얼림 · 발행) · 검사 판 펼침 · 비교 · 관리 · "나" 메뉴, 견본 여섯 가운데 셋(indigo · amber · mono), 120자 제목 · 40자 번호 문서(Review Focus 1 · 2), 검사 100개 문서(Review Focus 5). 겹침이 보이면 이 단계에서 고친다.
- [x] **Step 4: 문서** — 설계 §6.3 화면 그림(위 막대 → 배치 C), `frontend/CLAUDE.md` 구조 줄, README가 화면을 말하면 그 절, 화면 개편 설계 머리 상태를 "구현 끝(날짜)"로, PROGRESS를 브랜치마다 한 줄로 합침.
- [x] **Step 5: 최종 검토** — 가장 강한 model의 새 검토자 하나가 T1 앞 `main`부터 끝까지 diff를 한 번(설계 V1~V10 · Global Constraints · Review Focus 기준). 고칠 것은 한 번에 모아 고친 뒤 그 고침만 다시 본다.
- [ ] **Step 6: 보고** — 지금(`.dev/smoke/before/`)/새로 나란히 놓은 HTML 아티팩트, 이 계획의 결정을 설계로 옮기고 계획 파일을 지우는 것은 사용자 확인 뒤(1단계와 같다).
