// local-ipc 시험 — 로컬 페이지(서버 주소 · 연결 실패)의 IPC: 보낸 프레임이 앱 페이지일 때만, 주소는 다듬어 저장 뒤 다시 시작(주소가 바뀌면 그 전에 저장된 로그인을 잊음), preload와 채널 글 대조.
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it, vi } from "vitest";

import { LOCAL_PAGE_CHANNELS, registerLocalPageIpc, type LocalPageDeps, type LocalPageInit } from "../src/local-ipc";
import { MESSAGES } from "../src/messages";

const LOCAL_URL = "file:///opt/app/pages/setup.html";
const SERVER_URL = "http://10.0.0.5:8080/documents/1";

interface FakeEvent {
  senderFrame: { url: string } | null;
  returnValue: unknown;
}

type Listener = (event: FakeEvent, ...args: unknown[]) => unknown;

function createFakeIpc() {
  const listeners = new Map<string, Listener>();
  const handlers = new Map<string, Listener>();
  return {
    listeners,
    handlers,
    on(channel: string, listener: Listener) {
      listeners.set(channel, listener);
    },
    handle(channel: string, listener: Listener) {
      handlers.set(channel, listener);
    },
  };
}

function createEvent(url: string | null): FakeEvent {
  return { senderFrame: url === null ? null : { url }, returnValue: undefined };
}

function setUp(overrides: Partial<LocalPageDeps> = {}) {
  const init: LocalPageInit = { lang: "en", messages: MESSAGES.en, server: "http://10.0.0.5:8080" };
  const deps = {
    isLocalPage: (url: string | undefined) => url === LOCAL_URL,
    readInit: () => init,
    saveServer: vi.fn<(origin: string) => void>(),
    forgetSignIn: vi.fn<() => Promise<void>>(async () => {}),
    restart: vi.fn<() => void>(),
    retry: vi.fn<() => void>(),
    openSetup: vi.fn<() => void>(),
    ...overrides,
  };
  const ipc = createFakeIpc();
  registerLocalPageIpc(ipc, deps);
  const call = (map: Map<string, Listener>, channel: string, event: FakeEvent, ...args: unknown[]) => {
    const listener = map.get(channel);
    if (!listener) throw new Error(`no listener for ${channel}`);
    return listener(event, ...args);
  };
  return { ipc, deps, init, call };
}

describe("registerLocalPageIpc", () => {
  it("listens on the four channels", () => {
    const { ipc } = setUp();
    expect([...ipc.listeners.keys(), ...ipc.handlers.keys()].sort()).toEqual(Object.values(LOCAL_PAGE_CHANNELS).sort());
  });

  it("gives the page its language, messages and server, and nothing to other frames", () => {
    const { ipc, init, call } = setUp();
    const local = createEvent(LOCAL_URL);
    call(ipc.listeners, LOCAL_PAGE_CHANNELS.init, local);
    expect(local.returnValue).toEqual(init);
    for (const url of [SERVER_URL, null]) {
      const other = createEvent(url);
      call(ipc.listeners, LOCAL_PAGE_CHANNELS.init, other);
      expect(other.returnValue).toBeNull();
    }
  });

  it("saves a tidied address and restarts", async () => {
    const { ipc, deps, call } = setUp();
    expect(await call(ipc.handlers, LOCAL_PAGE_CHANNELS.saveServer, createEvent(LOCAL_URL), " http://10.0.0.6:8080/ ")).toEqual({ ok: true });
    expect(deps.saveServer).toHaveBeenCalledWith("http://10.0.0.6:8080");
    expect(deps.restart).toHaveBeenCalledTimes(1);
  });

  it("forgets the stored sign-in of the old server before the restart when the address changes", async () => {
    let finishForgetting: () => void = () => {};
    const forgetting = new Promise<void>((resolve) => {
      finishForgetting = resolve;
    });
    const { ipc, deps, call } = setUp({ forgetSignIn: vi.fn(() => forgetting) });
    const saved = call(ipc.handlers, LOCAL_PAGE_CHANNELS.saveServer, createEvent(LOCAL_URL), "http://10.0.0.6:8080");
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(deps.saveServer).toHaveBeenCalledWith("http://10.0.0.6:8080");
    expect(deps.forgetSignIn).toHaveBeenCalledTimes(1);
    expect(deps.restart).not.toHaveBeenCalled(); // the relaunch waits for the revocation and the cleared store
    finishForgetting();
    expect(await saved).toEqual({ ok: true });
    expect(deps.restart).toHaveBeenCalledTimes(1);
  });

  it("keeps the sign-in when the same address is saved again", async () => {
    const { ipc, deps, call } = setUp();
    expect(await call(ipc.handlers, LOCAL_PAGE_CHANNELS.saveServer, createEvent(LOCAL_URL), " http://10.0.0.5:8080/ ")).toEqual({ ok: true });
    expect(deps.forgetSignIn).not.toHaveBeenCalled();
    expect(deps.restart).toHaveBeenCalledTimes(1);
  });

  it("forgets the sign-in when the first address is saved — whatever a store holds then is no server's", async () => {
    const { ipc, deps, call } = setUp({ readInit: () => ({ lang: "en", messages: MESSAGES.en, server: null }) });
    expect(await call(ipc.handlers, LOCAL_PAGE_CHANNELS.saveServer, createEvent(LOCAL_URL), "http://10.0.0.6:8080")).toEqual({ ok: true });
    expect(deps.forgetSignIn).toHaveBeenCalledTimes(1);
  });

  it("still restarts with the saved address when forgetting fails, and says so by class name only", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const { ipc, deps, call } = setUp({ forgetSignIn: vi.fn(async () => Promise.reject(new TypeError("refresh-SECRET"))) });
    expect(await call(ipc.handlers, LOCAL_PAGE_CHANNELS.saveServer, createEvent(LOCAL_URL), "http://10.0.0.6:8080")).toEqual({ ok: true });
    expect(deps.restart).toHaveBeenCalledTimes(1);
    expect(JSON.stringify(warn.mock.calls)).toContain("TypeError");
    expect(JSON.stringify(warn.mock.calls)).not.toContain("SECRET");
    warn.mockRestore();
  });

  it("refuses an address that is not a bare http(s) origin", async () => {
    const { ipc, deps, call } = setUp();
    for (const value of ["http://10.0.0.6:8080/app", "ftp://x", 42, undefined, "http://" + "a".repeat(3000)]) {
      expect(await call(ipc.handlers, LOCAL_PAGE_CHANNELS.saveServer, createEvent(LOCAL_URL), value)).toEqual({ ok: false, reason: "invalid" });
    }
    expect(deps.saveServer).not.toHaveBeenCalled();
    expect(deps.forgetSignIn).not.toHaveBeenCalled();
    expect(deps.restart).not.toHaveBeenCalled();
  });

  it("reports a failed write and does not restart", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const { ipc, deps, call } = setUp({
      saveServer: () => {
        throw new TypeError("disk full");
      },
    });
    expect(await call(ipc.handlers, LOCAL_PAGE_CHANNELS.saveServer, createEvent(LOCAL_URL), "http://10.0.0.6:8080")).toEqual({ ok: false, reason: "write-failed" });
    expect(deps.restart).not.toHaveBeenCalled();
    expect(deps.forgetSignIn).not.toHaveBeenCalled(); // the address did not change
    expect(JSON.stringify(warn.mock.calls)).not.toContain("disk full");
    expect(JSON.stringify(warn.mock.calls)).toContain("TypeError");
    warn.mockRestore();
  });

  it("refuses to save from a frame that is not the app's page", async () => {
    const { ipc, deps, call } = setUp();
    for (const url of [SERVER_URL, null]) {
      await expect(Promise.resolve().then(() => call(ipc.handlers, LOCAL_PAGE_CHANNELS.saveServer, createEvent(url), "http://10.0.0.6:8080"))).rejects.toThrow("untrusted sender");
    }
    expect(deps.saveServer).not.toHaveBeenCalled();
  });

  it("retries and opens the address page only for the app's page", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const { ipc, deps, call } = setUp();
    call(ipc.listeners, LOCAL_PAGE_CHANNELS.retry, createEvent(SERVER_URL));
    call(ipc.listeners, LOCAL_PAGE_CHANNELS.openSetup, createEvent(SERVER_URL));
    expect(deps.retry).not.toHaveBeenCalled();
    expect(deps.openSetup).not.toHaveBeenCalled();
    call(ipc.listeners, LOCAL_PAGE_CHANNELS.retry, createEvent(LOCAL_URL));
    call(ipc.listeners, LOCAL_PAGE_CHANNELS.openSetup, createEvent(LOCAL_URL));
    expect(deps.retry).toHaveBeenCalledTimes(1);
    expect(deps.openSetup).toHaveBeenCalledTimes(1);
    warn.mockRestore();
  });
});

describe("local-preload", () => {
  it("uses exactly the channel strings of local-ipc (the sandboxed preload cannot import it)", () => {
    const preload = readFileSync(join(import.meta.dirname, "..", "src", "local-preload.ts"), "utf8");
    const used = [...preload.matchAll(/"(smde:local:[a-z-]+)"/g)].map((match) => match[1]);
    expect(new Set(used)).toEqual(new Set(Object.values(LOCAL_PAGE_CHANNELS)));
  });

  it("requires nothing but electron", () => {
    const preload = readFileSync(join(import.meta.dirname, "..", "src", "local-preload.ts"), "utf8");
    const imports = [...preload.matchAll(/from\s+"([^"]+)"/g)].map((match) => match[1]);
    expect(imports).toEqual(["electron"]);
    expect(preload).not.toMatch(/require\(/);
  });
});
