// 저장된 로그인 이어 가기 — 저장된 사용자의 access 토큰이 만료됐어도 refresh 토큰이 있으면 로그인 화면으로 보내기 전에 조용한 갱신을 한 번(설계 W6 (2)).
// 실패하면 저장된 사용자를 지워 게이트가 로그인 화면으로 보내고, 실패한 토큰은 다시 쓰지 않는다(되풀이 방지). effect는 공용 훅에만.
"use client";

import { useEffect, useEffectEvent, useRef, useState } from "react";
import type { AuthContextProps } from "react-oidc-context";

export type StoredSessionAuth = Pick<AuthContextProps, "user" | "isLoading" | "isAuthenticated" | "activeNavigator" | "signinSilent" | "removeUser">;

function readErrorName(error: unknown): string {
  return error instanceof Error ? error.name : typeof error;
}

/** 만료로 로그인 밖이 된 저장 사용자의 refresh 토큰, 없으면 null — 로딩 중인지는 보지 않는다(갱신을 시작할 때 본다) */
function readRenewableRefreshToken(auth: StoredSessionAuth): string | null {
  const user = auth.user;
  if (auth.isAuthenticated || user === null || user === undefined || user.expired !== true) return null;
  return typeof user.refresh_token === "string" && user.refresh_token !== "" ? user.refresh_token : null;
}

/** 갱신 중이거나 곧 할 때 true — 게이트가 그동안 로그인 화면 대신 로딩을 보인다 */
export function useStoredSessionRenew(auth: StoredSessionAuth): boolean {
  const [failedTokens, setFailedTokens] = useState<readonly string[]>([]);
  // 같은 토큰으로 두 번 시작하지 않게 — effect가 다시 도는 때(StrictMode, 갱신 답과 아래 state 사이의 렌더)가 있다
  const startedToken = useRef<string | null>(null);
  const candidate = readRenewableRefreshToken(auth);
  const token = candidate !== null && !failedTokens.includes(candidate) ? candidate : null;
  const isSettled = !auth.isLoading && auth.activeNavigator === undefined;

  const renew = useEffectEvent(async (refreshToken: string) => {
    if (startedToken.current === refreshToken) return;
    startedToken.current = refreshToken;
    let isRenewed = false;
    try {
      // react-oidc-context는 실패를 던지지 않고 null로 돌려준다(auth.error에 남김) — 던지는 경우도 실패로 본다
      isRenewed = (await auth.signinSilent()) !== null;
    } catch (error) {
      console.warn("auth: the stored sign-in could not be renewed", { error: readErrorName(error) });
    }
    startedToken.current = null;
    if (isRenewed) return;
    setFailedTokens((tokens) => [...tokens, refreshToken]);
    try {
      await auth.removeUser();
    } catch (error) {
      console.warn("auth: the stored user could not be removed", { error: readErrorName(error) });
    }
  });

  useEffect(() => {
    if (token !== null && isSettled) void renew(token);
  }, [token, isSettled]);

  return token !== null;
}
