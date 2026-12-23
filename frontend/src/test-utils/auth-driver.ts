// 인증 시험 도우미 — react-oidc-context처럼 움직이는 가짜 auth(조용한 갱신 중엔 로딩, 성공하면 새 사용자, 실패하면 null)와 저장된 사용자 만들기. 시험 파일에서만 부른다.
import { User } from "oidc-client-ts";
import type { AuthContextProps } from "react-oidc-context";
import { vi } from "vitest";

import type { StoredSessionAuth } from "@/lib/use-stored-session-renew";

type DrivenAuth = StoredSessionAuth & Pick<AuthContextProps, "signoutRedirect" | "revokeTokens">;

export function makeStoredUser({ refreshToken, isExpired, loginId }: { refreshToken?: string; isExpired: boolean; loginId?: string }): User {
  const now = Math.floor(Date.now() / 1000);
  return new User({
    access_token: "access-SECRET",
    token_type: "Bearer",
    refresh_token: refreshToken,
    profile: { sub: "u1", preferred_username: loginId, iss: "http://keycloak.test/realms/test-realm", aud: "sop-md-editor-frontend", exp: now, iat: now },
    expires_at: isExpired ? now - 60 : now + 300,
  });
}

/** read · subscribe go to useSyncExternalStore; renewal settles the signinSilent that is running, leaving the signoutRedirect */
export function createAuthDriver(user: User | null, overrides: Partial<DrivenAuth> = {}) {
  const listeners = new Set<() => void>();
  const renewal = Promise.withResolvers<User | null>();
  const leaving = Promise.withResolvers<void>(); // 페이지가 Keycloak으로 떠나면 영영 끝나지 않는다 — 끝내면 닿지 못한 것이다
  let auth: DrivenAuth;
  function update(patch: Partial<DrivenAuth>) {
    auth = { ...auth, ...patch };
    for (const listener of listeners) listener();
  }
  const signinSilent = vi.fn(async () => {
    update({ isLoading: true, activeNavigator: "signinSilent" });
    const renewed = await renewal.promise;
    if (renewed !== null) update({ user: renewed, isAuthenticated: true });
    update({ isLoading: false, activeNavigator: undefined });
    return renewed;
  });
  const removeUser = vi.fn(async () => {
    update({ user: null, isAuthenticated: false });
  });
  // oidc-client-ts는 저장된 사용자를 먼저 지우고 Keycloak으로 떠난다
  const signoutRedirect = vi.fn(async () => {
    update({ isLoading: true, activeNavigator: "signoutRedirect" });
    update({ user: null, isAuthenticated: false });
    await leaving.promise;
    update({ isLoading: false, activeNavigator: undefined });
  });
  auth = {
    user,
    isLoading: false,
    activeNavigator: undefined,
    isAuthenticated: user !== null && user.expired === false,
    signinSilent,
    removeUser,
    signoutRedirect,
    revokeTokens: vi.fn(async () => {}),
    ...overrides,
  };
  return {
    read: () => auth,
    subscribe(listener: () => void) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    update,
    renewal,
    leaving,
    signinSilent,
    removeUser,
    signoutRedirect,
  };
}

export type AuthDriver = ReturnType<typeof createAuthDriver>;
