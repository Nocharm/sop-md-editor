// Keycloak OIDC 설정과 로그인 뒤 돌아갈 경로 거르기 — AuthProvider(UserManager)와 /login 페이지가 같은 설정을 써야 토큰 교환이 맞는다.
// 출처: sop-archivist frontend/src/lib/keycloak-login.ts (2026-12-21 복사 후 수정 — origin을 인자로 받고, UserManager는 하나만 만든다)
import { UserManager, type UserManagerSettings } from "oidc-client-ts";

import type { AuthModeInfo } from "./auth-mode";

const LOGIN_PATH = "/login";

export function buildOidcSettings(info: AuthModeInfo, origin: string): UserManagerSettings {
  return {
    authority: info.keycloakIssuer,
    client_id: info.keycloakClientId,
    // 콜백과 조용한 갱신(숨은 iframe)이 모두 /login으로 돌아온다 — Keycloak 클라이언트의 Valid redirect URIs에 `<origin>/*`가 있어야 한다
    redirect_uri: `${origin}${LOGIN_PATH}`,
    // PKCE는 crypto.subtle이 필요한데 평문 HTTP(<server-ip>:<포트>)에는 없다. 있는 곳(localhost · HTTPS)에서만 켠다.
    // Keycloak 클라이언트는 PKCE를 필수로 걸지 않고 선택으로 둔다 — 필수면 평문 HTTP 로그인이 거부된다.
    disablePKCE: !globalThis.crypto?.subtle,
  };
}

let cachedManager: { key: string; manager: UserManager } | null = null;

/** 앱 하나에 UserManager 하나 — 둘이면 조용한 갱신이 두 번 돌고 토큰 저장소 이벤트가 엇갈린다(StrictMode가 두 번 부르기도 한다) */
export function getUserManager(info: AuthModeInfo, origin: string): UserManager {
  const key = `${origin}|${info.keycloakIssuer}|${info.keycloakClientId}`;
  if (cachedManager?.key !== key) cachedManager = { key, manager: new UserManager(buildOidcSettings(info, origin)) };
  return cachedManager.manager;
}

/** 로그인 뒤 돌아갈 앱 안 경로. 밖으로 나가는 주소(//host · https://…)와 /login 자신은 홈으로 */
export function sanitizeReturnPath(value: unknown): string {
  if (typeof value !== "string" || !value.startsWith("/") || value.startsWith("//") || value.startsWith("/\\")) return "/";
  if (value === LOGIN_PATH || value.startsWith(`${LOGIN_PATH}?`) || value.startsWith(`${LOGIN_PATH}#`)) return "/";
  return value;
}
