// auth-provider 시험 — 게이트는 저장된 로그인을 조용히 갱신하는 동안 로딩 줄을 보이고(로그인 화면이 먼저 번쩍이지 않게), 갱신이 실패하면 그때 /login으로 보낸다. refresh 토큰이 없으면 전처럼 바로 /login.
import { act, useSyncExternalStore, type ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { createAuthDriver, makeStoredUser, type AuthDriver } from "@/test-utils/auth-driver";
import { hasTestId, installDomHarness, renderUi, settle } from "@/test-utils/dom-harness";

import { AuthProvider } from "./auth-provider";

const mocks = vi.hoisted(() => {
  const holder: { driver: AuthDriver | null } = { driver: null };
  return { holder, router: { replace: vi.fn() } };
});

function readDriver(): AuthDriver {
  if (mocks.holder.driver === null) throw new Error("renderGate sets the auth driver first");
  return mocks.holder.driver;
}

function useFakeAuth() {
  const driver = readDriver();
  return useSyncExternalStore(driver.subscribe, driver.read);
}

vi.mock("next/navigation", () => ({ usePathname: () => "/documents/3", useRouter: () => mocks.router }));
vi.mock("@/lib/use-auth-mode", () => ({
  useAuthModeLoader: () => ({ mode: "keycloak", keycloakIssuer: "http://keycloak.test/realms/test-realm", keycloakClientId: "sop-md-editor-frontend" }),
}));
vi.mock("react-oidc-context", () => ({
  AuthProvider: ({ children }: { children: ReactNode }) => children,
  useAuth: () => useFakeAuth(),
}));

installDomHarness();

beforeEach(() => {
  mocks.router.replace.mockClear();
});

async function renderGate(driver: AuthDriver): Promise<void> {
  mocks.holder.driver = driver;
  await renderUi(
    <AuthProvider>
      <p data-testid="page">page</p>
    </AuthProvider>,
  );
}

describe("AuthProvider gate", () => {
  it("shows the loading line, not the login page, while a stored sign-in is renewed", async () => {
    const driver = createAuthDriver(makeStoredUser({ refreshToken: "refresh-1", isExpired: true }));
    await renderGate(driver);
    expect(hasTestId("auth-loading")).toBe(true);
    expect(hasTestId("page")).toBe(false);
    expect(mocks.router.replace).not.toHaveBeenCalled();
    expect(driver.signinSilent).toHaveBeenCalledTimes(1);

    await act(async () => driver.renewal.resolve(makeStoredUser({ refreshToken: "refresh-2", isExpired: false })));
    await settle();
    expect(hasTestId("page")).toBe(true);
    expect(mocks.router.replace).not.toHaveBeenCalled();
  });

  it("sends to /login with the page to come back to once the renewal failed", async () => {
    const driver = createAuthDriver(makeStoredUser({ refreshToken: "refresh-1", isExpired: true }));
    await renderGate(driver);
    await act(async () => driver.renewal.resolve(null));
    await settle();
    expect(driver.removeUser).toHaveBeenCalledTimes(1);
    expect(mocks.router.replace).toHaveBeenCalledWith("/login?next=%2Fdocuments%2F3");
    expect(hasTestId("page")).toBe(false);
  });

  it("sends to /login right away when the stored user has no refresh token, as before", async () => {
    const driver = createAuthDriver(makeStoredUser({ isExpired: true }));
    await renderGate(driver);
    expect(mocks.router.replace).toHaveBeenCalledWith("/login?next=%2Fdocuments%2F3");
    expect(driver.signinSilent).not.toHaveBeenCalled();
  });
});
