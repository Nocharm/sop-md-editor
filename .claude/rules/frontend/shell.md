---
paths:
  - "frontend/src/app/*.{ts,tsx,css}"
  - "frontend/src/app/documents/*/page*"
  - "frontend/src/styles/**"
  - "frontend/src/components/*.tsx"
  - "frontend/src/components/ui/**"
  - "frontend/src/components/documents/**"
  - "frontend/src/components/settings/**"
  - "frontend/src/app/settings/**"
  - "frontend/src/lib/{accent,text-size,screen-lang,editor-choices,kept-choice,use-kept-choice,look-boot}*"
  - "frontend/src/lib/{api-me,me-store,use-me,use-current-section,desktop-installer,use-dismiss,documents-model}*"
---

# 화면의 틀 · 공용 부품 · 설정 · 문서 목록

경로는 `frontend/` 기준.

## 색 · 글꼴 · CSS

- `src/styles/tokens.css` — 색 · 글꼴 · 모서리 토큰(라이트, 모노 아연). 원시 값은 이 파일에만, 색은 모두 `#rrggbb`(`tokens.test.ts`가 읽어 글 · 견본 · 칩 · 주 단추 대비 4.5:1을 잰다). 포인트 색 견본은 `[data-accent="…"]` 덩이(`:root` = indigo), 글자 크기의 배율 `--text-scale`(`[data-text-size]` — 쓰는 칸과 미리보기에만 곱한다), 상태 칩 `status-*`, 주 단추 `primary`(검정), 미리보기 문서 `doc-*`(회색만), 검토 표시 `review-mark*`(노랑 — 문서 글 대비를 시험이 잰다), 고침 제안 카드의 지움 · 더함 낱말 바탕 `diff-del-bg` · `diff-ins-bg`(옅은 바탕 — 글 대비를 시험이 잰다), 원본의 종이가 놓인 책상 `desk`, 모서리 `--radius` 하나. 종이의 그림자는 `globals.css`의 `shadow-paper`이고 원본 Word 칸의 틀(`original-render.ts`)이 같은 값을 따로 적는다 — 틀은 다른 문서다.
- `globals.css`(Tailwind + 토큰 이름 잇기) · `fonts.ts`(`next/font/local` Pretendard · 원문 칸 JetBrains Mono(latin), 파일 · 라이선스는 `fonts/`). 글꼴은 저장소에 — 서버 빌드는 외부에서 못 받는다.

## 때와 이름

- 때를 적는 꼴은 하나다 — `documents-model.ts` `formatDateTime`(`2026-12-23 14:33`, 화면 언어와 상관없이), 저장 상태는 `formatRecentTime`(오늘이면 시각만). 훑어보는 줄(문서 목록 · 내 할 일 · 개정 · 활동 · 저장 이력)은 짧게 `describeListTime`(오늘 · 어제 · 12-21, 온전한 꼴은 툴팁 — 사용자가 고른 시안 S7), 앞으로 올 때는 `describeNextTime`(오늘 · 내일 · 12-27 06:00). 화면 언어의 긴 꼴("오후 2:33")과 섞지 않는다.
- 사람은 이름으로 — 서버가 `*_name`을 준다(직원 표에 없으면 빈 글이고 그때만 로그인 id).

## 틀과 공용 부품

- `src/app/` — `layout.tsx`(글꼴 변수 둘 · `Providers` · 왼쪽 막대 `Rail` + `main`) · `page.tsx`(홈 = 문서 목록) · `documents/[id]/page.tsx`(문서 머리 + 단계 줄 · 지금 할 일 + 개정 · 활동(마지막 판의 `revisions/activity-card`) — 다시 읽다 끊겨도 그대로 둔다)
- `src/components/` — `providers.tsx`
- `rail.tsx`(왼쪽 막대 56px — 앱 표시 · 문서 · 관리(관리자만), 아래에 물음표(메뉴 — 그 화면의 매뉴얼 절 `manual.md` · 튜토리얼 `tutorial.md`) · 설정(톱니)과 "나" 메뉴(이름 · 버전 · 설정 · dev 사용자 `dev-user-select.tsx` — 화면이 정말 떠날 때 바뀐다: 쓰던 글이 있어 머물면 그대로), 아이콘 항목은 보이는 툴팁 + aria-label, 지금 화면은 `aria-current` + accent-soft, `rail-*` testid)
- `brand.tsx`(왼쪽 막대의 M `BrandMark` · 로그인 화면의 이름 그림 `BrandWord`, 설계 §15 S42 — M의 도형은 `app/icon.svg`에도 있고 시험이 대조한다. 바꾸면 둘을 함께 고치고 `desktop/`에서 `npm run icons`: 윈도우 앱의 아이콘은 그 svg를 읽어 그리고, 다시 만들지 않으면 desktop 시험이 잡는다. 그 스크립트는 절대 명령 M L H V C z만 읽는다. 색은 `--brand-*`로, 포인트 색을 따라가지 않는다. 그림에서만 MarkDown, 글로는 Markdown)
- `page-header.tsx`(`PageHeader` — 경로 · 큰 제목 · 메타 줄 · 단추 자리, 긴 제목은 감싸고 단추 줄은 자리가 모자라면 내려간다)
- `ui/button.tsx`(primary = 검정 `primary` 토큰, `size` md · sm(카드 안), `ref`를 넘겨 `Menu` 연 단추로도 쓴다. 같은 모양의 고리는 `buttonClass`)
- `ui/modal.tsx`(네이티브 `<dialog>`, `size` md · wide · full(창을 꽉 채움 — 흐름도), 거두기 전에 ref 정리에서 `close()` — 열린 채 빠지면 브라우저가 연 단추로 포커스를 돌리지 않는다. 창을 닫고 다른 곳(원문)에 포커스를 주려면 `flushSync`로 창을 먼저 거둔다 — 열린 동안 바깥은 inert. 창 안에서 창을 열 수 있다(흐름도 창의 링크 고르기) — React가 안쪽 창의 `cancel`을 바깥으로 올려, `onCancel`은 제 것인지 먼저 본다)
- `ui/menu.tsx`(`Menu` — 연 단추 + 떠 있는 판 `role="dialog"`, 바깥 누름 · Escape · Tab으로 판 밖에 나가면 닫고, 포커스가 판 안이었으면(Escape · 항목이 `close`) 연 단추로)
- `ui/icons.tsx`(`Icon` — 가는 선 인라인 SVG, aria-hidden. 요소를 넣을 수 없는 곳은 `buildIconUrl`을 CSS 가면으로)
- `ui/select.tsx`(`Select` — **고르는 칸은 모두 이것으로**. 진짜 `<select>`를 `app/controls.css`의 `appearance: base-select`로 그려 키보드 · 낭독 · 시험의 `selectOption`이 그대로다. 모르는 브라우저에서는 목록만 운영체제의 것. 항목 안에 요소를 넣지 않는다 — 옛 파서가 버린다: 아이콘은 `icon`, 흐린 설명은 `hint`)
- `ui/segmented.tsx`(`Segmented` — 하나를 고르는 이어진 단추. 주소가 바뀌는 탭은 고리라 쓰지 않는다)
- `ui/file-picker.tsx`(`FilePicker` — 브라우저의 파일 칸은 글자처럼 보여 단추 `<testid>-choose`로 그린다, 파일 칸 `<testid>`은 숨은 채 — 시험은 거기에 파일을 넣는다)
- `ui/state-mark.tsx`(`StateMark` — 고칠 수 없는 화면의 비스듬한 큰 글자. 사용자 요청 2026-12-23: BPM의 읽기 전용 캔버스와 같게, 상태 글자는 두 언어 모두 영어)
- `ui/status-chip.tsx`(`StatusChip` — 판 상태 칩, 색은 `status-*`) · `ui/tag.tsx`(`Tag` — 그 밖의 표준 정보 칩, 색은 뜻으로: ok · warn · bad · accent · off · plain, 같은 꼴의 고리는 `tagClass`) · `ui/icon-tile.tsx`(`IconTile` — 카드 · 줄 앞의 네모 아이콘, 색의 뜻은 `Tag`와 같다).
- **아이콘만 있는 단추 · 고리는 `ui/icon-button.tsx`**(`IconButton` · `IconLink`) — `label` 하나가 aria-label이자 올리면 뜨는 이름표(`app/controls.css` `[data-tip]`, `title`을 함께 달지 않는다). 스크롤 칸의 가장자리면 `tipSide`로 잘리지 않는 쪽에.
- **줄의 단추는 올렸을 때만**(설계 S25) — 줄에 `reveal-row`, 단추에 `reveal`(`app/controls.css`: 자리는 늘 잡혀 있고, 글쇠로 왔을 때 · 고른 줄 `data-picked="true"` · 마우스가 없는 화면에서는 보인다. 같은 자리에 선 표지는 `reveal-rest` — 단추가 뜨는 동안 비켜난다). 급한 일의 단추와 그 줄의 뜻인 단추에는 쓰지 않는다. 표준 정보(상태 · 종류 · 날짜 · 사람 · EQUIS)는 글로 늘어놓지 않고 `Tag` · `StatusChip` · `IconTile`로(S33).
- `src/lib/use-dismiss.ts` — `useDismiss`(열린 동안 바깥 `pointerdown` · Escape면 까닭과 함께 닫기, 다른 부품이 먼저 쓴 Escape는 둔다) · `isFocusInside` · `useRefocusingClose`(항목이 닫을 때 연 단추로 포커스 — ref를 부를 때만 읽어 `children(close)`로 넘길 수 있다).

## 움직임 (설계 §15 S37)

- 꼴은 `app/motion.css` 한 곳, 시간은 `tokens.css`의 `--dur-*`와 `lib/motion.ts` `MOTION`(시험이 같은지 본다). 새 움직임을 짓기 전에 있는 것을 쓴다: 그린 글 · 줄 · 카드는 `drawBar`(제 상자가 `relative`여야 한다), 원문은 `cm-arrival.ts`, 굴리기는 `use-roll.ts` `rollInto`, 창 · 펼친 칸은 `enter-pop` · `enter-fade`.
- **막대는 React가 그리지 않는다** — `.md-doc`은 서버 HTML이라 덧붙인 요소가 안전하고, 다시 그릴 일이 없다. React가 그리는 칸(카드 · 확인하는 문단)에는 같은 클래스의 span을 직접 둔다.
- 원문의 커서를 옮기는 곳을 더하면 `goToPosition`으로 — 굴리기 · 표시가 함께 온다. 굴러간 뒤 한 번 더 `scrollIntoView`하는 것은 지나온 줄의 높이가 그때야 재어지기 때문이다.
- **언어를 바꿀 때 그 줄이 1px도 움직이지 않아야 한다** — 높이는 줄이 아니라 글자의 머리로 잰다(`readCursorSpot`): 새 편집기의 `scrollIntoView`가 글자의 머리를 세운다.
- 움직임 줄이기에서 전환은 `transition: none`으로 끈다. `transition-duration`만 줄이면 전환이 없던 요소까지 그동안 옛 크기에 머물러 CodeMirror가 줄 높이를 틀리게 재고 엉뚱한 곳에 선다(2026-12-28에 겪음).
- 닫히는 창 · 메뉴는 `leaveGhost`가 베낀 것이 옅어진다 — testid · id를 떼고 `inert`라 시험과 포커스에는 없다.

### 목록 ↔ 문서

- `lib/screen-fold.ts` — 두 화면의 바깥 `section`이 `watchList` · `watchDocument(id)`를 ref로 단다. **ref 함수는 고정이어야 한다**(`useState(() => …)`나 모듈 함수) — 그릴 때마다 새 함수면 React가 떼었다 붙여 다시 펼친다. 떠나는 쪽의 ref 정리가 DOM에서 빠지기 전에 불려 그 모습을 베낄 수 있고, 같은 커밋이 끝나면 놓는다.
- 목록으로 가는 고리(경로의 "문서" · 왼쪽 막대)는 `scroll={false}` + `askReturn` — 굴리는 것은 목록이 한다(보고 온 줄이 있으면 보던 데, 없으면 맨 위). 목록으로 가는 고리를 더하면 같게.
- 목록이 떠날 때 그대로 서는 것은 `lib/kept-answers.ts`(`useApiResource`의 `keepFor` — 지난 답으로 먼저 그리고 다시 읽는다)와 `lib/list-view.ts` 덕이다. 둘 다 로그인 id마다이고 모듈 메모리뿐이다. 목록 위에 늦게 뜨는 것을 더하면 그 읽기에도 `keepFor`를 — 없으면 돌아왔을 때 줄이 밀린다.
- 기다리는 자리는 `ui/placeholder.tsx`(`Placeholder` · `Waiting`) — 올 것과 같은 크기로. 문서 · 편집 화면의 제목은 목록이 읽어 둔 줄(`use-known-document.ts`)로 먼저 선다.

## 설정 — `src/components/settings/` (설계 §15 S30)

- 원본은 서버의 `me.preferences`(계약 `docs/architecture/me-api.md`)이고, 첫 그림에 쓰는 다섯(언어 · 색 · 글자 크기 · 줄 번호 · 커서 따라가기)만 이 브라우저에도 둔다. **그 다섯을 읽는 화면은 브라우저의 것**(`use-kept-choice.ts` · `useLang`), 나머지는 `me.preferences`. 바꾸는 길은 `me-store.ts` `changePreferences` 하나 — 브라우저의 것만 쓰면(`choice.write`) 다음에 서버의 답이 덮는다.
- `me-store.ts` — 서버의 답이 이기되 아직 서버가 받지 않은 바꿈은 덮지 않는다. **브라우저의 것은 서버의 답이 왔을 때와 바꾼 칸만 쓴다** — 가진 것을 모두 쓰면 오래 열어 둔 탭이 다른 탭에서 바꾼 것을 되돌린다. 저장하지 못한 것은 다음에 바꿀 때 함께 가고, 거절(422)된 것은 서버의 값으로 돌아간다. 사람이 바뀌면 통째로 새로 연다. 물은 지 10분이 지나 다른 화면이 열리면 뒤에서 다시 묻는다 — 사용량의 "앱을 연 것"이 이 물음이라, 한 번만 묻게 줄이면 며칠 열어 둔 탭의 사람이 세어지지 않는다.
- `kept-choice.ts`로 만든 고름 가운데 `attribute`가 있는 것은 `<html>`에 칠한다. 첫 그림 전에 칠하는 것은 `look-boot.ts`의 한 줄이다 — 칠하는 고름을 더하면 그 목록에도. 이 둘과 고름의 모듈에는 React를 들이지 않는다(서버 레이아웃이 읽는다).
- **글자 크기는 쓰는 칸과 미리보기에만**(`.md-doc` 모두 — 검토 · 비교 · 나란히 보기도) — 편집기의 꼴(`cm-*.ts`)에 px를 적을 때는 `text-size.ts` `scaleText`로, `preview.css`에는 em으로. 앱의 나머지는 배율을 쓰지 않는다.
- 칸을 더하면: backend `app/preferences.py` · `docs/architecture/me-api.md` · `api-me.ts` · 여기의 줄. 첫 그림에 필요한 것이면 브라우저의 사본도.
- 새 문서에 먼저 골라 둘 것은 없어진 종류 · 부서일 수 있다 — `documents-model.ts` `pickStartKind` · `pickStartDept`가 목록에 있을 때만 쓴다(설정 화면과 새 문서 화면이 함께). 부서 칸의 첫 항목 "내 부서"는 비워 두는 것이라 부서를 옮기면 따라간다.
- 오른쪽 그림(`look-picture`)은 진짜 부품과 토큰으로 그리고 통째로 `inert`다. 윈도우 앱 카드는 서버의 `/desktop/latest.yml`에 설치 파일이 적혀 있을 때만(`desktop-installer.ts`) — 목록이 없는 서버와 앱 안에서는 아무것도 보이지 않는다.
- 왼쪽 차례의 지금 절은 `use-current-section.ts` — 누른 절은 사람이 다시 굴릴 때까지 그대로다: 끝의 절과 옆 칸의 "내 정보"는 굴려도 맨 위에 서지 못한다.
- testid는 `settings-*`(절 `settings-<이름>`, 차례 `settings-nav-<이름>`, 저장 칩 `settings-save`의 상태는 `data-state`).

## 문서 목록 — `src/components/documents/`

- 새 문서는 창이 아니라 화면이다(`app/documents/new` → `new-document-screen`, 설계 S8) — 빈 문서와 Word 두 갈래, 종류 · 언어 · 부서는 미리 골라 둔다(설정에서 고른 것, 없으면 SOP · 화면 언어 · 내 부서). 번호 칸 `number-field`는 "조회"를 누를 때만 EQUIS에 묻고(S21 — 꺼진 서버면 `me.is_equis_on`이 false라 단추가 없다), "채우기"를 누른 때만 제목 · 부서와 처음 Rev.(서버의 `next_rev`)를 가져온다 — EQUIS에 없는 번호는 누르지 않아도 1.0. 이 앱에 이미 있는 번호는 치는 동안 `lib/use-number-owner.ts`가 찾아 만들기를 막는다(S20, 판정은 서버) — 알림 상자 `number-notice`는 Word 미리보기의 머리 칸도 쓴다. 오른쪽 `start-preview`는 템플릿의 뼈대와 안내 글로 그린 종이(머리글 · 번호 · 안내 글을 이름표 셋으로 짚는다 — 줄마다의 자리에서 뻗어 글이 길어져도 맞는다)와 그다음 세 걸음이고, 그림 여섯은 `start-pictures`(S31 — 토큰 색의 SVG, 낱말은 화면 언어). 보기일 뿐 원문은 서버가 만든다. 편집기에 놓은 Word는 `word-drop-modal`.
- `src/components/documents/` — `todo-cards`(내 할 일 S7 — 무엇이 할 일인지와 차례는 서버 `GET /api/me/todos`(backend `app/routers/todos.py`) 한 곳, 화면은 말 · 그림 · 갈 곳만. 왼쪽 띠와 그림의 색이 종류, 오른쪽 칩이 기한이나 때. 셋이 넘으면 접는다) · `document-list`(표 — 문서(제목 · 번호 · 부서 · 언어) · Rev. · 상태 칩 · EQUIS 현행본 · 작성자 · 수정, 제목 고리 `docs-row-<id>`의 `::after`가 행 전체를 덮고, 올리면 오른쪽 끝에 단추 묶음(이어 쓰기나 글 보기 · 나란히 보기 · PDF · EQUIS)이 그 위에 뜬다 — 글을 덮는 묶음이라 `reveal-over`(마우스가 없는 화면에는 없다). 상태마다의 수는 다른 거르기를 지난 줄로 센다 — 누르면 보일 수와 같게. EQUIS 칸은 `row.equis`가 하나라도 있을 때만 — 조회가 꺼진 서버면 모두 null) · `document-progress`(마지막 판의 단계 줄과 지금 할 일 카드 — 판 단추는 이 화면에 여기 한 벌) · `revision-list`(개정 — 언제 무엇이 됐는지와 EQUIS의 어느 버전인지는 칩, 언어 칩(작성자)이 그 언어로 가는 고리, 비교 · 열기 · 작성자 변경은 올렸을 때) · `equis-cell`(`EquisCell` 목록의 칸 · `EquisBadge` 문서 머리의 칩) · `author-change-modal`(`docs-*` · `new-doc-*` · `revision-*` · `author-change-*` testid).
