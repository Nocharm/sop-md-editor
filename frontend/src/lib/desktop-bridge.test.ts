// desktop-bridge 시험 — 윈도우 앱 다리(window.smdeDesktop)는 모양이 맞을 때만 읽고, 아니면 없는 것(null)으로 본다.
import { afterEach, describe, expect, it, vi } from "vitest";

import { readDesktopBridge } from "./desktop-bridge";

function createAuthStore() {
  return {
    get: vi.fn(async () => null),
    set: vi.fn(async () => {}),
    remove: vi.fn(async () => null),
    getAllKeys: vi.fn(async () => []),
  };
}

afterEach(() => {
  Reflect.deleteProperty(window, "smdeDesktop");
});

describe("readDesktopBridge", () => {
  it("reads a bridge of the right shape", () => {
    const authStore = createAuthStore();
    const bridge = readDesktopBridge({ smdeDesktop: { version: 1, authStore } });
    expect(bridge?.version).toBe(1);
    expect(bridge?.authStore).toBe(authStore);
  });

  it("is null for anything else", () => {
    const authStore = createAuthStore();
    const withoutKeys = { get: authStore.get, set: authStore.set, remove: authStore.remove };
    const sources: unknown[] = [
      undefined,
      null,
      "window",
      {},
      { smdeDesktop: null },
      { smdeDesktop: "bridge" },
      { smdeDesktop: { authStore } },
      { smdeDesktop: { version: "1", authStore } },
      { smdeDesktop: { version: 1 } },
      { smdeDesktop: { version: 1, authStore: null } },
      { smdeDesktop: { version: 1, authStore: withoutKeys } },
      { smdeDesktop: { version: 1, authStore: { ...authStore, set: "set" } } },
    ];
    for (const source of sources) expect(readDesktopBridge(source), JSON.stringify(source)).toBeNull();
  });

  it("reads the window by default — a browser has no bridge", () => {
    expect(readDesktopBridge()).toBeNull();
    const authStore = createAuthStore();
    Reflect.set(window, "smdeDesktop", { version: 1, authStore });
    expect(readDesktopBridge()?.authStore).toBe(authStore);
  });
});
