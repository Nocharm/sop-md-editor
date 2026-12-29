// 로그인 페이지 — keycloak 모드는 로그인 단추(콜백과 조용한 갱신도 이 주소로 돌아온다, 처리는 AuthProvider), dev 모드는 로그인 없이 홈으로.
// 출처: sop-archivist frontend/src/app/login/page.tsx (2026-12-21 복사 후 줄임 — 자동 prompt=none · 모든 세션 종료 · dev 사용자 고르기를 뺐다)
"use client";

import { useAuth } from "react-oidc-context";
import { useState } from "react";

import { useAuthModeInfo } from "@/components/auth-provider";
import { BrandMark, BrandName } from "@/components/brand";
import { Button } from "@/components/ui/button";
import type { AuthModeInfo } from "@/lib/auth-mode";
import { useT } from "@/lib/i18n";
import { sanitizeReturnPath } from "@/lib/keycloak-login";
import { useRedirect } from "@/lib/use-redirect";

function DevLogin() {
  const t = useT();
  useRedirect("/"); // dev 모드는 왼쪽 막대 "나" 메뉴에서 사용자를 고른다 — 로그인 화면이 없다
  return (
    <p data-testid="login-dev" className="p-4 text-sm text-ink-2">
      {t("login.dev")}
    </p>
  );
}

function KeycloakLogin({ info }: { info: AuthModeInfo }) {
  const t = useT();
  const auth = useAuth();
  const [hasStartFailed, setHasStartFailed] = useState(false);
  // backend가 설정을 못 알렸으면(장애 폴백) 주소가 비어 로그인을 시작할 수 없다
  const isReady = info.keycloakIssuer !== "" && info.keycloakClientId !== "";
  // 저장된 로그인 갱신(useStoredSessionRenew — auth.signinSilent를 부르는 유일한 곳)이 실패하면 react-oidc-context가 source "signinSilent" 오류를
  // 남긴다. 사람이 시작한 로그인이 실패한 것이 아니라 그 오류로는 실패 줄을 보이지 않는다(만료된 로그인은 카드만). 로그아웃이 Keycloak에 닿지 못한 것(signoutRedirect)은 따로 알린다
  const isSignOutIncomplete = auth.error?.source === "signoutRedirect";
  const hasSigninFailed = hasStartFailed || (auth.error !== undefined && auth.error.source !== "signinSilent" && !isSignOutIncomplete);

  async function handleSignin() {
    setHasStartFailed(false);
    const next = sanitizeReturnPath(new URLSearchParams(window.location.search).get("next"), window.location.origin);
    try {
      await auth.signinRedirect({ state: { next } });
    } catch (error) {
      console.error("keycloak signin redirect failed", error instanceof Error ? error.name : "unknown");
      setHasStartFailed(true);
    }
  }

  return (
    <div className="flex min-h-[calc(100vh-3rem)] items-center justify-center">{/* 3rem = main의 위아래 여백(app/layout.tsx) */}
      <div data-testid="login-card" className="w-full max-w-sm space-y-4 rounded-md border border-line bg-surface p-6">
        <h1 className="flex items-center gap-2.5">
          <BrandMark className="size-8" />
          <BrandName className="text-2xl" />
        </h1>
        <p className="text-sm text-ink-2">{t("login.subtitle")}</p>
        <Button data-testid="login-keycloak" variant="primary" className="w-full" disabled={!isReady} onClick={() => void handleSignin()}>
          {t("login.keycloak")}
        </Button>
        {!isReady ? (
          <p data-testid="login-unavailable" className="text-sm text-ink-2">
            {t("login.unavailable")}
          </p>
        ) : null}
        {isSignOutIncomplete ? (
          <p data-testid="login-sign-out-incomplete" role="alert" className="text-sm text-warn">
            {t("login.sign-out-incomplete")}
          </p>
        ) : null}
        {hasSigninFailed ? (
          <p data-testid="login-error" className="text-sm text-danger">
            {t("login.failed")}
          </p>
        ) : null}
      </div>
    </div>
  );
}

export default function LoginPage() {
  const info = useAuthModeInfo();
  return info.mode === "dev" ? <DevLogin /> : <KeycloakLogin info={info} />;
}
