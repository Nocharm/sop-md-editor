// updater 시험 — 서명 확인(맞음 · 한 바이트 바뀜 · 다른 키 · 깨진 글), 서명 주소, 시작 조건(키 없으면 시작 안 함), 받은 설치 파일은 서명이 맞을 때만 설치 준비.
import { generateKeyPairSync, sign } from "node:crypto";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { buildSignatureUrl, pickInstallerUrl, startUpdater, verifyInstallerSignature, type DownloadedUpdate, type UpdaterDeps, type UpdaterPort } from "../src/updater";

function makeKeys(): { publicPem: string; privateKey: ReturnType<typeof generateKeyPairSync>["privateKey"] } {
  const { publicKey, privateKey } = generateKeyPairSync("ed25519");
  return { publicPem: publicKey.export({ type: "spki", format: "pem" }).toString(), privateKey };
}

const INSTALLER = Buffer.from("installer bytes");

describe("verifyInstallerSignature", () => {
  const keys = makeKeys();
  const signature = sign(null, INSTALLER, keys.privateKey).toString("base64");

  it("accepts the signature of the same bytes", () => {
    expect(verifyInstallerSignature(INSTALLER, signature, keys.publicPem)).toBe(true);
    expect(verifyInstallerSignature(INSTALLER, `${signature}\n`, keys.publicPem)).toBe(true);
  });

  it("rejects a changed byte, another key, a broken signature and a broken key without throwing", () => {
    const changed = Buffer.from(INSTALLER);
    changed[0] = (changed[0] ?? 0) ^ 1;
    expect(verifyInstallerSignature(changed, signature, keys.publicPem)).toBe(false);
    expect(verifyInstallerSignature(INSTALLER, signature, makeKeys().publicPem)).toBe(false);
    expect(verifyInstallerSignature(INSTALLER, "%%% not base64 %%%", keys.publicPem)).toBe(false);
    expect(verifyInstallerSignature(INSTALLER, "", keys.publicPem)).toBe(false);
    expect(verifyInstallerSignature(INSTALLER, signature, "not a key")).toBe(false);
  });

  it("rejects a key of another type", () => {
    const { publicKey, privateKey } = generateKeyPairSync("ec", { namedCurve: "P-256" });
    const ecSignature = sign("sha256", INSTALLER, privateKey).toString("base64");
    expect(verifyInstallerSignature(INSTALLER, ecSignature, publicKey.export({ type: "spki", format: "pem" }).toString())).toBe(false);
  });
});

describe("buildSignatureUrl", () => {
  it("puts .sig after the installer address, relative to the feed", () => {
    expect(buildSignatureUrl("http://10.0.0.5:8080/desktop/", "setup-0.2.0.exe")).toBe("http://10.0.0.5:8080/desktop/setup-0.2.0.exe.sig");
    expect(buildSignatureUrl("http://10.0.0.5:8080/desktop/", "http://10.0.0.5:8080/desktop/a%20b.exe?x=1#h")).toBe("http://10.0.0.5:8080/desktop/a%20b.exe.sig");
  });

  it("refuses an installer on another origin", () => {
    expect(() => buildSignatureUrl("http://10.0.0.5:8080/desktop/", "http://10.0.0.9:8080/desktop/x.exe")).toThrow();
    expect(() => buildSignatureUrl("http://10.0.0.5:8080/desktop/", "https://10.0.0.5:8080/desktop/x.exe")).toThrow();
  });
});

describe("pickInstallerUrl", () => {
  it("takes the .exe entry, else the legacy path, else nothing", () => {
    expect(pickInstallerUrl({ files: [{ url: "x.blockmap" }, { url: "x.exe" }], path: "old.exe" })).toBe("x.exe");
    expect(pickInstallerUrl({ files: [], path: "old.exe" })).toBe("old.exe");
    expect(pickInstallerUrl({ files: [], path: undefined })).toBeNull();
  });
});

interface Harness {
  deps: UpdaterDeps;
  port: UpdaterPort & { autoInstall: boolean; feed: string | null; downloaded: (update: DownloadedUpdate) => void; checks: number; installs: number; isAvailable: boolean };
  ready: boolean[];
  warnings: string[];
  removed: string[];
}

function makeHarness(overrides: { signatureText?: string; fileBytes?: Buffer; settings?: UpdaterDeps["settings"]; isPackaged?: boolean; platform?: string; signatureStatus?: number }, publicPem: string): Harness {
  const ready: boolean[] = [];
  const warnings: string[] = [];
  const removed: string[] = [];
  const port = {
    autoInstall: false,
    feed: null as string | null,
    checks: 0,
    installs: 0,
    isAvailable: true,
    downloaded: (_update: DownloadedUpdate): void => undefined,
    setFeedUrl(url: string): void {
      port.feed = url;
    },
    setAutoInstallOnQuit(isEnabled: boolean): void {
      port.autoInstall = isEnabled;
    },
    onDownloaded(listener: (update: DownloadedUpdate) => void): void {
      port.downloaded = listener;
    },
    onError(): void {},
    async check(): Promise<boolean> {
      port.checks += 1;
      return port.isAvailable;
    },
    quitAndInstall(): void {
      port.installs += 1;
    },
  };
  const deps: UpdaterDeps = {
    isPackaged: overrides.isPackaged ?? true,
    platform: overrides.platform ?? "win32",
    settings: overrides.settings ?? { updatePublicKey: publicPem, updateUrl: "http://10.0.0.5:8080/desktop" },
    createPort: () => port,
    fetchFn: async (url) => {
      expect(url).toBe("http://10.0.0.5:8080/desktop/setup-0.2.0.exe.sig");
      return { ok: (overrides.signatureStatus ?? 200) < 400, status: overrides.signatureStatus ?? 200, text: async () => overrides.signatureText ?? "" };
    },
    readFile: async () => overrides.fileBytes ?? INSTALLER,
    removeFile: async (file) => {
      removed.push(file);
    },
    onReadyChange: (isReady) => ready.push(isReady),
    log: { info: () => undefined, warn: (message) => warnings.push(message) },
  };
  return { deps, port, ready, warnings, removed };
}

const DOWNLOADED: DownloadedUpdate = { file: "C:/cache/setup-0.2.0.exe", files: [{ url: "setup-0.2.0.exe" }], path: "setup-0.2.0.exe" };

describe("startUpdater", () => {
  const keys = makeKeys();
  const goodSignature = sign(null, INSTALLER, keys.privateKey).toString("base64");

  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("does not start without a public key, a feed, a package or Windows — and never builds the port", () => {
    const cases = [
      { settings: { updatePublicKey: null, updateUrl: "http://10.0.0.5:8080/desktop/" } },
      { settings: { updatePublicKey: keys.publicPem, updateUrl: null } },
      { settings: { updatePublicKey: "garbage", updateUrl: "http://10.0.0.5:8080/desktop/" } },
      { settings: { updatePublicKey: keys.publicPem, updateUrl: "ftp://10.0.0.5/desktop/" } },
      { isPackaged: false },
      { platform: "darwin" },
    ];
    for (const overrides of cases) {
      const harness = makeHarness(overrides, keys.publicPem);
      const createPort = vi.fn(harness.deps.createPort);
      expect(startUpdater({ ...harness.deps, createPort })).toBeNull();
      expect(createPort).not.toHaveBeenCalled();
    }
  });

  it("sets the feed with a trailing slash, keeps install-on-quit off, and checks after 30 seconds then every 6 hours", async () => {
    const harness = makeHarness({}, keys.publicPem);
    const handle = startUpdater(harness.deps);
    expect(handle).not.toBeNull();
    expect(harness.port.feed).toBe("http://10.0.0.5:8080/desktop/");
    expect(harness.port.autoInstall).toBe(false);
    await vi.advanceTimersByTimeAsync(29_000);
    expect(harness.port.checks).toBe(0);
    await vi.advanceTimersByTimeAsync(2_000);
    expect(harness.port.checks).toBe(1);
    await vi.advanceTimersByTimeAsync(6 * 60 * 60 * 1000);
    expect(harness.port.checks).toBe(2);
    handle?.stop();
    await vi.advanceTimersByTimeAsync(7 * 60 * 60 * 1000);
    expect(harness.port.checks).toBe(2);
  });

  it("makes the update installable only after the signature matches", async () => {
    const harness = makeHarness({ signatureText: goodSignature }, keys.publicPem);
    const handle = startUpdater(harness.deps);
    harness.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(0);
    expect(harness.port.autoInstall).toBe(true);
    expect(handle?.isReady()).toBe(true);
    expect(harness.ready).toEqual([true]);
    handle?.quitAndInstall();
    expect(harness.port.installs).toBe(1);
    expect(await handle?.checkNow()).toBe("ready");
    handle?.stop();
  });

  it("does not install a file whose signature is wrong, missing or for other bytes, and removes it", async () => {
    const wrongSignature = sign(null, Buffer.from("something else"), keys.privateKey).toString("base64");
    const cases = [{ signatureText: wrongSignature }, { signatureText: "" }, { signatureText: goodSignature, signatureStatus: 404 }, { signatureText: "x".repeat(5000) }, { signatureText: goodSignature, fileBytes: Buffer.from("swapped") }];
    for (const overrides of cases) {
      const harness = makeHarness(overrides, keys.publicPem);
      const handle = startUpdater(harness.deps);
      harness.port.downloaded(DOWNLOADED);
      await vi.advanceTimersByTimeAsync(0);
      expect(harness.port.autoInstall).toBe(false);
      expect(handle?.isReady()).toBe(false);
      expect(harness.warnings).toContain("update rejected");
      expect(harness.removed).toEqual([DOWNLOADED.file]);
      handle?.quitAndInstall();
      expect(harness.port.installs).toBe(0);
      handle?.stop();
    }
  });

  it("withdraws a ready update when a newer download is not signed", async () => {
    const harness = makeHarness({ signatureText: goodSignature }, keys.publicPem);
    const handle = startUpdater(harness.deps);
    harness.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(0);
    expect(handle?.isReady()).toBe(true);
    harness.deps.readFile = async () => Buffer.from("swapped");
    harness.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(0);
    expect(handle?.isReady()).toBe(false);
    expect(harness.port.autoInstall).toBe(false);
    handle?.stop();
  });

  it("reports the manual check outcome", async () => {
    const harness = makeHarness({}, keys.publicPem);
    const handle = startUpdater(harness.deps);
    expect(await handle?.checkNow()).toBe("available");
    harness.port.isAvailable = false;
    expect(await handle?.checkNow()).toBe("up-to-date");
    harness.port.check = async () => {
      throw new Error("offline");
    };
    expect(await handle?.checkNow()).toBe("failed");
    handle?.stop();
  });
});
