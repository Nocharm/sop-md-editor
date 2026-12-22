// updater 시험 — 서명 매니페스트 확인(맞음 · 한 바이트 · 다른 이름 · 다른 판 · 다른 키 · ML-DSA-87 아닌 키 · 깨진 글), 판 비교, 서명 주소, 시작 조건(키 · 판 꼴이 없으면 시작 안 함), 받은 설치 파일은 매니페스트가 이 파일 이름 · 알린 판 · 해시와 맞고 지금보다 새 판일 때만 설치 준비 — release-sign.mjs가 서명한 옛 판을 새 판으로 내밀어도 거절.
import { createHash, generateKeyPairSync, sign, type KeyObject } from "node:crypto";
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { createReleaseKeys } from "../scripts/release-keygen.mjs";
import { signInstaller } from "../scripts/release-sign.mjs";
import { buildSignatureUrl, isNewerVersion, pickInstallerUrl, SIGNATURE_MAX_BYTES, startUpdater, verifyUpdateSignature, type DownloadedUpdate, type UpdaterDeps, type UpdaterPort } from "../src/updater";

function makeKeys(): { publicPem: string; privateKey: KeyObject } {
  const { publicKey, privateKey } = generateKeyPairSync("ml-dsa-87");
  return { publicPem: publicKey.export({ type: "spki", format: "pem" }).toString(), privateKey };
}

/** The algorithm the app used before 2026-12-22 — its keys must not be taken any more (W10) */
const ED25519 = generateKeyPairSync("ed25519");
const ED25519_PUBLIC_PEM = ED25519.publicKey.export({ type: "spki", format: "pem" }).toString();

const INSTALLER = Buffer.from("installer bytes");
const INSTALLER_NAME = "sop-md-editor-setup-0.2.0.exe";

function hashBase64(data: Buffer): string {
  return createHash("sha512").update(data).digest("base64");
}

/** The .sig form release-sign.mjs writes, built here by hand so a test can also sign payloads the script never would */
function makeSignatureText(privateKey: KeyObject, payload: unknown): string {
  const bytes = Buffer.from(typeof payload === "string" ? payload : JSON.stringify(payload));
  return JSON.stringify({ payload: bytes.toString("base64"), signature: sign(null, bytes, privateKey).toString("base64") });
}

function makeManifestSignature(privateKey: KeyObject, fields: { file: string; version: string; data: Buffer }): string {
  return makeSignatureText(privateKey, { format: 1, file: fields.file, version: fields.version, sha512: hashBase64(fields.data) });
}

describe("verifyUpdateSignature", () => {
  const keys = makeKeys();
  const installer = { fileName: INSTALLER_NAME, version: "0.2.0", data: INSTALLER };
  const signature = makeManifestSignature(keys.privateKey, { file: INSTALLER_NAME, version: "0.2.0", data: INSTALLER });

  it("accepts our signature over a manifest that names this file, this version and this hash", () => {
    expect(verifyUpdateSignature(signature, installer, keys.publicPem)).toEqual({ isValid: true, manifest: { format: 1, file: INSTALLER_NAME, version: "0.2.0", sha512: hashBase64(INSTALLER) } });
    expect(verifyUpdateSignature(`${signature}\n`, installer, keys.publicPem).isValid).toBe(true);
  });

  it("binds the signature to the bytes, the file name and the version — any of them changed is refused", () => {
    const changed = Buffer.from(INSTALLER);
    changed[0] = (changed[0] ?? 0) ^ 1;
    expect(verifyUpdateSignature(signature, { ...installer, data: changed }, keys.publicPem)).toEqual({ isValid: false, reason: "hash" });
    expect(verifyUpdateSignature(signature, { ...installer, fileName: "sop-md-editor-setup-0.3.0.exe" }, keys.publicPem)).toEqual({ isValid: false, reason: "name" });
    expect(verifyUpdateSignature(signature, { ...installer, version: "0.3.0" }, keys.publicPem)).toEqual({ isValid: false, reason: "version" });
  });

  it("refuses another key, a key of another type, a changed payload and broken text without throwing", () => {
    expect(verifyUpdateSignature(signature, installer, makeKeys().publicPem)).toEqual({ isValid: false, reason: "signature" });
    const ec = generateKeyPairSync("ec", { namedCurve: "P-256" });
    expect(verifyUpdateSignature(signature, installer, ec.publicKey.export({ type: "spki", format: "pem" }).toString())).toEqual({ isValid: false, reason: "signature" });
    const envelope = JSON.parse(signature) as { payload: string; signature: string };
    const otherPayload = Buffer.from(JSON.stringify({ format: 1, file: INSTALLER_NAME, version: "9.9.9", sha512: hashBase64(INSTALLER) })).toString("base64");
    expect(verifyUpdateSignature(JSON.stringify({ ...envelope, payload: otherPayload }), installer, keys.publicPem)).toEqual({ isValid: false, reason: "signature" });
    const rawOverBytes = sign(null, INSTALLER, keys.privateKey).toString("base64"); // the old .sig form: a signature over the installer bytes alone
    for (const text of [rawOverBytes, "", "%%% not json %%%", "null", "[]", JSON.stringify({ payload: 1, signature: envelope.signature }), JSON.stringify({ payload: envelope.payload })]) {
      expect(verifyUpdateSignature(text, installer, keys.publicPem)).toEqual({ isValid: false, reason: "signature" });
    }
    expect(verifyUpdateSignature(signature, installer, "not a key")).toEqual({ isValid: false, reason: "signature" });
  });

  it("takes only an ML-DSA-87 key: an Ed25519 key and its signature are refused (W10, 2026-12-22)", () => {
    const edSignature = makeManifestSignature(ED25519.privateKey, { file: INSTALLER_NAME, version: "0.2.0", data: INSTALLER });
    expect(verifyUpdateSignature(edSignature, installer, ED25519_PUBLIC_PEM)).toEqual({ isValid: false, reason: "signature" });
    expect(verifyUpdateSignature(signature, installer, keys.publicPem).isValid).toBe(true);
    expect(Buffer.from((JSON.parse(signature) as { signature: string }).signature, "base64")).toHaveLength(4627); // an ML-DSA-87 signature
    expect(Buffer.byteLength(signature)).toBeLessThan(SIGNATURE_MAX_BYTES);
  });

  it("refuses a signed payload that is not a format-1 manifest", () => {
    const sha512 = hashBase64(INSTALLER);
    for (const payload of ["not json", "[]", { format: 2, file: INSTALLER_NAME, version: "0.2.0", sha512 }, { format: "1", file: INSTALLER_NAME, version: "0.2.0", sha512 }, { format: 1, file: INSTALLER_NAME, version: "0.2.0" }, { format: 1, file: INSTALLER_NAME, version: 2, sha512 }]) {
      expect(verifyUpdateSignature(makeSignatureText(keys.privateKey, payload), installer, keys.publicPem)).toEqual({ isValid: false, reason: "manifest" });
    }
  });
});

describe("isNewerVersion", () => {
  it("compares x.y.z part by part as numbers", () => {
    expect(isNewerVersion("0.2.0", "0.1.0")).toBe(true);
    expect(isNewerVersion("0.10.0", "0.9.9")).toBe(true);
    expect(isNewerVersion("1.0.0", "0.99.99")).toBe(true);
    expect(isNewerVersion("0.1.1", "0.1.0")).toBe(true);
    expect(isNewerVersion("0.1.0", "0.1.0")).toBe(false);
    expect(isNewerVersion("0.0.9", "0.1.0")).toBe(false);
    expect(isNewerVersion("0.9.10", "0.10.0")).toBe(false);
  });

  it("is false for anything that is not a plain x.y.z, on either side", () => {
    for (const version of ["0.2", "0.2.0-beta.1", "v0.2.0", "01.2.0", " 0.2.0", "0.2.0 ", "0.2.0.1", "", "1e3.0.0", "9999999999.0.0"]) {
      expect(isNewerVersion(version, "0.1.0")).toBe(false);
    }
    expect(isNewerVersion("0.2.0", "0.1.0-beta.1")).toBe(false);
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
  port: UpdaterPort & { autoInstall: boolean; feed: string | null; available: () => void; downloaded: (update: DownloadedUpdate) => void; failed: (error: unknown) => void; checks: number; installs: number; runAfters: boolean[]; isAvailable: boolean };
  ready: boolean[];
  warnings: string[];
  /** The step of each "update rejected" warning */
  rejections: string[];
  removed: string[];
  fetchInits: Array<Parameters<UpdaterDeps["fetchFn"]>[1]>;
  /** How many times the updater quit the app itself */
  quitCount(): number;
}

interface HarnessOverrides {
  signatureText?: string;
  fileBytes?: Buffer;
  settings?: UpdaterDeps["settings"];
  isPackaged?: boolean;
  platform?: string;
  signatureStatus?: number;
  currentVersion?: string;
  signatureUrl?: string;
  /** The whole reply instead of signatureText · signatureStatus */
  signatureResponse?: () => Response;
  leavePage?: UpdaterDeps["leavePage"];
}

const FEED_SIGNATURE_URL = `http://10.0.0.5:8080/desktop/${INSTALLER_NAME}.sig`;

function makeHarness(overrides: HarnessOverrides, publicPem: string): Harness {
  const ready: boolean[] = [];
  const warnings: string[] = [];
  const rejections: string[] = [];
  const removed: string[] = [];
  const fetchInits: Harness["fetchInits"] = [];
  let quits = 0;
  const port = {
    autoInstall: false,
    feed: null as string | null,
    checks: 0,
    installs: 0,
    runAfters: [] as boolean[],
    isAvailable: true,
    available: (): void => undefined,
    downloaded: (_update: DownloadedUpdate): void => undefined,
    failed: (_error: unknown): void => undefined,
    setFeedUrl(url: string): void {
      port.feed = url;
    },
    // Not part of UpdaterPort any more — kept as a trip wire: nothing may turn electron-updater's install-on-quit on
    setAutoInstallOnQuit(isEnabled: boolean): void {
      port.autoInstall = isEnabled;
    },
    onAvailable(listener: () => void): void {
      port.available = listener;
    },
    onDownloaded(listener: (update: DownloadedUpdate) => void): void {
      port.downloaded = listener;
    },
    onError(listener: (error: unknown) => void): void {
      port.failed = listener;
    },
    async check(): Promise<boolean> {
      port.checks += 1;
      return port.isAvailable;
    },
    quitAndInstall(runAfter: boolean): void {
      port.installs += 1;
      port.runAfters.push(runAfter);
    },
  };
  const deps: UpdaterDeps = {
    isPackaged: overrides.isPackaged ?? true,
    platform: overrides.platform ?? "win32",
    currentVersion: overrides.currentVersion ?? "0.1.0",
    settings: overrides.settings ?? { updatePublicKey: publicPem, updateUrl: "http://10.0.0.5:8080/desktop" },
    createPort: () => port,
    fetchFn: async (url, init) => {
      expect(url).toBe(overrides.signatureUrl ?? FEED_SIGNATURE_URL);
      fetchInits.push(init);
      return overrides.signatureResponse?.() ?? new Response(overrides.signatureText ?? "", { status: overrides.signatureStatus ?? 200 });
    },
    readFile: async () => overrides.fileBytes ?? INSTALLER,
    removeFile: async (file) => {
      removed.push(file);
    },
    onReadyChange: (isReady) => ready.push(isReady),
    quitApp: () => {
      quits += 1;
    },
    leavePage: overrides.leavePage ?? (async () => true),
    log: {
      info: () => undefined,
      warn: (message, fields) => {
        warnings.push(message);
        if (message === "update rejected") rejections.push(String(fields?.step));
      },
    },
  };
  return { deps, port, ready, warnings, rejections, removed, fetchInits, quitCount: () => quits };
}

/** A file read that waits until the test lets it finish */
function makePendingRead(data: Buffer): { readFile: UpdaterDeps["readFile"]; finish: () => void } {
  let finish = (): void => undefined;
  const readFile = (): Promise<Buffer> =>
    new Promise((resolve) => {
      finish = () => resolve(data);
    });
  return { readFile, finish: () => finish() };
}

/** A reply body that counts the pieces read from it and whether it was cancelled — highWaterMark 0, so nothing is read before someone asks */
function makeCountingBody(pieces: number, pieceSize: number): { body: ReadableStream<Uint8Array>; pulled: () => number; isCancelled: () => boolean } {
  let pulled = 0;
  let isCancelled = false;
  const body = new ReadableStream<Uint8Array>(
    {
      pull(controller) {
        if (pulled === pieces) {
          controller.close();
          return;
        }
        pulled += 1;
        controller.enqueue(new Uint8Array(pieceSize).fill(0x78));
      },
      cancel() {
        isCancelled = true;
      },
    },
    { highWaterMark: 0 },
  );
  return { body, pulled: () => pulled, isCancelled: () => isCancelled };
}

function makePiecedBody(bytes: Buffer, pieceSize: number): ReadableStream<Uint8Array> {
  let offset = 0;
  return new ReadableStream<Uint8Array>(
    {
      pull(controller) {
        if (offset >= bytes.length) {
          controller.close();
          return;
        }
        controller.enqueue(new Uint8Array(bytes.subarray(offset, offset + pieceSize)));
        offset += pieceSize;
      },
    },
    { highWaterMark: 0 },
  );
}

/** What electron-updater reports: the file in its cache folder (named after the address in latest.yml) and the version latest.yml announced */
function makeDownloaded(fileName: string, version: string, url = fileName): DownloadedUpdate {
  return { file: `C:\\Users\\a\\AppData\\Local\\smde-desktop-updater\\pending\\${fileName}`, version, files: [{ url }], path: url };
}

const DOWNLOADED = makeDownloaded(INSTALLER_NAME, "0.2.0");

describe("startUpdater", () => {
  const keys = makeKeys();
  const goodSignature = makeManifestSignature(keys.privateKey, { file: INSTALLER_NAME, version: "0.2.0", data: INSTALLER });

  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("does not start without an ML-DSA-87 public key, a feed, a package, Windows or an x.y.z app version — and never builds the port", () => {
    const cases = [
      { settings: { updatePublicKey: ED25519_PUBLIC_PEM, updateUrl: "http://10.0.0.5:8080/desktop/" } },
      { currentVersion: "0.1.0-beta.1" },
      { currentVersion: "" },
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

  it("makes the update installable only after the signature matches — and never through electron-updater's install-on-quit", async () => {
    const harness = makeHarness({ signatureText: goodSignature }, keys.publicPem);
    const handle = startUpdater(harness.deps);
    harness.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(0);
    expect(harness.port.autoInstall).toBe(false);
    expect(handle?.isReady()).toBe(true);
    expect(harness.ready).toEqual([true]);
    expect(await handle?.quitAndInstall()).toBe(true);
    expect(harness.port.installs).toBe(1);
    expect(harness.port.autoInstall).toBe(false);
    expect(await handle?.checkNow()).toBe("ready");
    handle?.stop();
  });

  it("does not install a file whose signature is wrong, missing or for other bytes, and removes it", async () => {
    const wrongSignature = makeManifestSignature(keys.privateKey, { file: INSTALLER_NAME, version: "0.2.0", data: Buffer.from("something else") });
    const rawOverBytes = sign(null, INSTALLER, keys.privateKey).toString("base64"); // the old .sig form, over the bytes alone
    const cases = [{ signatureText: wrongSignature }, { signatureText: "" }, { signatureText: rawOverBytes }, { signatureText: goodSignature, signatureStatus: 404 }, { signatureText: "x".repeat(SIGNATURE_MAX_BYTES + 1) }, { signatureText: goodSignature, fileBytes: Buffer.from("swapped") }];
    for (const overrides of cases) {
      const harness = makeHarness(overrides, keys.publicPem);
      const handle = startUpdater(harness.deps);
      harness.port.downloaded(DOWNLOADED);
      await vi.advanceTimersByTimeAsync(0);
      expect(harness.port.autoInstall).toBe(false);
      expect(handle?.isReady()).toBe(false);
      expect(harness.warnings).toContain("update rejected");
      expect(harness.removed).toEqual([DOWNLOADED.file]);
      expect(await handle?.quitAndInstall()).toBe(false);
      expect(handle?.holdQuitForInstall()).toBe(false);
      expect(harness.port.installs).toBe(0);
      handle?.stop();
    }
  });

  it("asks for the signature without cache or redirects, under a deadline", async () => {
    const harness = makeHarness({ signatureText: goodSignature }, keys.publicPem);
    const handle = startUpdater(harness.deps);
    harness.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(0);
    expect(harness.fetchInits).toEqual([expect.objectContaining({ redirect: "error", cache: "no-store", signal: expect.any(AbortSignal) })]);
    expect(handle?.isReady()).toBe(true);
    handle?.stop();
  });

  it("refuses a reply whose Content-Length is over the limit without reading its body", async () => {
    const reply = makeCountingBody(3, 1024);
    const harness = makeHarness({ signatureResponse: () => new Response(reply.body, { headers: { "content-length": String(10 * 1024 * 1024) } }) }, keys.publicPem);
    const handle = startUpdater(harness.deps);
    harness.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(0);
    expect(handle?.isReady()).toBe(false);
    expect(harness.rejections).toEqual(["fetch"]);
    expect(reply.pulled()).toBe(0);
    expect(reply.isCancelled()).toBe(true);
    expect(harness.removed).toEqual([DOWNLOADED.file]);
    handle?.stop();
  });

  it("stops reading a reply as soon as it grows past the limit, and cancels the rest", async () => {
    const reply = makeCountingBody(1024, 1024); // 1 MiB that does not say its length
    const harness = makeHarness({ signatureResponse: () => new Response(reply.body) }, keys.publicPem);
    const handle = startUpdater(harness.deps);
    harness.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(0);
    expect(handle?.isReady()).toBe(false);
    expect(harness.rejections).toEqual(["fetch"]);
    expect(reply.pulled()).toBeLessThanOrEqual(SIGNATURE_MAX_BYTES / 1024 + 1); // the limit is passed on the 1 KiB piece after it fills
    expect(reply.isCancelled()).toBe(true);
    expect(harness.removed).toEqual([DOWNLOADED.file]);
    handle?.stop();
  });

  it("reads a signature that arrives in small pieces", async () => {
    const harness = makeHarness({ signatureResponse: () => new Response(makePiecedBody(Buffer.from(goodSignature), 7)) }, keys.publicPem);
    const handle = startUpdater(harness.deps);
    harness.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(0);
    expect(handle?.isReady()).toBe(true);
    handle?.stop();
  });

  it("gives up a reply that stops sending after 30 seconds", async () => {
    const stalled = new ReadableStream<Uint8Array>({ pull: () => new Promise<void>(() => undefined) }, { highWaterMark: 0 });
    const harness = makeHarness({ signatureResponse: () => new Response(stalled) }, keys.publicPem);
    const handle = startUpdater(harness.deps);
    harness.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(29_000);
    expect(harness.rejections).toEqual([]);
    await vi.advanceTimersByTimeAsync(2_000);
    expect(harness.rejections).toEqual(["fetch"]);
    expect(handle?.isReady()).toBe(false);
    expect(harness.removed).toEqual([DOWNLOADED.file]);
    handle?.stop();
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

  it("reads and hashes the verified file again right before installing it", async () => {
    let reads = 0;
    const harness = makeHarness({ signatureText: goodSignature }, keys.publicPem);
    harness.deps.readFile = async () => {
      reads += 1;
      return INSTALLER;
    };
    const handle = startUpdater(harness.deps);
    harness.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(0);
    expect(reads).toBe(1);
    expect(await handle?.quitAndInstall()).toBe(true);
    expect(reads).toBe(2);
    expect(harness.port.installs).toBe(1);
    handle?.stop();
  });

  it("does not install a file that changed after its check — the update is withdrawn and the file removed", async () => {
    const harness = makeHarness({ signatureText: goodSignature }, keys.publicPem);
    const handle = startUpdater(harness.deps);
    harness.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(0);
    expect(handle?.isReady()).toBe(true);
    harness.deps.readFile = async () => Buffer.from("swapped after the check");
    expect(await handle?.quitAndInstall()).toBe(false);
    expect(harness.port.installs).toBe(0);
    expect(handle?.isReady()).toBe(false);
    expect(harness.ready).toEqual([true, false]);
    expect(harness.warnings).toContain("update withdrawn");
    expect(harness.removed).toEqual([DOWNLOADED.file]);
    handle?.stop();
  });

  it("holds the quit once to re-check and install the ready update, and lets the quit that follows through", async () => {
    const harness = makeHarness({ signatureText: goodSignature }, keys.publicPem);
    const handle = startUpdater(harness.deps);
    expect(handle?.holdQuitForInstall()).toBe(false); // nothing is ready yet
    harness.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(0);
    expect(handle?.holdQuitForInstall()).toBe(true);
    expect(harness.port.installs).toBe(0); // not before the re-check
    await vi.advanceTimersByTimeAsync(0);
    expect(harness.port.installs).toBe(1);
    expect(handle?.holdQuitForInstall()).toBe(false); // electron-updater's own quit after starting the installer
    expect(await handle?.quitAndInstall()).toBe(false);
    expect(harness.port.installs).toBe(1);
    expect(harness.quitCount()).toBe(0);
    handle?.stop();
  });

  it("quits normally when the file changed before the quit, without holding it again", async () => {
    const harness = makeHarness({ signatureText: goodSignature }, keys.publicPem);
    const handle = startUpdater(harness.deps);
    harness.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(0);
    harness.deps.readFile = async () => Buffer.from("swapped after the check");
    expect(handle?.holdQuitForInstall()).toBe(true);
    await vi.advanceTimersByTimeAsync(0);
    expect(harness.port.installs).toBe(0);
    expect(harness.quitCount()).toBe(1);
    expect(handle?.isReady()).toBe(false);
    expect(harness.warnings).toContain("update withdrawn");
    expect(handle?.holdQuitForInstall()).toBe(false);
    handle?.stop();
  });

  it("never holds a quit past its deadline, and a re-check that finishes later does not install", async () => {
    const harness = makeHarness({ signatureText: goodSignature }, keys.publicPem);
    const handle = startUpdater(harness.deps);
    harness.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(0);
    const slow = makePendingRead(INSTALLER);
    harness.deps.readFile = slow.readFile;
    expect(handle?.holdQuitForInstall()).toBe(true);
    await vi.advanceTimersByTimeAsync(14_000);
    expect(harness.quitCount()).toBe(0);
    await vi.advanceTimersByTimeAsync(1_000);
    expect(harness.quitCount()).toBe(1);
    slow.finish();
    await vi.advanceTimersByTimeAsync(0);
    expect(harness.port.installs).toBe(0);
    expect(harness.quitCount()).toBe(1);
    handle?.stop();
  });

  it("still ends a held quit when electron-updater does not quit after the install call", async () => {
    const harness = makeHarness({ signatureText: goodSignature }, keys.publicPem);
    const handle = startUpdater(harness.deps);
    harness.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(0);
    expect(handle?.holdQuitForInstall()).toBe(true);
    await vi.advanceTimersByTimeAsync(0);
    expect(harness.port.installs).toBe(1);
    expect(harness.quitCount()).toBe(0);
    await vi.advanceTimersByTimeAsync(5_000);
    expect(harness.quitCount()).toBe(1);
    handle?.stop();
  });

  it("installs on quit without starting the app again, and from the menu with it", async () => {
    const onQuit = makeHarness({ signatureText: goodSignature }, keys.publicPem);
    const quitHandle = startUpdater(onQuit.deps);
    onQuit.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(0);
    expect(quitHandle?.holdQuitForInstall()).toBe(true);
    await vi.advanceTimersByTimeAsync(0);
    expect(onQuit.port.runAfters).toEqual([false]); // the person quit: the installer must not bring the window back
    quitHandle?.stop();
    const fromMenu = makeHarness({ signatureText: goodSignature }, keys.publicPem);
    const menuHandle = startUpdater(fromMenu.deps);
    fromMenu.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(0);
    expect(await menuHandle?.quitAndInstall()).toBe(true);
    expect(fromMenu.port.runAfters).toEqual([true]); // Restart to update
    menuHandle?.stop();
  });

  it("lets the page answer before the installer starts, and keeps the update when the person stays", async () => {
    const events: string[] = [];
    let answer = false;
    const harness = makeHarness({ signatureText: goodSignature, leavePage: async () => { events.push("leave"); return answer; } }, keys.publicPem);
    const handle = startUpdater(harness.deps);
    harness.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(0);
    harness.deps.readFile = async () => { events.push("read"); return INSTALLER; };
    expect(await handle?.quitAndInstall()).toBe(false);
    expect(harness.port.installs).toBe(0);
    expect(handle?.isReady()).toBe(true); // still there for the next restart
    answer = true;
    expect(await handle?.quitAndInstall()).toBe(true);
    expect(events).toEqual(["leave", "leave", "read"]); // the unsaved-changes question comes before the re-check and the installer
    expect(harness.port.installs).toBe(1);
    handle?.stop();
  });

  it("releases a held quit without quitting when the person stays on the page, and holds the next quit again", async () => {
    let answer = false;
    const harness = makeHarness({ signatureText: goodSignature, leavePage: async () => answer }, keys.publicPem);
    const handle = startUpdater(harness.deps);
    harness.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(0);
    expect(handle?.holdQuitForInstall()).toBe(true);
    await vi.advanceTimersByTimeAsync(20_000); // past the quit deadline: staying is not a timeout
    expect(harness.port.installs).toBe(0);
    expect(harness.quitCount()).toBe(0);
    expect(handle?.isReady()).toBe(true);
    answer = true;
    expect(handle?.holdQuitForInstall()).toBe(true);
    await vi.advanceTimersByTimeAsync(0);
    expect(harness.port.installs).toBe(1);
    expect(harness.port.runAfters).toEqual([false]);
    handle?.stop();
  });

  it("quits without installing when the page cannot be asked", async () => {
    const harness = makeHarness({ signatureText: goodSignature, leavePage: async () => { throw new TypeError("window gone"); } }, keys.publicPem);
    const handle = startUpdater(harness.deps);
    harness.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(0);
    expect(handle?.holdQuitForInstall()).toBe(true);
    await vi.advanceTimersByTimeAsync(0);
    expect(harness.port.installs).toBe(0);
    expect(harness.quitCount()).toBe(1); // the normal quit — the page's own question still comes through will-prevent-unload
    handle?.stop();
  });

  it("installs once when the menu and a quit ask at the same time", async () => {
    const harness = makeHarness({ signatureText: goodSignature }, keys.publicPem);
    const handle = startUpdater(harness.deps);
    harness.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(0);
    const fromMenu = handle?.quitAndInstall();
    expect(handle?.holdQuitForInstall()).toBe(true);
    expect(await fromMenu).toBe(true);
    await vi.advanceTimersByTimeAsync(0);
    expect(harness.port.installs).toBe(1);
    handle?.stop();
  });

  it("refuses new checks while a download or its verification is in flight", async () => {
    const harness = makeHarness({ signatureText: goodSignature }, keys.publicPem);
    const handle = startUpdater(harness.deps);
    harness.port.available();
    expect(await handle?.checkNow()).toBe("available");
    expect(harness.port.checks).toBe(0);
    const slow = makePendingRead(INSTALLER);
    harness.deps.readFile = slow.readFile;
    harness.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(0);
    expect(await handle?.checkNow()).toBe("available");
    await vi.advanceTimersByTimeAsync(6 * 60 * 60 * 1000 + 30_000); // the timed checks hold back too
    expect(harness.port.checks).toBe(0);
    slow.finish();
    await vi.advanceTimersByTimeAsync(0);
    expect(handle?.isReady()).toBe(true);
    handle?.stop();
  });

  it("lets the next check run after a download that failed", async () => {
    const harness = makeHarness({}, keys.publicPem);
    const handle = startUpdater(harness.deps);
    harness.port.available();
    harness.port.failed(new Error("download failed"));
    expect(await handle?.checkNow()).toBe("available");
    expect(harness.port.checks).toBe(1);
    handle?.stop();
  });

  it("withdraws a ready update as soon as a newer download starts", async () => {
    const harness = makeHarness({ signatureText: goodSignature }, keys.publicPem);
    const handle = startUpdater(harness.deps);
    harness.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(0);
    expect(handle?.isReady()).toBe(true);
    harness.port.available();
    expect(handle?.isReady()).toBe(false);
    expect(harness.ready).toEqual([true, false]);
    expect(handle?.holdQuitForInstall()).toBe(false);
    expect(await handle?.quitAndInstall()).toBe(false);
    expect(harness.port.installs).toBe(0);
    handle?.stop();
  });

  it("does not install when a newer download starts during the re-check", async () => {
    const harness = makeHarness({ signatureText: goodSignature }, keys.publicPem);
    const handle = startUpdater(harness.deps);
    harness.port.downloaded(DOWNLOADED);
    await vi.advanceTimersByTimeAsync(0);
    const slow = makePendingRead(INSTALLER);
    harness.deps.readFile = slow.readFile;
    const install = handle?.quitAndInstall();
    harness.port.available();
    slow.finish();
    expect(await install).toBe(false);
    expect(harness.port.installs).toBe(0);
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

describe("startUpdater with releases signed by release-sign.mjs", () => {
  // W10: on plain HTTP an attacker can serve any installer we ever signed, with its own .sig, and write latest.yml as they like
  const OLD = Buffer.from("installer bytes of 0.1.5");
  const NEW = Buffer.from("installer bytes of 0.2.0");
  const OLD_NAME = "sop-md-editor-setup-0.1.5.exe";
  let folder = "";
  let publicPem = "";
  let oldSignature = "";
  let newSignature = "";

  function signRelease(privateKeyFile: string, fileName: string, bytes: Buffer): string {
    const installer = join(folder, fileName);
    writeFileSync(installer, bytes);
    return readFileSync(signInstaller(privateKeyFile, installer), "utf8");
  }

  beforeAll(() => {
    folder = mkdtempSync(join(tmpdir(), "smde-updater-"));
    const keys = createReleaseKeys(join(folder, "keys"));
    publicPem = keys.publicKeyPem;
    oldSignature = signRelease(keys.privateKeyFile, OLD_NAME, OLD);
    newSignature = signRelease(keys.privateKeyFile, INSTALLER_NAME, NEW);
  });
  afterAll(() => rmSync(folder, { recursive: true, force: true }));
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  async function downloadWith(overrides: HarnessOverrides, update: DownloadedUpdate): Promise<{ harness: Harness; isReady: boolean }> {
    const harness = makeHarness(overrides, publicPem);
    const handle = startUpdater(harness.deps);
    harness.port.downloaded(update);
    await vi.advanceTimersByTimeAsync(0);
    const isReady = handle?.isReady() === true;
    handle?.stop();
    return { harness, isReady };
  }

  it("makes the release ready when latest.yml tells the truth", async () => {
    const { isReady, harness } = await downloadWith({ signatureText: newSignature, fileBytes: NEW }, DOWNLOADED);
    expect(isReady).toBe(true);
    expect(harness.rejections).toEqual([]);
  });

  it("refuses an old signed installer that latest.yml calls a newer version, renamed or not", async () => {
    const renamed = await downloadWith({ signatureText: oldSignature, fileBytes: OLD }, makeDownloaded(INSTALLER_NAME, "0.2.0"));
    expect(renamed.isReady).toBe(false);
    expect(renamed.harness.rejections).toEqual(["name"]);
    expect(renamed.harness.removed).toEqual([makeDownloaded(INSTALLER_NAME, "0.2.0").file]);
    const ownName = await downloadWith({ signatureText: oldSignature, fileBytes: OLD, signatureUrl: `http://10.0.0.5:8080/desktop/${OLD_NAME}.sig` }, makeDownloaded(OLD_NAME, "0.2.0"));
    expect(ownName.isReady).toBe(false);
    expect(ownName.harness.rejections).toEqual(["version"]);
    expect(ownName.harness.removed).toEqual([makeDownloaded(OLD_NAME, "0.2.0").file]);
  });

  it("refuses a signed release that is not newer than the running app", async () => {
    for (const currentVersion of ["0.2.0", "0.3.0"]) {
      const { isReady, harness } = await downloadWith({ signatureText: newSignature, fileBytes: NEW, currentVersion }, DOWNLOADED);
      expect(isReady).toBe(false);
      expect(harness.rejections).toEqual(["older"]);
      expect(harness.removed).toEqual([DOWNLOADED.file]);
    }
  });

  it("refuses the new release's signature on other bytes", async () => {
    const { isReady, harness } = await downloadWith({ signatureText: newSignature, fileBytes: OLD }, DOWNLOADED);
    expect(isReady).toBe(false);
    expect(harness.rejections).toEqual(["hash"]);
  });
});
