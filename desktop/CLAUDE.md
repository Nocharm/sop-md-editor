# desktop/CLAUDE.md

윈도우 앱(Electron 45 · TypeScript) 구조와 desktop에만 걸리는 규칙. 이 폴더의 파일을 읽을 때 실린다. 개요 · 명령은 루트 [`CLAUDE.md`](../CLAUDE.md), 설계는 [`docs/specs/2026-12-22-desktop-app-design.md`](../docs/specs/2026-12-22-desktop-app-design.md)(W1~W13), 계획은 [`docs/plans/2026-12-22-desktop-app.md`](../docs/plans/2026-12-22-desktop-app.md). 경로는 `desktop/` 기준.
Electron 45는 학습한 것과 다르다 — API를 쓰기 전에 `node_modules/electron/electron.d.ts`에서 이름 · 꼴을 본다. 샌드박스 preload의 범위는 `require`(electron만) · `process`(`argv` 있음) · `exports` · `module` · `global`뿐이다 — `Buffer` · `setImmediate` · 로컬 파일 require가 없다.

## 구조 (작업이 모듈을 더할 때 한 줄씩)

- `package.json`(`main` `dist/main.js`, scripts `build`(tsc) · `typecheck`(src + `test/tsconfig.json`) · `test` · `start`(build 뒤 `electron .`), 의존성은 정확한 버전) · `tsconfig.json`(src → dist, commonjs, 시험 제외) · `test/tsconfig.json`(시험 형 검사 — esnext) · `vitest.config.mts`(node 환경 — `.ts`면 CJS 꾸러미라 Vite가 경고한다) · `.gitignore`(`dist/` · `release/` · `build/`).
- `src/main.ts` — 잇기만: 시험 고리(패키지가 아닐 때만 env `SMDE_DESKTOP_USER_DATA` → userData, 한 개만 잠금보다 먼저 — 잠금이 userData에 있다) → `requestSingleInstanceLock`(두 번째는 있던 창을 앞으로) → `enableSandbox` → 빌드 설정 · 사용자 설정 → `resolveServerOrigin` → 평문 HTTP면 ready 전에 `unsafely-treat-insecure-origin-as-secure`. ready: 권한 요청 · 확인 처리기 · 로컬 페이지 preload(세션 `registerPreloadScript`) · 로컬 페이지 IPC · 메뉴 · 창(1440×900, 최소 1080×700, `window-state.json`) → `/api/auth/mode`(`net.fetch` 5초)로 Keycloak origin → `loadURL(origin + "/")`, 닿지 않거나 서버 · Keycloak 주 프레임 `did-fail-load`(-3 말고)면 `pages/offline.html`, 주소가 없으면 `pages/setup.html`. 모든 webContents에 `will-navigate` · `will-frame-navigate`(하위 프레임) · `will-redirect` · `setWindowOpenHandler`(늘 deny, external이면 기본 브라우저) · `will-attach-webview`(늘 막음). 메뉴 id `server-address` · `sign-out`(DT2 전까지 숨김) · `reload` · `about`(버전 · 서버 주소), 패키지가 아니면 개발 도구, 맥(개발용)은 앱 · 편집 메뉴를 더한다.
- `src/config.ts` — `normalizeServerUrl`(http(s) origin만, 사용자 정보 · 경로 · 질의 · 조각 · 역슬래시는 거절) · `resolveServerOrigin`(사용자 설정 → 패키지가 아닐 때만 env `SMDE_SERVER_URL` → 빌드 설정) · `shouldTreatAsSecure`(평문 HTTP · 루프백 아님) · `readAppConfig`(`resources/app-config.json`, 개발은 `build/app-config.json` — 없거나 깨지거나 꼴이 틀리면 모두 null) · `readUserSettings` · `writeUserSettings`(userData `settings.json`) · `APP_ID`(Windows AppUserModelID — electron-builder `appId`와 같은 글, 첫 배포 뒤 바꾸지 않는다).
- `src/navigation.ts` — `decideNavigation`(서버 · Keycloak origin은 allow, 다른 http(s)는 external, 그 밖 scheme · 못 읽는 주소는 deny) · `readAuthOrigin`(`/api/auth/mode`의 keycloak issuer origin, dev · 빈 값은 null) · `isLocalPageUrl`(`pages/` 아래 file: 주소, 호스트 있는 file:은 거절) · `isPermissionAllowed`(클립보드 쓰기 `clipboard-sanitized-write`만, 서버 origin에서만).
- `src/messages.ts` — `AppLang` · `MESSAGES` en · ko · `pickLang`(`app.getLocale()`이 ko로 시작하면 ko) · `formatMessage`({변수}).
- `src/local-ipc.ts` — 로컬 페이지 채널 `LOCAL_PAGE_CHANNELS`(`smde:local:init` 동기 · `save-server` invoke · `retry` · `open-setup`) · `registerLocalPageIpc`(보낸 프레임이 앱 페이지일 때만 — init은 null, save는 `Error("untrusted sender")`, 나머지는 무시, 주소는 `normalizeServerUrl` → 저장 → 다시 시작). `src/local-preload.ts` — 샌드박스 preload(electron만), file: 페이지에서만 `window.smdeLocal = { lang, messages, server, saveServer, retry, openSetup }`, 채널 글은 다시 적고 `test/local-ipc.test.ts`가 대조.
- `src/window-state.ts` — 창 크기 · 자리(`parseWindowState` · `fitWindowState` — 제목 막대가 어느 화면에도 없으면 자리를 버려 가운데, 최소 크기) · 파일 읽기 쓰기. `src/atomic-file.ts` — `writeFileAtomic`(임시 파일 → flush → rename). `src/error-name.ts` — `readErrorName`(로그에 남길 오류 클래스 이름).
- `pages/` — `setup.html` · `offline.html` + 각 `.js` · `pages.css`(CSP `default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'`, 인라인 스크립트 · 스타일 없음, 글은 `smdeLocal.messages`를 `textContent`로, testid `setup-*` · `offline-*`).
- `test/` — 순수 모듈 시험(vitest node 환경, Electron을 띄우지 않는다).

## 불변식

- **판정은 순수 모듈 한 곳** — 주소(`config`) · 창 안/밖 · 권한 · 로컬 페이지 보낸 쪽(`navigation`) · 로컬 페이지 IPC(`local-ipc`). 순수 모듈은 `electron`을 import하지 않는다(타입도 구조 꼴로 받아 가짜로 시험). `main.ts`는 잇기만 한다.
- **창 밖으로 나가는 길은 모두 `decideNavigation`** — 새 길(새 webContents 사건)을 더하면 같은 판정을 쓴다. 서버 주소가 없는 동안은 빈 origin(`NO_ORIGIN`)이라 창 안에서 아무것도 열리지 않는다.
- **preload는 샌드박스 — `electron`만 require**(로컬 파일 import 금지). 채널 글은 preload에 다시 적고 시험이 IPC 모듈과 글을 대조한다. IPC 처리기는 보낸 프레임(`senderFrame.url`)을 판정 함수로 다시 본다.
- **토큰 · 사용자 객체를 평문으로 디스크 · 로그에 남기지 않는다.** 로그는 `readErrorName`(클래스 이름) · 상태 코드 · 수 · 고정 낱말만 — 주소 · 경로 · 오류 메시지를 싣지 않는다.
- 파일 쓰기는 `writeFileAtomic`(쓰다 끊겨도 옛 파일이 남는다).
- 앱 문구는 `messages.ts` en · ko 한 쌍(`messages.test.ts`가 키 · {변수}를 본다). 로컬 페이지 글도 여기서.
- **하위 에이전트는 창을 띄우지 않는다** — 단위 시험 · 형 검사 · `npm run build`까지(`ELECTRON_RUN_AS_NODE=1 npx electron -p …`는 창이 없어 된다). 앱 실행 · 로그인 시험 · 설치 파일 빌드는 메인 세션.

## 규칙 — desktop에서 불러오는 것

@../rules/languages/typescript.md
