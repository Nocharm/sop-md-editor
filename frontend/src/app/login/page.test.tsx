// 로그인 페이지 시험 — 실패 줄(login.failed)은 사람이 시작한 로그인(단추 · Keycloak에서 돌아온 콜백)이 실패했을 때만, 저장된 로그인 갱신(useStoredSessionRenew)이 실패해 react-oidc-context에 남은 signinSilent 오류로는 보이지 않는다.
import type { ErrorContext } from "react-oidc-context";
import { describe, expect, it, vi } from "vitest";

import type { AuthModeInfo } from "@/lib/auth-mode";
import { MESSAGES } from "@/lib/i18n-messages";
import { clickTestId, hasTestId, installDomHarness, readTestId, renderUi } from "@/test-utils/dom-harness";

import LoginPage from "./page";

const KEYCLOAK_INFO: AuthModeInfo = { mode: "keycloak", keycloakIssuer: "http://keycloak.test/realms/test-realm", keycloakClientId: "sop-md-editor-frontend" };

const mocks = vi.hoisted(() => ({
  auth: { error: undefined as unknown, signinRedirect: vi.fn(async () => {}) },
}));

vi.mock("next/navigation", () => ({ useRouter: () => ({ replace: vi.fn() }) }));
vi.mock("@/components/auth-provider", () => ({ useAuthModeInfo: () => KEYCLOAK_INFO }));
vi.mock("react-oidc-context", () => ({ useAuth: () => mocks.auth }));

installDomHarness();

/** What react-oidc-context keeps in auth.error when a navigator fails — source names the call */
function makeAuthError(source: "signinSilent" | "signinCallback" | "signinRedirect" | "signoutRedirect"): ErrorContext {
  if (source === "signinCallback") return Object.assign(new Error("invalid_grant"), { source });
  return Object.assign(new Error("Sign-in failed"), { source, args: undefined });
}

async function renderLogin(error: ErrorContext | undefined): Promise<void> {
  mocks.auth.error = error;
  mocks.auth.signinRedirect.mockReset();
  await renderUi(<LoginPage />);
}

describe("LoginPage (keycloak)", () => {
  it("shows the card without the failure line after a stored sign-in could not be renewed", async () => {
    await renderLogin(makeAuthError("signinSilent"));
    expect(hasTestId("login-card")).toBe(true);
    expect(hasTestId("login-error")).toBe(false);
  });

  it("shows the failure line when the sign-in came back from Keycloak and failed", async () => {
    await renderLogin(makeAuthError("signinCallback"));
    expect(readTestId("login-error")).toBe(MESSAGES.en["login.failed"]);
  });

  it("shows the failure line when the sign-in could not be started", async () => {
    await renderLogin(makeAuthError("signinRedirect"));
    expect(readTestId("login-error")).toBe(MESSAGES.en["login.failed"]);
  });

  it("shows the failure line when the sign-in button's redirect throws", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    await renderLogin(makeAuthError("signinSilent"));
    mocks.auth.signinRedirect.mockRejectedValueOnce(new TypeError("blocked"));
    await clickTestId("login-keycloak");
    expect(readTestId("login-error")).toBe(MESSAGES.en["login.failed"]);
  });

  it("says that the company sign-in may still be open when the sign-out could not reach Keycloak — that is no failed sign-in", async () => {
    await renderLogin(makeAuthError("signoutRedirect"));
    expect(readTestId("login-sign-out-incomplete")).toBe(MESSAGES.en["login.sign-out-incomplete"]);
    expect(hasTestId("login-error")).toBe(false);
  });

  it("shows no failure line before any sign-in", async () => {
    await renderLogin(undefined);
    expect(hasTestId("login-card")).toBe(true);
    expect(hasTestId("login-error")).toBe(false);
  });
});
