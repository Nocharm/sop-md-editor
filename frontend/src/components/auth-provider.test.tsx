// auth-provider 시험 — 로그아웃은 다시 묻지 않고 Keycloak으로 떠난다. 게이트는 저장된 로그인을 조용히 갱신하는 동안 로딩 줄을 보이고(로그인 화면이 먼저 번쩍이지 않게), 갱신이 실패하면 그때 /login으로 보낸다. refresh 토큰이 없으면 전처럼 바로 /login. 같은 탭에 다시 로그인하면 친 원문과 쓰던 의견은 쓴 사람에게만 돌아오고, 그 글(그리던 흐름도도)이 있는 동안은 어느 화면에서 창을 닫아도 묻는다.
import { act, useState, useSyncExternalStore, type ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { buildKeptFlowKey, dropFlow, keepFlow } from "@/lib/kept-flow";
import { useSignOut } from "@/lib/sign-out";
import { useKeptText } from "@/lib/use-kept-text";
import { useUnsentWork } from "@/lib/use-unsent-work";
import { createAuthDriver, makeStoredUser, type AuthDriver } from "@/test-utils/auth-driver";
import { changeValue, clickTestId, findTestId, hasTestId, installDomHarness, isAskedOnClose, readTestId, renderUi, settle } from "@/test-utils/dom-harness";
import { makeBox, makeGraph } from "@/test-utils/flow-fixtures";

import { AuthProvider } from "./auth-provider";

const mocks = vi.hoisted(() => {
  const holder: { driver: AuthDriver | null; mode: "keycloak" | "dev" } = { driver: null, mode: "keycloak" };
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
  useAuthModeLoader: () => ({ mode: mocks.holder.mode, keycloakIssuer: "http://keycloak.test/realms/test-realm", keycloakClientId: "sop-md-editor-frontend" }),
}));
vi.mock("react-oidc-context", () => ({
  AuthProvider: ({ children }: { children: ReactNode }) => children,
  useAuth: () => useFakeAuth(),
}));

installDomHarness();

beforeEach(() => {
  mocks.holder.mode = "keycloak";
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

  it("keeps the place in the page too, so a manual opened in a new tab comes back to its section", async () => {
    window.location.hash = "#pairs";
    await renderGate(createAuthDriver(makeStoredUser({ isExpired: true })));
    window.location.hash = "";
    expect(mocks.router.replace).toHaveBeenCalledWith("/login?next=%2Fdocuments%2F3%23pairs");
  });

  it("sends to /login right away when the stored user has no refresh token, as before", async () => {
    const driver = createAuthDriver(makeStoredUser({ isExpired: true }));
    await renderGate(driver);
    expect(mocks.router.replace).toHaveBeenCalledWith("/login?next=%2Fdocuments%2F3");
    expect(driver.signinSilent).not.toHaveBeenCalled();
  });
});

describe("AuthProvider — signing out", () => {
  function SignOutProbe() {
    const signOut = useSignOut();
    return signOut ? <button type="button" data-testid="leave" onClick={() => void signOut()} /> : <p data-testid="no-sign-out" />;
  }

  async function renderProbe(driver: AuthDriver | null) {
    if (driver) mocks.holder.driver = driver;
    await renderUi(
      <AuthProvider>
        <SignOutProbe />
      </AuthProvider>,
    );
  }

  it("leaves for Keycloak without a second question, and without a glimpse of the login page", async () => {
    window.sessionStorage.setItem("smde.unsentReview.1.qa.member.7.ko", "{}"); // 단추가 이미 물었다
    const driver = createAuthDriver(makeStoredUser({ isExpired: false, loginId: "qa.member" }));
    await renderProbe(driver);
    expect(isAskedOnClose()).toBe(true);
    let wasAsked: boolean | null = null;
    driver.signoutRedirect.mockImplementationOnce(async () => {
      wasAsked = isAskedOnClose(); // 떠나는 순간
      driver.update({ user: null, isAuthenticated: false, isLoading: true, activeNavigator: "signoutRedirect" });
      await driver.leaving.promise;
    });
    await clickTestId("leave");
    expect(driver.signoutRedirect).toHaveBeenCalledWith({ post_logout_redirect_uri: "http://localhost:3000/login" });
    expect(wasAsked).toBe(false);
    expect(hasTestId("auth-loading")).toBe(true);
    expect(mocks.router.replace).not.toHaveBeenCalled();
  });

  it("goes to the login page when Keycloak could not be reached", async () => {
    const driver = createAuthDriver(makeStoredUser({ isExpired: false, loginId: "qa.member" }));
    await renderProbe(driver);
    await clickTestId("leave");
    await act(async () => driver.leaving.resolve());
    await settle();
    expect(mocks.router.replace).toHaveBeenCalledWith("/login?next=%2Fdocuments%2F3");
  });

  it("is not there in dev mode, which has no sign-in", async () => {
    mocks.holder.mode = "dev";
    await renderProbe(null);
    expect(hasTestId("no-sign-out")).toBe(true);
  });
});

describe("AuthProvider — what was written in this tab", () => {
  /** 쓰던 의견 하나와, 떠나기 전에 남긴 원문 */
  function Draft() {
    const { compose } = useUnsentWork(7, "ko");
    const kept = useKeptText(7, "ko", "서버 글\n");
    return (
      <>
        <textarea data-testid="draft" value={compose.draft?.body ?? ""} onFocus={() => compose.start("comment", null)} onChange={(event) => compose.change({ body: event.target.value, suggestion: "" })} />
        <button type="button" data-testid="kept" onClick={() => kept.keep("친 글\n")}>
          {kept.text}
        </button>
      </>
    );
  }

  /** 그 글을 쓰던 화면과, 앱 안의 다른 화면 */
  function Screens() {
    const [isAway, setIsAway] = useState(false);
    return (
      <>
        <button type="button" data-testid="go" onClick={() => setIsAway((away) => !away)} />
        {isAway ? null : <Draft />}
      </>
    );
  }

  async function renderDraft(driver: AuthDriver) {
    mocks.holder.driver = driver;
    await renderUi(
      <AuthProvider>
        <Screens />
      </AuthProvider>,
    );
  }

  async function signInAs(driver: AuthDriver, loginId: string | undefined) {
    await act(async () => driver.update({ user: makeStoredUser({ isExpired: false, loginId }), isAuthenticated: true }));
    await settle();
  }

  const readDraft = () => findTestId<HTMLTextAreaElement>("draft").value;
  const listKept = () => Object.keys(window.sessionStorage).filter((key) => key.startsWith("smde."));

  it("comes back to the one who wrote it after the session ended, and to nobody else", async () => {
    const driver = createAuthDriver(makeStoredUser({ isExpired: false, loginId: "qa.member" }));
    await renderDraft(driver);
    await act(async () => findTestId("draft").focus());
    await changeValue("draft", "쓰던 의견");
    await act(async () => findTestId("kept").click());
    await act(async () => driver.update({ user: null, isAuthenticated: false })); // 세션이 끝났다 — 누가 올지 아직 모른다
    expect(hasTestId("draft")).toBe(false);
    expect(listKept()).toHaveLength(2);

    await signInAs(driver, "qa.member");
    expect([readDraft(), readTestId("kept")]).toEqual(["쓰던 의견", "친 글\n"]);

    await act(async () => driver.update({ user: null, isAuthenticated: false }));
    await signInAs(driver, "prod.member");
    expect([readDraft(), readTestId("kept")]).toEqual(["", ""]);
    expect(listKept()).toEqual([]);
  });

  it("is asked about when the window closes, whatever screen is open — but not on the way to the sign-in", async () => {
    const driver = createAuthDriver(makeStoredUser({ isExpired: false, loginId: "qa.member" }));
    await renderDraft(driver);
    await act(async () => findTestId("draft").focus());
    await changeValue("draft", "쓰던 의견");
    await clickTestId("go");
    expect(isAskedOnClose()).toBe(true);
    await clickTestId("go");
    await changeValue("draft", "");
    expect(isAskedOnClose()).toBe(false);

    await clickTestId("kept"); // 저장하지 못해 남긴 원문
    await clickTestId("go");
    expect(isAskedOnClose()).toBe(true);
    await act(async () => driver.update({ user: null, isAuthenticated: false })); // 로그인하러 Keycloak으로 가는 길 — 탭의 글은 남는다
    expect(isAskedOnClose()).toBe(false);
    await signInAs(driver, "qa.member");
    expect(isAskedOnClose()).toBe(true);
    await act(async () => driver.update({ user: null, isAuthenticated: false }));
    await signInAs(driver, "prod.member");
    expect(isAskedOnClose()).toBe(false);
  });

  it("is asked about for a flowchart that was being drawn too, until it is applied or thrown away", async () => {
    await renderDraft(createAuthDriver(makeStoredUser({ isExpired: false, loginId: "qa.member" })));
    const key = buildKeptFlowKey("qa.member", 8, "en"); // 지금 열지 않은 판의 것
    const origin = { id: null, markdown: null };
    await act(async () => {
      keepFlow(key, { origin, graph: makeGraph([makeBox("n1")]) });
    });
    expect(isAskedOnClose()).toBe(true);
    await act(async () => dropFlow(key, origin));
    expect(isAskedOnClose()).toBe(false);
  });

  it("is asked about in dev mode too, even before the screen it was written on is opened again", async () => {
    mocks.holder.mode = "dev";
    window.sessionStorage.setItem("smde.unsentReview.1.dev.admin.7.ko", "{}");
    await renderUi(
      <AuthProvider>
        <p data-testid="page">page</p>
      </AuthProvider>,
    );
    expect(isAskedOnClose()).toBe(true);
  });

  it("is told apart by the subject when the token carries no login id", async () => {
    window.sessionStorage.setItem("smde.unsentReview.1.u1.7.ko", JSON.stringify({ draft: { turn: 1, kind: "comment", anchor: null, body: "u1의 글", suggestion: "" }, cards: {} }));
    const driver = createAuthDriver(null);
    await renderDraft(driver);
    await signInAs(driver, undefined);
    expect(readDraft()).toBe("u1의 글");
  });

  it("is wiped in dev mode too when another user was picked", async () => {
    mocks.holder.mode = "dev";
    window.localStorage.setItem("smde.devUser", "qa.lead");
    window.sessionStorage.setItem("smde.unsentReview.1.qa.lead.7.en", "{}");
    window.sessionStorage.setItem("smde.unsentReview.1.qa.member.7.ko", "{}");
    window.sessionStorage.setItem("smde.keptText.1.qa.lead.7.en", '["내가 친 글"]');
    window.sessionStorage.setItem("smde.keptText.1.qa.member.7.ko", '["남이 친 글"]');
    window.sessionStorage.setItem("smde.keptText.7.ko", "주인을 모르는 옛 꼴");
    await renderUi(
      <AuthProvider>
        <p data-testid="page">page</p>
      </AuthProvider>,
    );
    expect(listKept().sort()).toEqual(["smde.keptText.1.qa.lead.7.en", "smde.unsentReview.1.qa.lead.7.en"]);
  });
});
