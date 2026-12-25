# frontend/CLAUDE.md

frontend(Next.js 16 · React 19 · Tailwind 4)에만 걸리는 규칙. 이 폴더의 파일을 읽을 때 실린다. 개요 · 명령 · 배포 제약은 루트 [`CLAUDE.md`](../CLAUDE.md). 경로는 `frontend/` 기준.
Next 16은 학습한 것과 다르다 — 코드를 쓰기 전에 `node_modules/next/dist/docs/`의 해당 절을 읽는다. 이 폴더의 교훈은 sop-archivist `docs/lessons/react-ts-patterns.md`(읽기 전용 형제 저장소).

## 불변식

- **판정 사본을 두지 않는다** — 방언 해석 · 검사 · 고침 · `can_write` · `actions`는 서버가 보낸 값을 그린다.
- **effect · 타이머는 `src/lib/use-*.ts` 공용 훅에만**(ESLint가 막는다, 시험 파일 제외). 파생값은 렌더 중에, 동작은 이벤트 처리기에서.
- **`crypto.randomUUID` · `crypto.subtle` · `navigator.clipboard`를 직접 쓰지 않는다** — 서버는 평문 HTTP다. `genId()` · `copyText()`(폴백은 열린 창 안에서 — 창 밖은 inert라 복사가 실패한다).
- 맨 `fetch(`는 `api.ts` · `auth-mode.ts`에만.
- **화면의 한국어는 설계 §15.1 낱말표대로**(얼림 → 확정, 판 → 개정, 짝 보기 → 나란히 보기 …). 상태 이름은 두 언어 모두 영어(Draft · Confirmed · Published · 제안된 번역의 꼬리표 Suggested). "AI"와 "초안"은 화면에 쓰지 않는다(S26). 문서와 코드의 옛 말을 화면에 옮기지 않는다.
- **화면 글의 말투는 설계 §15 S34** — 라벨 · 상태는 명사형, 힌트는 조건만 한 줄, 확인 창 · 오류 · 검사는 "사실 - 조치"(두 언어 모두, 마침표 · 물음 없음). 까닭 · 조치 · 사라지는 것의 경고는 짧게 하느라 빼지 않는다.
- **문구는 en · ko 한 쌍**(`i18n-messages.test.ts`가 키 · {변수} 집합을 본다). 새 `raise_rule` 코드는 `rule.<code>`, 새 `Issue` 코드는 `check.<code>`를 같은 커밋에서(backend `tests/test_invariants.py`가 두 언어 문구와 {변수}를 본다).
- **사람이 쓴 글을 잃지 않는다** — 저장하지 못한 글 · 보내지 않은 의견 · 그리던 흐름도는 사람마다의 열쇠로 이 탭에 남기고, 창을 닫을 때 묻는 것은 인증 층의 `useTabTextWarning` 한 곳이다. 남기는 글의 종류를 더하면 그곳에도(`editor.md` "탭에 남기는 글").
- 포트 **3787**, `/api`는 `BACKEND_URL`(기본 :8787)로 프록시.

## 화면마다의 규칙 — `.claude/rules/frontend/`

그 화면의 파일을 읽으면 저절로 실린다. 이 저장소 밖에서 연 세션이면 실리지 않으니 고치기 전에 직접 읽는다.

| 고치는 곳 | 규칙 파일 |
|---|---|
| 화면의 틀 · 왼쪽 막대 · 설정 · `ui/` 부품 · 색 토큰 · 문서 목록 | `shell.md` |
| 로그인 · 로그아웃(Keycloak · dev) · 윈도우 앱 다리 | `auth.md` |
| 원문 편집기 · 표지 · 자동 저장 · 탭에 남기는 글 · 넣기 | `editor.md` |
| 미리보기 · 검사 표시 · 굴림 맞춤 | `preview.md` |
| 언어 바꾸기 · 짝 보기 · AI 초안 · 번역 확인 | `pairs.md` |
| 점검 보고서 | `report.md` |
| AI 초안을 한 문단씩 확인 | `drafts.md` |
| 흐름도 그리기 창 | `flowchart.md` |
| 검토 화면 · 의견 칸 · 차수 창 | `review.md` |
| 얼림 · 발행 · 기록 · 판 비교 | `revisions.md` |
| Word 들여오기 · 대조 · 원본 Word 칸(Word · 출력물 PDF) · 크게 대조 | `word-import.md` |
| 관리 화면 · 작은 그래프(`components/charts/`) | `admin.md` |
| 매뉴얼 화면과 글 | `manual.md` |
| 튜토리얼(카드 · 장면 · 물음표 메뉴) | `tutorial.md` |
| 브라우저 스모크 | `smoke.md` |

화면을 더하거나 바꾸면 그 규칙 파일에 **코드만 봐서는 모를 것만** 적는다 — 까닭, 판정이 사는 곳, 같은 커밋에서 함께 움직일 곳. 부품 목록 · testid 목록은 코드에 있다.

## 공통 토대

- `src/lib/api.ts` — `apiFetch`(JSON, 204 → undefined) · `apiFetchBlob`(파일 + 서버가 지은 이름) · `ApiError{status, code, context}` · `setTokenSource`(keycloak 모드에서 `AuthProvider`가 꽂는다 — 꽂혀 있으면 `X-Dev-User`를 보내지 않는다) · `setTokenRenewer`(401이면 조용한 갱신을 한 번 하고 한 번만 다시 보냄, 동시 401은 갱신 하나를 나눔, 갱신 실패는 오류 이름만 console.warn) · 호출자 headers는 `new Headers`로 받아 기본값만 빈 곳에 채운다 · `fetchPublicText`(API가 아닌 공개 파일 — 인증을 싣지 않는다) · `describeApiError`(`rule.<code>.<reason>`(그 까닭 문구가 있을 때) → `rule.<code>` → `status.<n>` → `error.generic`, 서버 원문은 보이지 않는다). 경로는 `/api`부터 적는다.
- `src/lib/i18n-messages.ts` — `MESSAGES` en · ko(`rule.<code>`는 backend `raise_rule` 코드마다, `check.<code>`는 `Issue` 코드마다 — backend `tests/test_invariants.py`가 대조). `i18n.tsx` — `I18nProvider` · `useT` · `useLang`(읽기만 — 기본 en) · `formatMessage`(React 밖 — 편집기 확장의 / 메뉴 이름).
- `src/lib/me-store.ts` · `use-me.ts` — 로그인한 사람과 그 사람의 설정은 **페이지에 하나**라 `useMe`를 몇 곳에서 불러도 요청은 한 번이다. 설정을 바꾸는 길은 `changePreferences` 하나(화면 · 이 브라우저 · 서버에 함께). 화면 언어 · 색 · 글자 크기 · 줄 번호 · 커서 따라가기는 `me.preferences`가 아니라 이 브라우저의 사본(`use-kept-choice.ts` · `useLang`)을 읽는다 — 서버의 답을 기다리지 않고 그리고, 다른 탭에서 바꾼 것도 따라온다. 자세한 것은 `shell.md` "설정".
- `src/lib/api-documents.ts` — 문서 · 판 · 원문 · 저장 기록 · 종류 · 부서 · 직원 API와 응답 꼴(`DocLang`은 문서 언어, 화면 언어 `Lang`과 따로), 둘째 언어 `addSource(판 id, 언어)`(D23) · `RevisionDetail.addable_langs`(서버 판정 — "+ 언어"는 이것만 보고 그린다) · `RevisionDetail.review`(지금 차수 · 언어마다 열린 의견 수 — 꼴은 `api-review.ts`) · `searchEmployees(q, {deptCode, limit})`(부서 코드는 아래 부서까지). `documents-model.ts` — 만들기 입력 검증 · 판 이름표 · 찾기 · `displayPersonName`(korean_name \|\| name \|\| login_id) · `displayPersonNameForLang`(ko 화면 korean_name 먼저, en 화면 name 먼저, 둘 다 비면 login_id) · `formatDateTime` · `formatTime`(Asia/Seoul). `use-api-resource.ts` — API 한 번 읽기 훅(key가 바뀌면 다시 읽음, `reload`).
- `use-kept-resource.ts`(다시 읽기가 실패해도 지난 자료를 둔다 · `update`로 서버 답을 얹으면 먼저 나간 읽기의 답은 버림 · `patch`는 얹기만 하고 다시 읽지 않는다(크고 잦은 자료) · `reuse`를 주면 다시 읽은 것에서 그대로인 조각은 앞의 객체라 memo한 자식이 다시 그려지지 않는다 · `useRereadUntilReached` — 닿지 못했으면(0 · 5xx) 10초마다 다시(처음 읽기는 `withFirst`일 때만), 판 화면과 문서 화면이 쓴다).

## 시험 도우미 — `src/test-utils/`

- `auth-driver.ts` — 인증 시험 도우미(`createAuthDriver` — react-oidc-context처럼 움직이는 가짜 auth, `makeStoredUser`).
- `review-fixtures.ts` — 검토 견본(사람 · 차수 · 의견, 계약 꼴)
- `review-page.tsx` — 검토 화면 시험의 가짜 답 · 글 고르기 · 탭으로 돌아오기.
- `dom-harness.tsx` — 화면 시험 도우미(fetch 표 · testid 누르기, 시험마다 local · sessionStorage와 모듈이 든 글을 비움, `AuthLayer` — 창을 닫을 때의 물음은 화면이 아니라 인증 층이 걸어, `isAskedOnClose`를 보는 시험은 화면을 이 안에 그린다, `installDialogPolyfill` — jsdom에 없는 `<dialog>` 열기 · 닫기를 브라우저처럼: 닫을 때 연 곳으로 포커스, 열린 모달 바깥의 `focus()`는 먹지 않음).

@../rules/languages/typescript.md
@../rules/frontend/identifiers.md
