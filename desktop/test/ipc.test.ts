// ipc 시험 — 다리 처리기 넷: 서버 페이지가 보낸 것만 받고(Keycloak · 로컬 페이지 · 다른 port · 사라진 프레임은 거절), 키 · 값 꼴과 크기를 본다. preload가 다리를 거는 조건과 채널 글 대조.
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { afterEach, describe, expect, it, vi } from "vitest";

import { AUTH_STORE_LIMITS } from "../src/auth-store";
import { AUTH_STORE_CHANNELS, isServerFrame, registerAuthStoreIpc, type BridgeStore } from "../src/ipc";

const SERVER = "http://10.0.0.6:7777";
const SERVER_PAGE = `${SERVER}/documents/3?lang=ko`;
const UNTRUSTED_PAGES = [
  "http://10.0.0.6:8080/realms/ai-portal/protocol/openid-connect/auth?client_id=x", // the Keycloak login page
  "file:///C:/Users/someone/AppData/Local/Programs/app/resources/app.asar/pages/setup.html",
  "http://10.0.0.6:7778/",
  "https://10.0.0.6:7777/",
  "about:blank",
];

interface FakeFrameEvent {
  readonly senderFrame: { readonly url: string } | null;
}

type Listener = (event: FakeFrameEvent, ...args: unknown[]) => unknown;

function createFakeIpc() {
  const handlers = new Map<string, Listener>();
  return {
    handlers,
    handle(channel: string, listener: Listener) {
      handlers.set(channel, listener);
    },
  };
}

function createMemoryStore() {
  const data = new Map<string, string>();
  const store = {
    data,
    get: vi.fn(async (key: string) => data.get(key) ?? null),
    set: vi.fn(async (key: string, value: string) => {
      data.set(key, value);
    }),
    remove: vi.fn(async (key: string) => {
      const value = data.get(key) ?? null;
      data.delete(key);
      return value;
    }),
    getAllKeys: vi.fn(async () => [...data.keys()]),
  } satisfies BridgeStore & { data: Map<string, string> };
  return store;
}

function setup() {
  const ipc = createFakeIpc();
  const store = createMemoryStore();
  registerAuthStoreIpc(ipc, store, (frameUrl) => isServerFrame(frameUrl, SERVER));
  /** Like ipcMain.handle: a throw in the handler reaches the page as a rejected invoke */
  function invoke(channel: string, event: FakeFrameEvent, ...args: unknown[]): Promise<unknown> {
    const handler = ipc.handlers.get(channel);
    if (handler === undefined) throw new Error(`no handler for ${channel}`);
    return Promise.resolve().then(() => handler(event, ...args));
  }
  const fromPage = (url: string | null): FakeFrameEvent => ({ senderFrame: url === null ? null : { url } });
  return { ipc, store, invoke, fromPage };
}

afterEach(() => {
  vi.restoreAllMocks();
});

describe("registerAuthStoreIpc", () => {
  it("answers on the four channels", () => {
    const { ipc } = setup();
    expect([...ipc.handlers.keys()].sort()).toEqual(Object.values(AUTH_STORE_CHANNELS).sort());
  });

  it("keeps, reads, lists and removes values for the server's page", async () => {
    const { invoke, fromPage } = setup();
    const page = fromPage(SERVER_PAGE);
    expect(await invoke(AUTH_STORE_CHANNELS.set, page, "user:a", "value")).toBeUndefined();
    expect(await invoke(AUTH_STORE_CHANNELS.get, page, "user:a")).toBe("value");
    expect(await invoke(AUTH_STORE_CHANNELS.keys, page)).toEqual(["user:a"]);
    expect(await invoke(AUTH_STORE_CHANNELS.remove, page, "user:a")).toBe("value");
    expect(await invoke(AUTH_STORE_CHANNELS.get, page, "user:a")).toBeNull();
  });

  it("refuses every channel to a frame that is not the server's, and logs only the channel", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const { invoke, fromPage, store } = setup();
    for (const url of [...UNTRUSTED_PAGES, null]) {
      const event = fromPage(url);
      await expect(invoke(AUTH_STORE_CHANNELS.get, event, "user:a")).rejects.toThrow("untrusted sender");
      await expect(invoke(AUTH_STORE_CHANNELS.set, event, "user:a", "v")).rejects.toThrow("untrusted sender");
      await expect(invoke(AUTH_STORE_CHANNELS.remove, event, "user:a")).rejects.toThrow("untrusted sender");
      await expect(invoke(AUTH_STORE_CHANNELS.keys, event)).rejects.toThrow("untrusted sender");
    }
    for (const call of [store.get, store.set, store.remove, store.getAllKeys]) expect(call).not.toHaveBeenCalled();
    expect(warn).toHaveBeenCalledWith("untrusted sender", { channel: AUTH_STORE_CHANNELS.set });
    expect(JSON.stringify(warn.mock.calls)).not.toContain("realms");
  });

  it("refuses a frame that was disposed meanwhile (Electron throws on its url)", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    const { invoke } = setup();
    const disposed: FakeFrameEvent = {
      senderFrame: {
        get url(): string {
          throw new Error("Render frame was disposed before WebFrameMain could be accessed");
        },
      },
    };
    await expect(invoke(AUTH_STORE_CHANNELS.get, disposed, "user:a")).rejects.toThrow("untrusted sender");
  });

  it("refuses keys and values of the wrong shape or size before the store sees them", async () => {
    const { invoke, fromPage, store } = setup();
    const page = fromPage(SERVER_PAGE);
    const badKeys: unknown[] = [5, null, undefined, "", "k".repeat(AUTH_STORE_LIMITS.keyLength + 1), ["user:a"], { key: "user:a" }];
    for (const key of badKeys) {
      await expect(invoke(AUTH_STORE_CHANNELS.get, page, key)).rejects.toThrow(TypeError);
      await expect(invoke(AUTH_STORE_CHANNELS.set, page, key, "v")).rejects.toThrow(TypeError);
      await expect(invoke(AUTH_STORE_CHANNELS.remove, page, key)).rejects.toThrow(TypeError);
    }
    const badValues: unknown[] = [5, null, undefined, { a: 1 }, "가".repeat(Math.floor(AUTH_STORE_LIMITS.valueBytes / 3) + 1)];
    for (const value of badValues) await expect(invoke(AUTH_STORE_CHANNELS.set, page, "user:a", value)).rejects.toThrow(TypeError);
    for (const call of [store.get, store.set, store.remove]) expect(call).not.toHaveBeenCalled();
    await invoke(AUTH_STORE_CHANNELS.set, page, "k".repeat(AUTH_STORE_LIMITS.keyLength), "v".repeat(AUTH_STORE_LIMITS.valueBytes));
    expect(store.set).toHaveBeenCalledTimes(1);
  });
});

describe("isServerFrame", () => {
  it("trusts any page of the server origin", () => {
    expect(isServerFrame(SERVER_PAGE, SERVER)).toBe(true);
    expect(isServerFrame(`${SERVER}/`, SERVER)).toBe(true);
    expect(isServerFrame("http://10.0.0.6:80/", "http://10.0.0.6")).toBe(true); // the default port is not written in an origin
  });

  it("does not trust another origin, a local page, a missing frame or no server", () => {
    for (const url of UNTRUSTED_PAGES) expect(isServerFrame(url, SERVER), url).toBe(false);
    expect(isServerFrame(undefined, SERVER)).toBe(false);
    expect(isServerFrame("", SERVER)).toBe(false);
    expect(isServerFrame("not a url", SERVER)).toBe(false);
    expect(isServerFrame(SERVER_PAGE, "")).toBe(false);
  });
});

describe("preload", () => {
  const preloadPath = join(import.meta.dirname, "..", "src", "preload.ts");
  const ARG = `--smde-server-origin=${SERVER}`;
  let savedArgv: string[] = [];

  async function loadPreload(origin: string, argv: string[]) {
    vi.resetModules();
    const exposeInMainWorld = vi.fn();
    const invoke = vi.fn(async () => null);
    vi.doMock("electron", () => ({ contextBridge: { exposeInMainWorld }, ipcRenderer: { invoke } }));
    vi.stubGlobal("location", { origin });
    savedArgv = process.argv;
    process.argv = ["electron-renderer", ...argv];
    await import("../src/preload");
    return { exposeInMainWorld, invoke };
  }

  afterEach(() => {
    if (savedArgv.length > 0) process.argv = savedArgv;
    savedArgv = [];
    vi.doUnmock("electron");
    vi.unstubAllGlobals();
  });

  it("writes the same channel strings as ipc.ts — a sandboxed preload cannot import it", () => {
    const text = readFileSync(preloadPath, "utf8");
    const written = new Set([...text.matchAll(/"(smde:auth-store:[a-z-]+)"/g)].map((match) => match[1]));
    expect([...written].sort()).toEqual(Object.values(AUTH_STORE_CHANNELS).sort());
  });

  it("requires nothing but electron", () => {
    const text = readFileSync(preloadPath, "utf8");
    const imported = [...text.matchAll(/from "([^"]+)"/g)].map((match) => match[1]);
    expect(imported).toEqual(["electron"]);
    expect(text).not.toMatch(/require\(/);
  });

  it("exposes the bridge to the server's own page, sending each call on its channel as given", async () => {
    const { exposeInMainWorld, invoke } = await loadPreload(SERVER, [ARG]);
    expect(exposeInMainWorld).toHaveBeenCalledTimes(1);
    const [name, bridge] = exposeInMainWorld.mock.calls[0] ?? [];
    expect(name).toBe("smdeDesktop");
    expect(bridge.version).toBe(1);
    await bridge.authStore.get("user:a");
    await bridge.authStore.set("user:a", "v");
    await bridge.authStore.remove("user:a");
    await bridge.authStore.getAllKeys();
    expect(invoke.mock.calls).toEqual([
      [AUTH_STORE_CHANNELS.get, "user:a"],
      [AUTH_STORE_CHANNELS.set, "user:a", "v"],
      [AUTH_STORE_CHANNELS.remove, "user:a"],
      [AUTH_STORE_CHANNELS.keys],
    ]);
  });

  it("exposes nothing to Keycloak, a local page, another port, or without the origin argument", async () => {
    const cases: Array<[string, string[]]> = [
      ["http://10.0.0.6:8080", [ARG]],
      ["null", [ARG]], // file: pages
      ["http://10.0.0.6:7778", [ARG]],
      [SERVER, []],
      [SERVER, ["--smde-server-origin="]],
      ["null", ["--smde-server-origin=null"]],
    ];
    for (const [origin, argv] of cases) {
      const { exposeInMainWorld } = await loadPreload(origin, argv);
      expect(exposeInMainWorld, `${origin} ${argv.join(" ")}`).not.toHaveBeenCalled();
      process.argv = savedArgv;
    }
  });
});
