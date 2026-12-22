// Keycloak OIDC 설정과 로그인 뒤 돌아갈 경로 거르기 — AuthProvider(UserManager)와 /login 페이지가 같은 설정을 써야 토큰 교환이 맞는다.
// 출처: sop-archivist frontend/src/lib/keycloak-login.ts (2026-12-21 복사 후 수정 — origin을 인자로 받고, UserManager는 하나만 만든다)
import { UserManager, type UserManagerSettings } from "oidc-client-ts";

import type { AuthModeInfo } from "./auth-mode";
import { readDesktopBridge, type DesktopBridge } from "./desktop-bridge";

const LOGIN_PATH = "/login";

export function buildOidcSettings(info: AuthModeInfo, origin: string, desktop: DesktopBridge | null = readDesktopBridge()): UserManagerSettings {
  const settings: UserManagerSettings = {
    authority: info.keycloakIssuer,
    client_id: info.keycloakClientId,
    // 콜백과 조용한 갱신(숨은 iframe)이 모두 /login으로 돌아온다 — Keycloak 클라이언트의 Valid redirect URIs에 `<origin>/*`가 있어야 한다
    redirect_uri: `${origin}${LOGIN_PATH}`,
    // PKCE는 crypto.subtle이 필요한데 평문 HTTP(<server-ip>:<포트>)에는 없다. 있는 곳(localhost · HTTPS)에서만 켠다.
    // Keycloak 클라이언트는 PKCE를 필수로 걸지 않고 선택으로 둔다 — 필수면 평문 HTTP 로그인이 거부된다.
    disablePKCE: !globalThis.crypto?.subtle,
  };
  if (desktop === null) return settings;
  // 윈도우 앱에서만: 사용자(토큰 포함)는 앱이 DPAPI로 암호화해 두고(sessionStorage가 아니라 껐다 켜도 남는다), 오프라인 토큰이라 SSO 세션이 끝나도 산다(설계 W4 · W5)
  return { ...settings, userStore: desktop.authStore, scope: "openid offline_access" };
}

let cachedManager: { key: string; manager: UserManager } | null = null;

/** 앱 하나에 UserManager 하나 — 둘이면 조용한 갱신이 두 번 돌고 토큰 저장소 이벤트가 엇갈린다(StrictMode가 두 번 부르기도 한다) */
export function getUserManager(info: AuthModeInfo, origin: string): UserManager {
  const key = `${origin}|${info.keycloakIssuer}|${info.keycloakClientId}`;
  if (cachedManager?.key !== key) cachedManager = { key, manager: new UserManager(buildOidcSettings(info, origin)) };
  return cachedManager.manager;
}

// 제어 문자(0~31 · 127)와 역슬래시 — 브라우저는 탭 · 줄바꿈을 지우고 \를 /로 읽어 "/<탭>/evil"이 //evil이 된다
const UNSAFE_PATH_CHARS = /[\x00-\x1f\x7f\\]/;

/** 로그인 뒤 돌아갈 앱 안 경로. 같은 origin으로 풀리지 않는 값과 /login 자신은 홈으로 */
export function sanitizeReturnPath(value: unknown, origin: string): string {
  if (typeof value !== "string" || !value.startsWith("/") || UNSAFE_PATH_CHARS.test(value)) return "/";
  let url: URL;
  try {
    url = new URL(value, origin);
  } catch {
    return "/";
  }
  if (url.origin !== origin || url.pathname === LOGIN_PATH) return "/";
  return url.pathname + url.search + url.hash;
}
