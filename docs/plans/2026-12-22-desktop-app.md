# 윈도우 앱(B안) 구현 계획

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 회사 서버의 웹 앱을 그대로 여는 윈도우 설치 프로그램 — 처음 한 번 로그인하면 다음부터는 켜자마자 문서 목록, 토큰은 윈도우 계정으로 잠근 파일에만, 브라우저 길은 그대로.

**Architecture:** 새 폴더 `desktop/`(Electron 45 · TypeScript, main + 샌드박스 preload + 로컬 페이지 둘). 판정은 순수 모듈 한 곳씩(`config` 주소 · `navigation` 창 안/밖 · `auth-store` 저장 · `sign-out` 폐기 · `updater` 서명) — main은 잇기만. 프런트는 다리(`window.smdeDesktop`)가 있을 때만 사용자 저장소 · 범위를 바꾸고, 앱 · 브라우저 공통으로 만료된 저장 사용자를 로그인 화면 전에 한 번 갱신한다.

**Tech Stack:** Electron 45.8.2 · electron-builder 26.18.0(NSIS) · electron-updater 6.8.11 · TypeScript 5.9.3 · vitest 4.1.12(node 환경) / frontend oidc-client-ts 3.5.0 · react-oidc-context 3.3.1 · vitest + jsdom / Playwright `_electron`(playwright-core 1.66.1, 메인 세션만).

**Spec:** [`docs/specs/2026-12-22-desktop-app-design.md`](../specs/2026-12-22-desktop-app-design.md) — 결정 W1~W13, §5 구조, §7 사용자가 할 일. 제품 설계는 [`2026-12-21-sop-md-editor-design.md`](../specs/2026-12-21-sop-md-editor-design.md).

## Global Constraints

- 참고 저장소 `~/Documents/sop-archivist`는 읽기만. 이 계획은 워크트리 `~/Documents/sop-md-editor-app`에서 한다 — `main`은 2단계 작업이 쓰는 중이라 태스크 브랜치를 앞 브랜치 끝에서 따서 차례로 잇고, 끝에 메인 세션이 차례대로 `main`에 `--no-ff`로 합친다.
- 커밋은 로컬에만, 원격 · 푸시 없음. `git add <파일>`로만, Claude 서명 줄 없음, 메시지 `type(scope): English summary — 한국어 요약`, 커밋마다 `PROGRESS.md` 한 줄(1–3줄, 맥락 · 결정).
- 하위 에이전트는 서버 · 브라우저 · Electron 창을 띄우지 않는다 — 단위 시험 · `tsc` · lint까지. 앱 실행 · 로그인 시험 · 설치 파일 빌드 확인은 메인 세션.
- **토큰 · 사용자 객체를 평문으로 디스크 · 로그에 남기지 않는다.** 로그에는 클래스 이름 · 상태 코드 · 수만. 실서버 주소 · 키 · 인증서는 저장소에 넣지 않는다(주소는 빌드 env · 사용자 설정 파일).
- 새 의존성은 이 계획의 Tech Stack만, 정확한 버전 고정(`^` 없이). `desktop/package-lock.json`을 커밋한다.
- 앱 문구는 `desktop/src/messages.ts` en · ko 한 쌍(윈도우 표시 언어가 ko면 한국어). 프런트 문구는 프런트 규칙(`i18n-messages.ts` en · ko).
- 프런트 규칙 그대로: effect · 타이머는 `src/lib/use-*.ts`에만, `crypto.randomUUID` · `crypto.subtle` · `navigator.clipboard` 직접 금지, 판정 사본 금지. 다리가 없는 브라우저의 동작은 W6 (2) 말고 바꾸지 않는다.
- 구조가 바뀌면 같은 커밋에서 폴더 CLAUDE.md 구조 줄 — `desktop/CLAUDE.md`는 DT1이 만든다(backend · frontend CLAUDE.md 꼴), 프런트는 `frontend/CLAUDE.md`.

## Review Focus

1. **다리가 보이는 곳** — Keycloak 로그인 페이지 · 로컬 페이지 · 다른 origin에서 `window.smdeDesktop`이 없어야 하고, main은 보낸 프레임 origin이 서버가 아니면 거절해야 한다(DT2 `preload` · `ipc` 시험).
2. **창 밖으로 나가는 길** — `will-navigate` · `will-redirect` · `setWindowOpenHandler` · `will-attach-webview`가 모두 같은 판정(`decideNavigation`)을 쓰는지, `javascript:` · `file:` · `data:`가 막히는지(DT1).
3. **저장 파일** — 암호화를 못 쓸 때 평문으로 떨어지지 않는지, 깨진 파일이 앱을 죽이지 않는지, 동시 쓰기가 앞 값을 덮지 않는지(DT2 `auth-store` 시험).
4. **다시 켤 때 로그인 화면이 먼저 번쩍이지 않는지** — 갱신을 기다리는 동안 게이트가 로딩을 보이고, 실패하면 저장된 사용자를 지워 한 번만 로그인 화면(DT2 `use-stored-session-renew`).
5. **업데이트 바꿔치기** — 서명이 없거나 틀리면 깔지 않고, 공개 키가 없는 빌드는 업데이트를 아예 시작하지 않는지(DT3).

## 파일 지도

| 파일 | 맡은 일 | 태스크 |
|---|---|---|
| `desktop/package.json` · `package-lock.json` · `tsconfig.json` · `vitest.config.ts` · `.gitignore` | 틀 · 스크립트 · 의존성 | DT1 (빌드 설정은 DT3) |
| `desktop/src/config.ts` | 서버 주소 다듬기 · 고르기 · 설정 파일 | DT1 |
| `desktop/src/navigation.ts` | 창 안 · 기본 브라우저 · 막음 판정, `/api/auth/mode`에서 Keycloak origin | DT1 |
| `desktop/src/messages.ts` | 앱 문구 en · ko | DT1 |
| `desktop/src/main.ts` | 수명 · 창 · 메뉴 · 권한 · 연결 실패 · 로컬 페이지 IPC | DT1 (DT2 · DT3가 잇기) |
| `desktop/src/local-preload.ts` · `desktop/pages/*` | 서버 주소 · 연결 실패 페이지(CSP) | DT1 |
| `desktop/src/auth-store.ts` · `ipc.ts` · `preload.ts` | DPAPI 저장 · 다리 | DT2 |
| `desktop/src/sign-out.ts` | 폐기 요청 · 지우기(W13) | DT2 |
| `frontend/src/lib/desktop-bridge.ts` · `keycloak-login.ts` · `use-stored-session-renew.ts` · `components/auth-provider.tsx` | 프런트 최소 변경(W6) | DT2 |
| `desktop/src/updater.ts` · `desktop/scripts/*` · `desktop/assets/*` · `desktop/README.md` | 설치 파일 · 업데이트 서명 · 아이콘 · 안내 | DT3 |
| `desktop/e2e/*` | 맥에서 앱 몰기 · 로컬 Keycloak | DT4(메인 세션) |

---

### Task DT1: 앱 껍데기 (창 · 주소 · 탐색 규칙 · 메뉴)

브랜치 `feat/desktop-1-shell`(`docs/desktop-plan` 끝에서).

**Interfaces (Produces):**
- `normalizeServerUrl(value: unknown): string | null` — `http:` · `https:`만, 사용자 정보(`user@`) · 경로(`/` 말고) · 질의 · 조각이 있으면 null, 돌려주는 값은 origin(`http://host:port`, 끝 `/` 없음).
- `interface AppConfig { serverUrl: string | null; updatePublicKey: string | null; updateUrl: string | null }` · `readAppConfig(file: string): AppConfig`(없거나 깨지면 모두 null — 로그는 클래스 이름만) · `interface UserSettings { serverUrl?: string }` · `readUserSettings(file)` · `writeUserSettings(file, settings)`(임시 파일 → rename).
- `resolveServerOrigin({ settings, config, env, isPackaged }): string | null` — 차례: 사용자 설정 → (패키지가 아닐 때만) env `SMDE_SERVER_URL` → 빌드 설정. 각각 `normalizeServerUrl`을 지난 값만.
- `shouldTreatAsSecure(origin: string): boolean` — `http:`이고 localhost · 127.0.0.1 · [::1]이 아니면 true(W7).
- `type NavigationVerdict = "allow" | "external" | "deny"` · `decideNavigation(url: string, allowed: { serverOrigin: string; authOrigin: string | null }): NavigationVerdict` — 서버 · Keycloak origin은 allow, 다른 http(s)는 external, 그 밖(`file:` · `data:` · `javascript:` · `blob:` · 못 읽는 주소)은 deny.
- `readAuthOrigin(body: unknown): string | null` — `/api/auth/mode` 응답의 `keycloakIssuer`(http(s)만)의 origin, dev 모드 · 빈 값은 null.
- `type AppLang = "en" | "ko"` · `pickLang(locale: string): AppLang` · `MESSAGES` · `formatMessage(lang, key, vars?)`.
- 메뉴 항목 id: `server-address` · `sign-out`(DT2가 동작을 단다, DT1은 자리만 — 누르면 아무것도 안 하지 않게 DT1에서는 숨김) · `reload` · `check-updates` · `restart-to-update`(DT3) · `about`.
- 시험 고리(패키지가 아닐 때만): env `SMDE_DESKTOP_USER_DATA` → `app.setPath("userData", …)`, env `SMDE_SERVER_URL`.

- [x] **Step 1: 틀** — `desktop/package.json`(name `sop-md-editor-desktop`, productName `SOP Markdown Editor`, version `0.1.0`, private, main `dist/main.js`, scripts `build`(tsc) · `typecheck` · `test`(vitest run) · `start`(build 뒤 `electron .`)), devDependencies `electron` · `typescript` · `vitest` · `@types/node`(Electron 45가 싣는 Node 메이저와 같게 — `ELECTRON_RUN_AS_NODE=1 npx electron -p process.versions.node`로 본다). `tsconfig.json`(strict, module commonjs, target ES2022, `src` → `dist`, 시험 파일 제외). `.gitignore`(`dist/` · `release/` · `build/`). 파일 머리 주석 한 줄(역할), 주석은 왜만.
- [x] **Step 2: 시험을 먼저** — `desktop/test/config.test.ts` · `navigation.test.ts` · `messages.test.ts`:
```ts
// config
expect(normalizeServerUrl("http://10.0.0.5:8080/")).toBe("http://10.0.0.5:8080");
expect(normalizeServerUrl("https://editor.example")).toBe("https://editor.example");
for (const bad of ["ftp://x", "http://u:p@x", "http://x/app", "http://x/?a=1", "http://x/#h", "javascript:alert(1)", "", 42, null]) expect(normalizeServerUrl(bad)).toBeNull();
// 차례: 설정 > env(패키지 아님) > 빌드 설정, 깨진 값은 건너뜀
expect(resolveServerOrigin({ settings: { serverUrl: "http://a:1" }, config: { serverUrl: "http://c:3", updatePublicKey: null, updateUrl: null }, env: "http://b:2", isPackaged: false })).toBe("http://a:1");
expect(resolveServerOrigin({ settings: {}, config: …c, env: "http://b:2", isPackaged: true })).toBe("http://c:3");
expect(shouldTreatAsSecure("http://10.0.0.5:8080")).toBe(true); expect(shouldTreatAsSecure("http://localhost:3787")).toBe(false); expect(shouldTreatAsSecure("https://x")).toBe(false);
// readAppConfig: 없는 파일 · 깨진 JSON · 틀린 꼴 → 모두 null; writeUserSettings → readUserSettings 왕복
// navigation
const allowed = { serverOrigin: "http://10.0.0.5:8080", authOrigin: "http://10.0.0.6:8080" };
expect(decideNavigation("http://10.0.0.5:8080/documents/1", allowed)).toBe("allow");
expect(decideNavigation("http://10.0.0.6:8080/realms/ai-portal/protocol/openid-connect/auth?x", allowed)).toBe("allow");
expect(decideNavigation("https://example.com/", allowed)).toBe("external");
for (const u of ["file:///C:/x", "data:text/html,x", "javascript:alert(1)", "blob:http://10.0.0.5:8080/1", "not a url"]) expect(decideNavigation(u, allowed)).toBe("deny");
expect(readAuthOrigin({ mode: "keycloak", keycloakIssuer: "http://10.0.0.6:8080/realms/ai-portal" })).toBe("http://10.0.0.6:8080");
expect(readAuthOrigin({ mode: "dev", keycloakIssuer: "" })).toBeNull();
// messages: en · ko 키 집합 같음, 각 문구의 {변수} 집합 같음; pickLang("ko-KR") == "ko", pickLang("en-US") == "en"
```
- [x] **Step 3: 실패를 본다** — `cd desktop && npm install && npx vitest run` → 모듈 없음.
- [x] **Step 4: 모듈** — `src/config.ts` · `navigation.ts` · `messages.ts`(순수 — `electron`을 import하지 않는다).
- [x] **Step 5: `src/main.ts`** — 차례: 한 개만(`requestSingleInstanceLock`, 두 번째는 있던 창을 앞으로) → 시험 고리 → 설정 읽기(`process.resourcesPath/app-config.json`, 패키지가 아니면 `desktop/build/app-config.json`) → `resolveServerOrigin` → `shouldTreatAsSecure`면 `app.commandLine.appendSwitch("unsafely-treat-insecure-origin-as-secure", origin)`(ready 전) → ready: 권한 요청 · 확인 처리기(클립보드 쓰기 `clipboard-sanitized-write`를 서버 origin에서만 허용, 나머지 거절) · `app.on("web-contents-created")`에서 모든 webContents에 `will-attach-webview` 막기 · `setWindowOpenHandler`(external이면 `shell.openExternal`, 늘 deny) · `will-navigate` · `will-redirect`(allow 말고는 막고 external이면 기본 브라우저). 창: 1440×900, 최소 1080×700, `webPreferences { preload, contextIsolation: true, sandbox: true, nodeIntegration: false, webSecurity: true, spellcheck: false }`(기본값이어도 적는다). 주소가 없으면 로컬 `pages/setup.html`. 있으면 `net.fetch(origin + "/api/auth/mode")`(5초)로 `authOrigin` → `loadURL(origin + "/")`, 실패 · 주 프레임 `did-fail-load`(errorCode ≠ -3)면 `pages/offline.html`. 메뉴(앱 언어): 파일(서버 주소… · 끝내기) · 보기(다시 읽기 · 확대 · 축소 · 원래 크기 · 전체 화면, 패키지가 아니면 개발 도구) · 도움말(정보 — 버전 · 서버 주소). `app.setAppUserModelId`. 창 크기 · 자리는 userData `window-state.json`.
- [x] **Step 6: 로컬 페이지** — `pages/setup.html` · `offline.html` + 각 `.js` · `pages.css`, CSP `default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'`. `src/local-preload.ts`(샌드박스 — `electron`만 require, 로컬 파일 require 금지)가 `window.smdeLocal = { lang, messages, saveServer(url): Promise<{ ok: boolean; reason?: string }>, retry(): void, openSetup(): void }`. main의 IPC 처리기는 보낸 프레임 주소가 그 로컬 페이지(file: · `pages/` 아래)일 때만 받고, `saveServer`는 `normalizeServerUrl` → `writeUserSettings` → `app.relaunch(); app.exit(0)`(스위치가 시작 때만 걸려서).
- [x] **Step 7: 통과 · 형 검사** — `npx vitest run && npx tsc --noEmit -p tsconfig.json && npm run build` → PASS. 창은 띄우지 않는다.
- [x] **Step 8: 문서 · 커밋** — `desktop/CLAUDE.md`(새 — 구조 줄 · 불변식: 판정은 순수 모듈 한 곳, preload는 electron만, 토큰 평문 금지, 하위 에이전트는 창을 띄우지 않음), 루트 `CLAUDE.md` Commands에 desktop 줄(bash · PowerShell 병기는 README에), `PROGRESS.md`.
```bash
git add desktop/package.json desktop/package-lock.json desktop/tsconfig.json desktop/vitest.config.ts desktop/.gitignore desktop/src desktop/pages desktop/test desktop/CLAUDE.md CLAUDE.md PROGRESS.md
git commit -m "feat(desktop): Electron shell that opens the server with a navigation allow-list — 서버를 여는 Electron 껍데기"
```

---

### Task DT2: 로그인 한 번 (DPAPI 저장 · 다리 · 프런트 최소 변경 · 로그아웃)

브랜치 `feat/desktop-2-login-keep`(DT1 끝에서).

**Interfaces (Produces):**
- `interface Encryptor { isAvailable(): Promise<boolean>; encrypt(plain: string): Promise<Buffer>; decrypt(data: Buffer): Promise<string> }` · `createSafeStorageEncryptor(safeStorage)`(main 쪽, Electron 45 비동기 API — `electron.d.ts`에서 이름을 본다: `isAsyncEncryptionAvailable` · `encryptStringAsync` · `decryptStringAsync`).
- `AUTH_STORE_LIMITS = { keyLength: 512, valueBytes: 65536, entries: 32 }` · `interface AuthStore { get(key): Promise<string | null>; set(key, value): Promise<void>; remove(key): Promise<string | null>; getAllKeys(): Promise<string[]>; entries(): Promise<Array<[string, string]>>; clear(): Promise<void>; readonly persistent: boolean }` · `openAuthStore(file: string, encryptor: Encryptor): Promise<AuthStore>` — 메모리 Map + 파일(암호문만, 임시 파일 → rename, 쓰기는 차례대로), 암호화를 못 쓰면 `persistent: false`(메모리만 — 평문 금지), 못 푸는 파일은 빈 채 시작(다음 쓰기가 덮음).
- `AUTH_STORE_CHANNELS = { get: "smde:auth-store:get", set: "smde:auth-store:set", remove: "smde:auth-store:remove", keys: "smde:auth-store:keys" }` · `registerAuthStoreIpc(ipc, store, isTrustedSender)`(인자 꼴 · 크기를 보고, 믿지 못할 보낸 쪽은 `Error("untrusted sender")`) · `isServerFrame(frameUrl: string | undefined, serverOrigin: string): boolean`.
- `src/preload.ts`(샌드박스, `electron`만): `process.argv`의 `--smde-server-origin=<origin>`(main이 `additionalArguments`로)과 `location.origin`이 같을 때만 `window.smdeDesktop = { version: 1, authStore: { get, set, remove, getAllKeys } }`. 채널 글은 `ipc.ts`와 같아야 한다(시험이 두 파일 글을 대조).
- `findStoredOidcUser(entries): { authority: string; clientId: string; refreshToken: string | null } | null` — oidc-client-ts 키 `user:<authority>:<client_id>`(authority에 `:`가 있으니 마지막 `:`로 가름) · `revokeRefreshToken(user, fetchFn, timeoutMs = 5000): Promise<"revoked" | "skipped" | "failed">` — `<authority>/.well-known/openid-configuration`의 `revocation_endpoint`에 `application/x-www-form-urlencoded` `token` · `token_type_hint=refresh_token` · `client_id`.
- 메뉴 `sign-out`: 폐기 → `store.clear()` → Keycloak origin 쿠키 지우기(`session.clearStorageData({ origin, storages: ["cookies"] })`) → 서버 `/` 다시 열기. 저장소가 메모리뿐이면 정보 창의 한 줄로 알림(`persistent`).
- 프런트: `interface DesktopAuthStore { get(key: string): Promise<string | null>; set(key: string, value: string): Promise<void>; remove(key: string): Promise<string | null>; getAllKeys(): Promise<string[]> }` · `interface DesktopBridge { version: number; authStore: DesktopAuthStore }` · `readDesktopBridge(source: unknown = globalThis.window): DesktopBridge | null`(모양이 아니면 null) · `buildOidcSettings(info, origin, desktop = readDesktopBridge())` — 다리가 있으면 `userStore: desktop.authStore` · `scope: "openid offline_access"`, 없으면 지금 그대로 · `useStoredSessionRenew(auth: AuthContextProps): boolean`(갱신 중이거나 곧 할 때 true).

- [x] **Step 1: desktop 시험** — `test/auth-store.test.ts`(가짜 Encryptor — 글을 뒤집고 머리표를 붙이는 식): 왕복 · 다른 인스턴스가 다시 읽음 · 파일에 평문 값이 없음(`readFileSync`에 값 글이 없다) · 못 씀 → `persistent false` · 파일 안 생김 · 깨진 파일 → 빈 채 시작 · 한도 넘는 키 · 값 · 개수 거절 · `set` 둘을 기다리지 않고 부른 뒤 다시 열면 둘 다 있음. `test/ipc.test.ts`: 가짜 ipc로 처리기 넷, 믿지 못할 보낸 쪽 거절, 틀린 꼴 거절, `isServerFrame`(같은 origin · 다른 port · file: · undefined). `preload` 채널 대조(두 파일 글). `test/sign-out.test.ts`: 키 가르기(`user:http://10.0.0.6:8080/realms/ai-portal:sop-md-editor-frontend`), refresh 없음 → skipped, 가짜 fetch로 폐기 본문 · 주소, 발견 실패 · 5xx · 시간 넘김 → failed.
- [x] **Step 2: frontend 시험** — `src/lib/desktop-bridge.test.ts`(다리 모양 · 아니면 null), `src/lib/keycloak-login.test.ts`에 더함(다리 있음 → userStore · scope, 없음 → 두 칸 없음), `src/lib/use-stored-session-renew.test.tsx`(가짜 auth: 만료 + refresh → `signinSilent` 한 번 · 그동안 true, 성공 뒤 다시 부르지 않음, 실패 → `removeUser` 한 번 · false, refresh 없음 · 이미 로그인 · 로딩 중 → 부르지 않음), `auth-provider` 게이트가 갱신 동안 `auth-loading`을 보이는 시험(있는 시험 파일이 있으면 거기에).
- [x] **Step 3: 실패를 본다** — `cd desktop && npx vitest run` · `cd frontend && npx vitest run src/lib/desktop-bridge.test.ts src/lib/keycloak-login.test.ts src/lib/use-stored-session-renew.test.tsx`.
- [x] **Step 4: 구현** — desktop `auth-store.ts` · `ipc.ts` · `preload.ts` · `sign-out.ts` + `main.ts` 잇기(창 `additionalArguments: ["--smde-server-origin=" + origin]`, 저장 파일 userData `auth-store.bin`, 메뉴 `sign-out` 보이기). frontend 네 파일. `use-stored-session-renew`는 실패한 refresh 토큰 글을 기억해 같은 토큰으로 다시 부르지 않는다(무한 되풀이 방지).
- [x] **Step 5: 통과 · 전체** — desktop `npx vitest run && npx tsc --noEmit -p tsconfig.json && npm run build`, frontend `npm run lint && npx tsc --noEmit -p tsconfig.json && npx vitest run` → PASS.
- [x] **Step 6: 문서 · 커밋** — `desktop/CLAUDE.md` · `frontend/CLAUDE.md`(keycloak-login 줄 · desktop-bridge · use-stored-session-renew), `PROGRESS.md`.
```bash
git add desktop/src desktop/test desktop/CLAUDE.md frontend/src/lib/desktop-bridge.ts frontend/src/lib/desktop-bridge.test.ts frontend/src/lib/keycloak-login.ts frontend/src/lib/keycloak-login.test.ts frontend/src/lib/use-stored-session-renew.ts frontend/src/lib/use-stored-session-renew.test.tsx frontend/src/components/auth-provider.tsx frontend/CLAUDE.md PROGRESS.md
git commit -m "feat(desktop): keep the login in a DPAPI-encrypted store with an offline token — 로그인 한 번(DPAPI 보관 · 오프라인 토큰)"
```

---

### Task DT3: 설치 파일 · 업데이트 서명 · 아이콘 · 안내

브랜치 `feat/desktop-3-installer-update`(DT2 끝에서).

**Interfaces (Produces):**
- `verifyInstallerSignature(data: Buffer, signatureBase64: string, publicKeyPem: string): boolean`(Ed25519, `crypto.verify(null, …)`, 틀린 키 · 글은 false — 던지지 않는다) · `buildSignatureUrl(feedUrl: string, fileUrl: string): string`(피드 기준 상대 주소 + `.sig`, 피드 밖 origin이면 던짐) · `startUpdater(deps)` — 패키지 · win32 · 공개 키 · 피드가 다 있을 때만. electron-updater generic(`setFeedURL`), `autoDownload = true` · `autoInstallOnAppQuit = false`, `update-downloaded`에서 서명을 받아 확인 → 맞으면 `autoInstallOnAppQuit = true` + 메뉴 `restart-to-update` 켬, 틀리면 깔지 않고 로그(클래스 이름 · 상태만). 시작 30초 뒤 · 6시간마다 확인, 오류는 앱을 막지 않는다.
- `scripts/app-config.mjs` — `buildAppConfig(env): AppConfig`(env `SMDE_SERVER_URL` · `SMDE_UPDATE_PUBLIC_KEY`(PEM 글 또는 파일 경로) · `SMDE_UPDATE_URL`(없으면 `<서버>/desktop/`), 틀린 값은 던짐) · `write-app-config.mjs`(→ `build/app-config.json`, 추적 안 함).
- `scripts/release-keygen.mjs --out <폴더>`(Ed25519, 비밀 키 파일 `0600`, 저장소 안 경로는 거절, 공개 키 PEM을 찍음) · `scripts/release-sign.mjs --key <비밀 키> <설치 파일>`(→ `<설치 파일>.sig`, base64).
- `scripts/make-icons.mjs` → `assets/icon.png`(512) · `assets/icon.ico`(16 · 32 · 48 · 256 PNG 칸) — 의존성 없이(zlib). 임시 아이콘(흑백 문서 모양), 제품 이름이 정해지면 바꾼다.
- electron-builder 설정(`package.json` `build`): `appId`(첫 배포 뒤 바꾸지 않음 — 주석 대신 README), `productName`, `directories.output: "release"`, `files`(`dist/**` · `pages/**` · `assets/icon.png` · `package.json`), `extraResources` `build/app-config.json` → `app-config.json`, `win { target: nsis x64, icon }`, `artifactName: "sop-md-editor-setup-${version}.${ext}"`, `nsis { oneClick: true, perMachine: false, allowElevation: false, deleteAppDataOnUninstall: true }`, `publish { provider: "generic", url: <자리 표시 — 실행 때 setFeedURL이 바꾼다> }`(latest.yml을 만들려고), Electron fuses(`node_modules/app-builder-lib/scheme.json`에 `electronFuses`가 있으면 그것으로 — RunAsNode · NODE_OPTIONS · --inspect 끔, 쿠키 암호화 · asar 무결성 · asar에서만 켬. 없으면 `@electron/fuses`를 afterPack에서 — 그때는 의존성 추가 까닭을 PROGRESS에).
- scripts: `icons` · `config` · `dist:win`(build → config → `electron-builder --win nsis --x64 --publish never`) · `release:keygen` · `release:sign`. dependencies `electron-updater`, devDependencies `electron-builder`.

- [x] **Step 1: 시험** — `test/updater.test.ts`(키 쌍을 시험 안에서 만들어 맞음 · 글 한 바이트 바뀜 · 다른 키 · 깨진 base64 → false; `buildSignatureUrl` 상대 · 절대 · 밖 origin), `test/app-config.test.ts`(`buildAppConfig` 빈 env → 모두 null, 주소 다듬기, 공개 키 PEM 아님 → 던짐, 업데이트 주소 기본값), `test/release-scripts.test.ts`(임시 폴더에 keygen → sign → verify 왕복, 저장소 안 `--out` 거절), `test/icons.test.ts`(PNG 머리 · ICO 머리 · 칸 수).
- [x] **Step 2: 실패를 본다 → 구현 → 통과** — `npx vitest run && npx tsc --noEmit -p tsconfig.json && npm run build`.
- [x] **Step 3: `desktop/README.md`** — 무엇 · 개발 실행(bash · PowerShell) · 빌드 env · `dist:win` · 릴리스(keygen → 빌드 → sign → 서버 `/desktop/`에 exe · blockmap · latest.yml · sig) · 서명(W11, jsign) · Keycloak 확인(설계 §7) · **윈도우 PC 확인 순서**(설치 → SmartScreen → 처음 로그인 → 끄고 다시 켜기 → 하루 뒤 · SSO 세션이 끝난 뒤 다시 켜기 → 로그아웃 → 다시 로그인 → 업데이트 → 제거) · 문제가 생기면.
- [x] **Step 4: 문서 · 커밋** — `desktop/CLAUDE.md`, 루트 `README.md`(desktop 한 줄), `PROGRESS.md`. 설치 파일 빌드(`dist:win`)는 메인 세션이 DT4에서.
```bash
git add desktop/package.json desktop/package-lock.json desktop/src desktop/scripts desktop/assets desktop/test desktop/README.md desktop/CLAUDE.md README.md PROGRESS.md
git commit -m "feat(desktop): NSIS installer, signed updates and app icons — 설치 파일 · 서명 확인 업데이트 · 아이콘"
```

---

### Task DT4: 맥에서 확인 (메인 세션)

브랜치 `chore/desktop-4-verify`(DT3 끝에서). 메인 세션이 한다 — 서버 · Keycloak 컨테이너 · 앱 창을 띄운다.

- [x] **Step 1: 로컬 Keycloak** — `desktop/e2e/keycloak-setup.sh <앱 origin>`: `quay.io/keycloak/keycloak` 컨테이너(`start-dev`, `KC_HOSTNAME` = 맥 LAN 주소 — iss가 흔들리지 않게)에 realm `ai-portal` · public 클라이언트 `sop-md-editor-frontend`(redirect `<앱 origin>/*`, web origin) · 합성 사용자 `qa.member`(비밀번호는 실행 때 만들어 파일로만) · 시험용 짧은 SSO 세션(최대 2분) · access 토큰 1분. 컨테이너 이름 `smde-kc-e2e`, 끝나면 내가 띄운 것만 내린다.
- [x] **Step 2: 앱 몰기** — `desktop/e2e/login-keep.mjs`(playwright-core `_electron`, `--use-mock-keychain` — 맥 키체인 창이 뜨지 않게, `SMDE_DESKTOP_USER_DATA`는 임시 폴더): 처음 → `login-keycloak` → Keycloak 폼 → 문서 목록, 창 안 `isSecureContext` · 인가 요청에 `code_challenge`(PKCE) · `scope`에 `offline_access` · 저장 파일에 토큰 글이 없음 → 앱 끔 → SSO 세션 최대를 넘길 때까지 기다림 → 다시 켬 → 로그인 폼 없이 목록 · `grant_type=refresh_token` 요청 → 메뉴 `sign-out` → 로그인 카드 · 저장 파일 빔 · Keycloak 사용자의 오프라인 세션 0. 브라우저(Chrome) 길: 같은 서버에서 로그인 → 새 창은 지금처럼 로그인(바뀌지 않음).
- [x] **Step 3: 설치 파일** — `SMDE_SERVER_URL=<맥 LAN origin> SMDE_UPDATE_PUBLIC_KEY=<임시 키> npm run dist:win` → `release/`에 exe · blockmap · latest.yml, `file`로 PE 확인, `win-unpacked/resources/app-config.json`이 넣은 값, asar 목록에 `dist/main.js` · `dist/preload.js`, 임시 비밀 키로 `release:sign -- --version <판>` → `verifyUpdateSignature` isValid(설치 파일 이름 · 판 · 바이트).
- [x] **Step 4: 그림** — 앱 창 1600 · 1080(로그인 카드 · Keycloak 폼 · 문서 목록 · 서버 주소 페이지 · 연결 실패 페이지).
- [x] **Step 5: 문서 · 커밋** — `desktop/e2e/README.md`(돌리는 법, bash만 — 맥 전용), 맥에서 못 본 것과 윈도우 PC 확인 순서는 `desktop/README.md`, `PROGRESS.md`.

---

## 범위 밖

- 서버 `/desktop/` 자리(nginx `location` · 폴더 마운트) · 첫 배포 · 공지(사용자, 설계 §7).
- 코드 서명 실제 적용(인증서가 생긴 뒤 — README에 jsign 절차만).
- 맥 · 리눅스 배포, 앱만의 기능(알림 · 파일 연결), 서버 HTTPS.
