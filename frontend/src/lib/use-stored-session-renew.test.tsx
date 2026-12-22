// use-stored-session-renew 시험 — 만료된 저장 사용자에 refresh 토큰이 있으면 조용한 갱신을 한 번(그동안 true), 성공하면 끝, 실패하면 저장된 사용자를 한 번 지우고 false, 실패한 토큰은 다시 쓰지 않는다.
import { act, StrictMode, useSyncExternalStore } from "react";
import { describe, expect, it, vi } from "vitest";

import { createAuthDriver, makeStoredUser, type AuthDriver } from "@/test-utils/auth-driver";
import { installDomHarness, readTestId, renderUi, settle } from "@/test-utils/dom-harness";

import { useStoredSessionRenew } from "./use-stored-session-renew";

installDomHarness();


function Probe({ driver }: { driver: AuthDriver }) {
  const auth = useSyncExternalStore(driver.subscribe, driver.read);
  const isRenewing = useStoredSessionRenew(auth);
  return <p data-testid="renewing">{String(isRenewing)}</p>;
}

async function drive(work: () => void | Promise<unknown>): Promise<void> {
  await act(async () => {
    await work();
  });
  await settle();
}

describe("useStoredSessionRenew", () => {
  it("renews an expired stored user with a refresh token once, and says so until it is done", async () => {
    const driver = createAuthDriver(makeStoredUser({ refreshToken: "refresh-1", isExpired: true }));
    await renderUi(
      <StrictMode>
        <Probe driver={driver} />
      </StrictMode>,
    );
    expect(driver.signinSilent).toHaveBeenCalledTimes(1);
    expect(readTestId("renewing")).toBe("true");

    await drive(() => driver.renewal.resolve(makeStoredUser({ refreshToken: "refresh-2", isExpired: false })));
    expect(readTestId("renewing")).toBe("false");
    await drive(() => driver.update({}));
    expect(driver.signinSilent).toHaveBeenCalledTimes(1);
    expect(driver.removeUser).not.toHaveBeenCalled();
  });

  it("says so already while the stored user is still loading, and renews once it is settled", async () => {
    const driver = createAuthDriver(makeStoredUser({ refreshToken: "refresh-1", isExpired: true }), { isLoading: true });
    await renderUi(<Probe driver={driver} />);
    expect(driver.signinSilent).not.toHaveBeenCalled();
    expect(readTestId("renewing")).toBe("true");
    await drive(() => driver.update({ isLoading: false }));
    expect(driver.signinSilent).toHaveBeenCalledTimes(1);
  });

  it("removes the stored user once and stops saying so when the renewal fails", async () => {
    const driver = createAuthDriver(makeStoredUser({ refreshToken: "refresh-1", isExpired: true }));
    await renderUi(<Probe driver={driver} />);
    await drive(() => driver.renewal.resolve(null));
    expect(driver.removeUser).toHaveBeenCalledTimes(1);
    expect(readTestId("renewing")).toBe("false");
    expect(driver.signinSilent).toHaveBeenCalledTimes(1);
  });

  it("never tries a refresh token that failed again", async () => {
    const stored = makeStoredUser({ refreshToken: "refresh-1", isExpired: true });
    const driver = createAuthDriver(stored);
    await renderUi(<Probe driver={driver} />);
    await drive(() => driver.renewal.resolve(null));
    await drive(() => driver.update({ user: makeStoredUser({ refreshToken: "refresh-1", isExpired: true }), isAuthenticated: false }));
    expect(driver.signinSilent).toHaveBeenCalledTimes(1);
    expect(readTestId("renewing")).toBe("false");
  });

  it("treats a renewal that throws as failed and logs only the error class", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const driver = createAuthDriver(makeStoredUser({ refreshToken: "refresh-SECRET", isExpired: true }));
    driver.signinSilent.mockImplementationOnce(async () => {
      throw new TypeError("refresh-SECRET was refused");
    });
    await renderUi(<Probe driver={driver} />);
    await settle();
    expect(driver.removeUser).toHaveBeenCalledTimes(1);
    expect(readTestId("renewing")).toBe("false");
    expect(JSON.stringify(warn.mock.calls)).toContain("TypeError");
    expect(JSON.stringify(warn.mock.calls)).not.toContain("SECRET");
  });

  it("leaves alone a user without a refresh token, a signed-in user, a running sign-in and no user", async () => {
    const drivers = [
      createAuthDriver(makeStoredUser({ isExpired: true })),
      createAuthDriver(makeStoredUser({ refreshToken: "", isExpired: true })),
      createAuthDriver(makeStoredUser({ refreshToken: "refresh-1", isExpired: false })),
      createAuthDriver(makeStoredUser({ refreshToken: "refresh-1", isExpired: true }), { activeNavigator: "signinRedirect" }),
      createAuthDriver(null),
    ];
    for (const driver of drivers) {
      await renderUi(<Probe driver={driver} />);
      expect(driver.signinSilent).not.toHaveBeenCalled();
    }
  });
});
