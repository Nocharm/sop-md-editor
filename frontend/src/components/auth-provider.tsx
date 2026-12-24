// 인증 층 — 부팅 때 backend가 알린 모드로 dev는 그대로, keycloak은 로그인 게이트(만료된 저장 로그인은 조용한 갱신을 먼저) + 토큰 공급(setTokenSource · setTokenRenewer) + 다시 로그인(SignInAgainContext) + 로그아웃(SignOutContext) + 지금 사람(LoginIdContext)을 씌운다. 이 탭에 로그인한 사람이 바뀌면 앞사람이 쓴 글을 지우고, 이 사람이 쓰다 만 글이 있으면 어느 화면에서든 창을 닫을 때 묻는다.
// 출처: sop-archivist frontend/src/components/providers.tsx (2026-12-21 복사 후 줄임 — 세션 · 앱 셸 · 자동 prompt=none 로그인을 뺐다, 로그아웃은 2026-12-24에 새로)
"use client";

import type { User } from "oidc-client-ts";
import { AuthProvider as OidcAuthProvider, useAuth } from "react-oidc-context";
import { usePathname } from "next/navigation";
import { createContext, useContext, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";

import { setTokenRenewer, setTokenSource } from "@/lib/api";
import type { AuthModeInfo } from "@/lib/auth-mode";
import { readDevUser } from "@/lib/dev-auth";
import { MESSAGES } from "@/lib/i18n-messages";
import { getUserManager, sanitizeReturnPath, signOutOfKeycloak } from "@/lib/keycloak-login";
import { SignInAgainContext, type SignInAgain } from "@/lib/sign-in-again";
import { SignOutContext } from "@/lib/sign-out";
import { LoginIdContext, readLoginId } from "@/lib/signed-in-user";
import { useAuthModeLoader } from "@/lib/use-auth-mode";
import { useForgetOthers } from "@/lib/use-forget-others";
import { useTabTextWarning } from "@/lib/use-leave-warning";
import { useRedirect } from "@/lib/use-redirect";
import { useStoredSessionRenew } from "@/lib/use-stored-session-renew";

const LOGIN_PATH = "/login";

const AuthModeContext = createContext<AuthModeInfo | null>(null);

/** /login 페이지가 모드(dev · keycloak)를 알기 위해 읽는다. AuthProvider 안에서만 */
export function useAuthModeInfo(): AuthModeInfo {
  const info = useContext(AuthModeContext);
  if (info === null) throw new Error("useAuthModeInfo needs <AuthProvider> above it");
  return info;
}

// 로그인 단추가 signinRedirect의 state에 실어 보낸 돌아갈 경로 — 콜백이 끝나면 게이트가 여기로 보낸다
let returnPathAfterLogin = "/";

function readNextFromState(user: User | void): string {
  const state: unknown = user ? user.state : null;
  return sanitizeReturnPath(typeof state === "object" && state !== null && "next" in state ? state.next : null, window.location.origin);
}

// 조용한 갱신 iframe의 콜백은 user가 없다 — 그때는 돌아갈 경로를 건드리지 않는다
function handleSigninCallback(user: User | void): void {
  if (user) returnPathAfterLogin = readNextFromState(user);
}

// 서버가 그려 보내는 첫 그림이라 이 사람의 언어를 모른다 — 두 언어를 다 두고 <html lang>(머리 스크립트가 먼저 맞춘다)이 하나를 숨긴다
function AuthLoading() {
  return (
    <div data-testid="auth-loading" className="p-4 text-sm text-ink-2">
      <span className="[html[lang=ko]_&]:hidden">{MESSAGES.en["auth.loading"]}</span>
      <span className="[html:not([lang=ko])_&]:hidden">{MESSAGES.ko["auth.loading"]}</span>
    </div>
  );
}

function AuthGate({ children }: { children: ReactNode }) {
  const auth = useAuth();
  const pathname = usePathname();
  const isLoginPage = pathname === LOGIN_PATH;
  // 다시 켠 앱 · 덮었다 연 노트북: access 토큰은 만료됐어도 refresh 토큰이 있으면 로그인 화면이 번쩍이기 전에 갱신을 기다린다
  const isRenewing = useStoredSessionRenew(auth);
  const isSettled = !auth.isLoading && !auth.activeNavigator && !isRenewing;
  // 조용한 갱신은 /login을 숨은 iframe으로 불러온다 — 그 안에서 홈으로 이동하면 부모가 받을 응답이 사라진다
  const isInFrame = window.self !== window.top;
  const loginId = auth.isAuthenticated && auth.user ? readLoginId(auth.user) : null;
  const [isSigningOut, setIsSigningOut] = useState(false);
  useForgetOthers(loginId);
  useTabTextWarning(isSigningOut ? null : loginId);

  // 남긴 글이 있는지는 단추가 먼저 묻는다(settings/my-info) — 브라우저까지 물으면, 거기서 머문 사람은 로그인만 지워진 화면에 남는다. 그래서 그 듣기를 거둔 뒤에 떠난다
  async function handleSignOut() {
    flushSync(() => setIsSigningOut(true));
    await signOutOfKeycloak(auth, window.location.origin);
    setIsSigningOut(false);
  }

  let redirectTo: string | null = null;
  if (isSettled && !auth.isAuthenticated && !isLoginPage) {
    redirectTo = `${LOGIN_PATH}?next=${encodeURIComponent(pathname + window.location.search + window.location.hash)}`; // #자리까지 — 새 탭으로 연 매뉴얼이 로그인 뒤 그 절에서 열리게
  } else if (isSettled && auth.isAuthenticated && isLoginPage && !isInFrame) {
    redirectTo = returnPathAfterLogin;
  }
  useRedirect(redirectTo);

  if (isLoginPage) {
    // 콜백을 처리하는 중이거나 이미 로그인됐으면(이동 대기) 로그인 카드가 끼어들지 않게 한다
    return auth.isLoading || auth.isAuthenticated || isRenewing ? <AuthLoading /> : <>{children}</>;
  }
  if (!auth.isAuthenticated) return <AuthLoading />;
  return (
    <LoginIdContext.Provider value={loginId}>
      <SignOutContext.Provider value={handleSignOut}>{children}</SignOutContext.Provider>
    </LoginIdContext.Provider>
  );
}

function KeycloakAuth({ modeInfo, children }: { modeInfo: AuthModeInfo; children: ReactNode }) {
  // 토큰 공급자는 렌더 중에 꽂는다 — 자식 화면의 첫 요청이 이 컴포넌트의 effect보다 먼저 나가기 때문(effect는 자식이 먼저 돈다)
  const [userManager] = useState(() => {
    const manager = getUserManager(modeInfo, window.location.origin);
    setTokenSource(async () => (await manager.getUser())?.access_token ?? null);
    setTokenRenewer(async () => ((await manager.getUser()) ? ((await manager.signinSilent())?.access_token ?? null) : null));
    return manager;
  });
  // 세션이 끝나 조용한 갱신도 실패하면 react-oidc-context는 로그인된 채로 남는다 — 저장된 사용자를 지우면 게이트가 /login?next=<지금 화면>으로
  // 보내고, 로그인 뒤 그 next로 돌아온다(로그인 단추가 state에 싣는 경로)
  const [signInAgain] = useState<SignInAgain>(() => () => userManager.removeUser());
  return (
    <OidcAuthProvider userManager={userManager} onSigninCallback={handleSigninCallback}>
      <SignInAgainContext.Provider value={signInAgain}>
        <AuthGate>{children}</AuthGate>
      </SignInAgainContext.Provider>
    </OidcAuthProvider>
  );
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const modeInfo = useAuthModeLoader();
  const devLoginId = modeInfo?.mode === "dev" ? readDevUser() : null; // 바꾸면 페이지를 새로 읽는다(rail). keycloak의 사람은 AuthGate가 안다
  useForgetOthers(devLoginId);
  useTabTextWarning(devLoginId);
  if (modeInfo === null) return <AuthLoading />; // 모드가 정해지기 전에 자식을 그리면 인증 없이 API를 부르는 창이 생긴다
  if (modeInfo.mode === "dev") {
    setTokenSource(null);
    setTokenRenewer(null);
  }
  return (
    <AuthModeContext.Provider value={modeInfo}>
      {modeInfo.mode === "dev" ? children : <KeycloakAuth modeInfo={modeInfo}>{children}</KeycloakAuth>}
    </AuthModeContext.Provider>
  );
}
