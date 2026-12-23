---
paths:
  - "frontend/src/app/login/**"
  - "frontend/src/components/auth-provider*"
  - "frontend/src/test-utils/auth-driver.ts"
  - "frontend/src/lib/{auth-mode,dev-auth,keycloak-login,desktop-bridge,sign-in-again,sign-out,signed-in-user}*"
  - "frontend/src/lib/{use-auth-mode,use-redirect,use-stored-session-renew}*"
---

# 로그인 · 로그아웃

경로는 `frontend/` 기준.

- `src/lib/auth-mode.ts` — `fetchAuthMode`(실패하면 가장 엄격한 keycloak).
- `dev-auth.ts` — `LOCAL_USERS`(backend `DEV_USERS`와 같은 값) · `readDevUser` · `writeDevUser`(`smde.devUser`).
- `src/lib/keycloak-login.ts` — `buildOidcSettings(info, origin, desktop = readDesktopBridge())`(콜백 `<origin>/login`, `crypto.subtle`이 없으면 `disablePKCE`, 윈도우 앱 다리가 있을 때만 `userStore` = 다리 · `scope` `openid offline_access` — 없으면 두 칸 없음) · `getUserManager`(앱에 하나) · `sanitizeReturnPath`(로그인 뒤 돌아갈 경로, 밖으로 나가는 주소 · /login은 홈).
- `desktop-bridge.ts` — `readDesktopBridge`(앱 preload가 서버 페이지에만 거는 `window.smdeDesktop`, 모양이 아니면 null) · `DesktopAuthStore`(oidc-client-ts `StateStore` 꼴).
- `use-stored-session-renew.ts` — `useStoredSessionRenew`(설계 W6 (2) — 만료된 저장 사용자에 refresh 토큰이 있으면 조용한 갱신 한 번, 갱신 중이거나 곧 할 때 true, 실패하면 `removeUser` 한 번, 실패한 토큰은 다시 쓰지 않는다 — 앱 · 브라우저 공통).
- `components/auth-provider.tsx` — `AuthProvider`(모드를 읽어 dev는 그대로, keycloak은 `react-oidc-context` + 게이트: 저장된 로그인을 갱신하는 동안은 로딩, 로그인 전이면 `/login?next=`, 콜백 뒤 `next`로, 지금 사람은 `LoginIdContext`로, `setTokenSource` · `setTokenRenewer`를 렌더 중에 꽂음 — 자식의 첫 요청이 effect보다 먼저라서, 다시 로그인 `SignInAgainContext` = `removeUser`(게이트가 `/login?next=<지금 화면>`으로)) · `useAuthModeInfo`.
- **로그아웃**은 설정 화면에만 있다(`sign-out.ts` `useSignOut` — dev는 null). `keycloak-login.ts` `signOutOfKeycloak`이 Keycloak의 세션을 끝내고 `<origin>/login`으로 돌아온다(등록은 `docs/deploy/setup-once.md` A3). oidc-client-ts는 저장된 사용자를 **먼저** 지우고 떠나므로, 떠날지 브라우저가 묻는데 거기서 머물면 로그인만 지워진 화면에 멈춘다 — 남긴 글이 있는지는 단추가 먼저 묻고(`useHasTabText`), 인증 층이 창을 닫을 때의 물음을 거둔 뒤에 떠난다. Keycloak에 닿지 못하면 이 앱에서만 로그아웃되고 `/login`이 그렇게 알린다(`auth.error.source` = `signoutRedirect` — 로그인 실패 줄과 가른다). 윈도우 앱 안이면 오프라인 토큰을 먼저 폐기한다(W13).
- `sign-in-again.ts` — `SignInAgainContext` · `useSignInAgain`(dev · 인증 층 밖은 null).
- `app/login/page.tsx`(`login-*` testid — keycloak은 로그인 단추, dev는 홈으로. 실패 줄 `login-error`는 사람이 시작한 로그인이 실패했을 때만 — 저장된 로그인 갱신이 남긴 `signinSilent` 오류는 빼고). effect는 `use-auth-mode.ts`
- `use-redirect.ts`에.
