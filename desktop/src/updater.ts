// Updates (W10): the installer that electron-updater downloaded is installed only when `<installer>.sig` carries our ML-DSA-87 signature over a manifest naming this file, the version latest.yml announced (newer than this app) and this file's sha512 — on plain HTTP the feed and the file can be swapped together, a signature over the bytes alone would let any old signed installer pass as a newer one, and an unsigned build gets no check from electron-updater. Pure: no electron or electron-updater import (main hands in a port).
import { createHash, createPublicKey, verify } from "node:crypto";
import { win32 } from "node:path";

import { readErrorName } from "./error-name";
import { parseHttpUrl } from "./navigation";

const START_DELAY_MS = 30_000; // ms — after start, so the first screen is not competing with the check
const CHECK_INTERVAL_MS = 6 * 60 * 60 * 1000; // ms — W10: every 6 hours
const QUIT_CHECK_DEADLINE_MS = 15_000; // ms — a held quit waits this long for the re-check (a ~120 MB installer hashes in about a second), then quits without installing
const QUIT_FALLBACK_MS = 5_000; // ms — electron-updater quits on its next tick once the installer runs; if it could not start it, the held quit still ends after this
const SIGNATURE_TIMEOUT_MS = 30_000; // ms — one deadline for the request and its body: a feed that does not answer must not hold the update forever
export const SIGNATURE_MAX_BYTES = 16 * 1024; // bytes — an ML-DSA-87 .sig is about 6.4 KB (a 4,627-byte signature in base64 plus the manifest); a reply past this is not ours, and reading stops there instead of buffering it
export const UPDATE_KEY_TYPE = "ml-dsa-87"; // W10 (2026-12-22): the one key type the app takes — a 2026-12-02 government notice recommends ML-DSA-87 or P-384 over Ed25519, and Electron 45 and Node 24 sign and verify ML-DSA-87 with their own crypto. release-keygen · release-sign · app-config read it from here
export const MANIFEST_FORMAT = 1; // the manifest release-sign.mjs signs — a new form gets a new number, and this app refuses the others
const VERSION_PATTERN = /^(0|[1-9]\d{0,8})\.(0|[1-9]\d{0,8})\.(0|[1-9]\d{0,8})$/; // x.y.z only (no pre-release), each part below 10^9 so it stays an exact number

export interface UpdateSettings {
  updatePublicKey: string | null;
  updateUrl: string | null;
}

/** What the updater reports after a download: the file on disk, the version latest.yml announced and its file list (relative to the feed) */
export interface DownloadedUpdate {
  file: string;
  version: string;
  files: Array<{ url: string }>;
  path: string | undefined;
}

/** What release-sign.mjs signs — the installer's file name, version and sha512 (base64, the form latest.yml uses), so a signature fits one release only */
export interface UpdateManifest {
  format: typeof MANIFEST_FORMAT;
  file: string;
  version: string;
  sha512: string;
}

/** The installer a signature is checked against: its file name (no folder), the version it is offered as, and its bytes */
export interface InstallerFacts {
  fileName: string;
  version: string;
  data: Buffer;
}

export type UpdateRejectReason = "signature" | "manifest" | "name" | "version" | "hash";

export type UpdateVerdict = { isValid: true; manifest: UpdateManifest } | { isValid: false; reason: UpdateRejectReason };

/** electron-updater seen through the six things this module needs — main wires the real one, tests a fake. It has no switch for electron-updater's own install-on-quit: that stays off, the app installs only through quitAndInstall after hashing the file again */
export interface UpdaterPort {
  setFeedUrl(url: string): void;
  /** A newer version was found and its download starts — from here the file of a ready update may be overwritten */
  onAvailable(listener: () => void): void;
  onDownloaded(listener: (update: DownloadedUpdate) => void): void;
  onError(listener: (error: unknown) => void): void;
  /** true when a newer version exists (the download starts by itself) */
  check(): Promise<boolean>;
  /** Starts the installer electron-updater downloaded, then quits the app — runAfter starts the app again once installed (Restart to update), not after an install on quit */
  quitAndInstall(runAfter: boolean): void;
}

/** The part of a fetch Response the signature read uses — the body is read piece by piece, never buffered whole first */
export interface SignatureResponse {
  ok: boolean;
  status: number;
  headers: { get(name: string): string | null };
  body: ReadableStream<Uint8Array> | null;
}

export type SignatureFetch = (url: string, init: { signal: AbortSignal; redirect: "error"; cache: "no-store" }) => Promise<SignatureResponse>;

export interface UpdaterLog {
  info(message: string, fields?: Record<string, string | number>): void;
  warn(message: string, fields?: Record<string, string | number>): void;
}

export interface UpdaterDeps {
  isPackaged: boolean;
  platform: string;
  /** This app's version (app.getVersion()) — only a newer signed version is installed */
  currentVersion: string;
  settings: UpdateSettings;
  createPort(): UpdaterPort;
  fetchFn: SignatureFetch;
  readFile(file: string): Promise<Buffer>;
  removeFile(file: string): Promise<void>;
  /** The "restart to update" menu item follows this */
  onReadyChange(isReady: boolean): void;
  /** app.quit() — ends a quit the updater held for its re-check */
  quitApp(): void;
  /** Lets the page go before an installer starts: the page may ask about unsaved edits (will-prevent-unload) — false when the person stays. The installer kills the app, so it never starts while the page could still refuse */
  leavePage(): Promise<boolean>;
  log: UpdaterLog;
}

export type CheckOutcome = "up-to-date" | "available" | "ready" | "failed";

export interface UpdaterHandle {
  checkNow(): Promise<CheckOutcome>;
  /** Restart to update: lets the page go, reads and hashes the verified file again, then starts its installer and the app again — false when nothing is ready, the person stays on the page (the update stays ready) or the file changed (the update is then withdrawn) */
  quitAndInstall(): Promise<boolean>;
  /** before-quit: true once, when an update is ready — the caller prevents that quit; the updater re-checks and installs, or quits the app itself, within QUIT_CHECK_DEADLINE_MS */
  holdQuitForInstall(): boolean;
  isReady(): boolean;
  stop(): void;
}

/** idle → downloading (update-available) → verifying (update-downloaded) → ready (the signed manifest matches) → installing (hashed again, installer started) */
type UpdatePhase = "idle" | "downloading" | "verifying" | "ready" | "installing";

/** The installer that passed the check: its path and the sha512 its signed manifest gave — compared again right before it runs */
interface VerifiedInstaller {
  file: string;
  sha512: string;
}

/** The restart item shows from the check until the app quits */
function isReadyPhase(phase: UpdatePhase): boolean {
  return phase === "ready" || phase === "installing";
}

/** sha512 of the installer, base64 — the manifest's and latest.yml's form */
export function hashInstaller(data: Buffer): string {
  return createHash("sha512").update(data).digest("base64");
}

/** x.y.z as three numbers, else null — a pre-release, a "v" or a leading zero is not a release version here */
export function parseReleaseVersion(version: string): [number, number, number] | null {
  const match = VERSION_PATTERN.exec(version);
  if (match === null) return null;
  return [Number(match[1]), Number(match[2]), Number(match[3])];
}

/** Whether the offered version is strictly newer than this app's — false when either is not x.y.z */
export function isNewerVersion(offered: string, current: string): boolean {
  const next = parseReleaseVersion(offered);
  const now = parseReleaseVersion(current);
  if (next === null || now === null) return false;
  for (let index = 0; index < next.length; index += 1) {
    if (next[index] !== now[index]) return next[index] > now[index];
  }
  return false;
}

/** The payload bytes when the .sig (`{ payload, signature }`, both base64) holds our ML-DSA-87 signature over exactly them, else null — never a throw */
function readSignedPayload(signatureText: string, publicKeyPem: string): Buffer | null {
  try {
    const key = createPublicKey(publicKeyPem);
    if (key.asymmetricKeyType !== UPDATE_KEY_TYPE) return null;
    const envelope: unknown = JSON.parse(signatureText);
    if (typeof envelope !== "object" || envelope === null || !("payload" in envelope) || !("signature" in envelope)) return null;
    const { payload, signature } = envelope;
    if (typeof payload !== "string" || typeof signature !== "string") return null;
    const payloadBytes = Buffer.from(payload, "base64");
    const signatureBytes = Buffer.from(signature, "base64");
    return payloadBytes.length > 0 && signatureBytes.length > 0 && verify(null, payloadBytes, key, signatureBytes) ? payloadBytes : null;
  } catch {
    return null;
  }
}

/** A format-1 manifest from signed bytes, else null */
function parseManifest(payload: Buffer): UpdateManifest | null {
  let value: unknown;
  try {
    value = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(payload));
  } catch {
    return null;
  }
  if (typeof value !== "object" || value === null || !("format" in value) || !("file" in value) || !("version" in value) || !("sha512" in value)) return null;
  const { format, file, version, sha512 } = value;
  if (format !== MANIFEST_FORMAT || typeof file !== "string" || typeof version !== "string" || typeof sha512 !== "string") return null;
  return { format: MANIFEST_FORMAT, file, version, sha512 };
}

/** The .sig check the app and release-sign.mjs share: our key signed a format-1 manifest that names this file name, this version and this file's sha512. The first check that fails, never a throw */
export function verifyUpdateSignature(signatureText: string, installer: InstallerFacts, publicKeyPem: string): UpdateVerdict {
  const payload = readSignedPayload(signatureText, publicKeyPem);
  if (payload === null) return { isValid: false, reason: "signature" };
  const manifest = parseManifest(payload);
  if (manifest === null) return { isValid: false, reason: "manifest" };
  if (manifest.file !== installer.fileName) return { isValid: false, reason: "name" };
  if (manifest.version !== installer.version) return { isValid: false, reason: "version" };
  if (manifest.sha512 !== hashInstaller(installer.data)) return { isValid: false, reason: "hash" };
  return { isValid: true, manifest };
}

/** The signature sits next to the installer: its address relative to the feed plus `.sig`. An address on another origin is refused */
export function buildSignatureUrl(feedUrl: string, fileUrl: string): string {
  const feed = new URL(feedUrl);
  const file = new URL(fileUrl, feed);
  if (file.origin !== feed.origin) throw new Error("installer is outside the feed origin");
  file.pathname = `${file.pathname}.sig`;
  file.search = "";
  file.hash = "";
  return file.href;
}

/** The installer in latest.yml: the .exe entry, else the legacy `path` */
export function pickInstallerUrl(update: Pick<DownloadedUpdate, "files" | "path">): string | null {
  const exe = update.files.find((entry) => /\.exe$/i.test(entry.url));
  return exe?.url ?? update.path ?? null;
}

function isUsablePublicKey(pem: string): boolean {
  try {
    return createPublicKey(pem).asymmetricKeyType === UPDATE_KEY_TYPE;
  } catch {
    return false;
  }
}

/** The feed as a directory address (http or https, trailing slash) or null */
function readFeedUrl(value: string | null): string | null {
  const url = value === null ? null : parseHttpUrl(value);
  if (url === null) return null;
  return url.pathname.endsWith("/") ? url.href : `${url.href}/`;
}

/** Rejects when the signal aborts — so a fetch or a body read that does not end on abort still ends at the deadline */
function rejectOnAbort(signal: AbortSignal): Promise<never> {
  return new Promise((_resolve, reject) => {
    signal.addEventListener("abort", () => reject(signal.reason), { once: true });
  });
}

/** The body as UTF-8, refused at once when its Content-Length says more than SIGNATURE_MAX_BYTES or the bytes read pass it — decoded only after */
async function readLimitedText(response: SignatureResponse, deadline: Promise<never>): Promise<string> {
  if (Number(response.headers.get("content-length") ?? 0) > SIGNATURE_MAX_BYTES) {
    await response.body?.cancel();
    throw new Error("signature too large");
  }
  if (response.body === null) return "";
  const reader = response.body.getReader(); // never released: the stream is dropped after this read
  const chunks: Uint8Array[] = [];
  let total = 0;
  for (;;) {
    const { done, value } = await Promise.race([reader.read(), deadline]);
    if (done) break;
    total += value.byteLength;
    if (total > SIGNATURE_MAX_BYTES) {
      await reader.cancel(); // the rest is never downloaded
      throw new Error("signature too large");
    }
    chunks.push(value);
  }
  return new TextDecoder("utf-8", { fatal: true }).decode(Buffer.concat(chunks));
}

async function fetchSignature(url: string, fetchFn: SignatureFetch): Promise<string> {
  const controller = new AbortController();
  const deadline = rejectOnAbort(controller.signal);
  const timer = setTimeout(() => controller.abort(new DOMException("signature timed out", "TimeoutError")), SIGNATURE_TIMEOUT_MS);
  try {
    const response = await Promise.race([fetchFn(url, { signal: controller.signal, redirect: "error", cache: "no-store" }), deadline]);
    if (!response.ok) {
      await response.body?.cancel();
      throw new Error(`signature status ${response.status}`);
    }
    return await readLimitedText(response, deadline);
  } finally {
    clearTimeout(timer); // the deadline never fires after this, so its promise never rejects unwatched
  }
}

/** Not packaged, not Windows, no public key, no feed or no x.y.z app version: no updater at all (null) — the build without a key never starts an update */
export function startUpdater(deps: UpdaterDeps): UpdaterHandle | null {
  const { settings, log } = deps;
  if (!deps.isPackaged || deps.platform !== "win32") return null;
  const publicKey = settings.updatePublicKey;
  const feedUrl = readFeedUrl(settings.updateUrl);
  if (publicKey === null || feedUrl === null || !isUsablePublicKey(publicKey)) {
    log.info("updates off", { reason: "not configured" });
    return null;
  }
  if (parseReleaseVersion(deps.currentVersion) === null) {
    log.info("updates off", { reason: "app version" }); // no offered version could be compared with it
    return null;
  }
  const port = deps.createPort();
  let phase: UpdatePhase = "idle";
  let verified: VerifiedInstaller | null = null;
  let generation = 0; // bumped by every download event and by an expired quit — a check still reading for an older one is dropped
  let pendingInstall: Promise<boolean> | null = null;
  let isQuitHeld = false;
  let timer: ReturnType<typeof setTimeout> | null = null;
  let interval: ReturnType<typeof setInterval> | null = null;

  function setPhase(next: UpdatePhase): void {
    const wasReady = isReadyPhase(phase);
    phase = next;
    if (wasReady !== isReadyPhase(next)) deps.onReadyChange(!wasReady);
  }

  async function removeUntrusted(file: string): Promise<void> {
    await deps.removeFile(file).catch((removeError: unknown) => {
      log.warn("rejected update file not removed", { error: readErrorName(removeError) });
    });
  }

  function handleAvailable(): void {
    if (phase === "installing") return;
    generation += 1; // a verification or re-check still reading belongs to the older file
    verified = null;
    setPhase("downloading"); // a ready update is withdrawn now, not when this download ends: the download may overwrite its file
  }

  async function verifyDownload(update: DownloadedUpdate): Promise<void> {
    if (phase === "installing") return;
    const current = ++generation;
    verified = null;
    setPhase("verifying"); // not installable until this download's signature is checked — also the one that was ready before
    let step = "address";
    let accepted: VerifiedInstaller;
    try {
      const installerUrl = pickInstallerUrl(update);
      if (installerUrl === null) throw new Error("no installer in the update");
      const signatureUrl = buildSignatureUrl(feedUrl as string, installerUrl);
      step = "fetch";
      const signature = await fetchSignature(signatureUrl, deps.fetchFn);
      step = "read";
      const data = await deps.readFile(update.file);
      if (current !== generation) return;
      // The name electron-updater gave the file in its cache (from the address in latest.yml) — the manifest must name the same
      const verdict = verifyUpdateSignature(signature, { fileName: win32.basename(update.file), version: update.version, data }, publicKey as string);
      if (!verdict.isValid) {
        step = verdict.reason;
        throw new Error("signature does not match this update");
      }
      step = "older";
      if (!isNewerVersion(update.version, deps.currentVersion)) throw new Error("update is not newer than this app");
      accepted = { file: update.file, sha512: verdict.manifest.sha512 };
    } catch (error) {
      if (current !== generation) return;
      setPhase("idle");
      log.warn("update rejected", { step, error: readErrorName(error) });
      await removeUntrusted(update.file);
      return;
    }
    if (current !== generation) return;
    verified = accepted;
    setPhase("ready");
    log.info("update verified");
  }

  /** The file may have been replaced on disk since its check: hash it again, and only then start its installer */
  async function recheckAndInstall(runAfter: boolean): Promise<boolean> {
    const target = verified;
    if (phase !== "ready" || target === null) return false;
    const current = generation;
    try {
      const data = await deps.readFile(target.file);
      if (current !== generation) return false;
      if (hashInstaller(data) !== target.sha512) throw new Error("installer changed after its check");
    } catch (error) {
      if (current !== generation) return false;
      verified = null;
      setPhase("idle");
      log.warn("update withdrawn", { step: "recheck", error: readErrorName(error) });
      await removeUntrusted(target.file);
      return false;
    }
    setPhase("installing"); // no check, download or second install from here, and the next before-quit goes through
    try {
      port.quitAndInstall(runAfter);
    } catch (error) {
      log.warn("update not installed", { step: "install", error: readErrorName(error) });
      return false;
    }
    log.info("update installing");
    return true;
  }

  function installOnce(runAfter: boolean): Promise<boolean> {
    // The menu and a held quit may ask at once: one re-check, one installer (with the first asker's runAfter)
    pendingInstall ??= recheckAndInstall(runAfter).finally(() => {
      pendingInstall = null;
    });
    return pendingInstall;
  }

  async function askToLeavePage(): Promise<"left" | "stayed" | "failed"> {
    try {
      return (await deps.leavePage()) ? "left" : "stayed";
    } catch (error) {
      log.warn("update not installed", { step: "leave", error: readErrorName(error) });
      return "failed";
    }
  }

  async function quitAndInstall(): Promise<boolean> {
    if (phase !== "ready") return false;
    const answer = await askToLeavePage();
    if (answer === "stayed") log.info("update kept", { step: "leave" });
    return answer === "left" ? installOnce(true) : false;
  }

  function holdQuitForInstall(): boolean {
    if (isQuitHeld || phase !== "ready") return false;
    isQuitHeld = true; // once: the quit that follows (electron-updater's or the one below) goes through
    void finishHeldQuit();
    return true;
  }

  async function finishHeldQuit(): Promise<void> {
    // The page answers first, outside the deadline — the person may take their time over unsaved edits
    const answer = await askToLeavePage();
    if (answer === "stayed") {
      isQuitHeld = false; // they keep working: no quit, the update stays ready, and the next quit is held again
      log.info("update kept", { step: "leave" });
      return;
    }
    if (answer === "failed") {
      deps.quitApp(); // a plain quit without the install — the page's own question still comes up on the way
      return;
    }
    let isSettled = false;
    const deadline = setTimeout(() => {
      generation += 1; // a re-check still reading must not start the installer during this quit
      log.warn("update not installed", { step: "quit", reason: "timeout" });
      settle(false);
    }, QUIT_CHECK_DEADLINE_MS);
    function settle(isInstallStarted: boolean): void {
      if (isSettled) return;
      isSettled = true;
      clearTimeout(deadline);
      if (isInstallStarted) setTimeout(deps.quitApp, QUIT_FALLBACK_MS);
      else deps.quitApp();
    }
    void installOnce(false).then(settle, (error: unknown) => {
      log.warn("update not installed", { step: "quit", error: readErrorName(error) });
      settle(false);
    });
  }

  async function checkNow(): Promise<CheckOutcome> {
    if (isReadyPhase(phase)) return "ready";
    if (phase === "downloading" || phase === "verifying") return "available"; // a second check would race this download or its verification
    try {
      return (await port.check()) ? "available" : "up-to-date";
    } catch {
      return "failed"; // the error event logged it
    }
  }

  port.setFeedUrl(feedUrl);
  port.onAvailable(handleAvailable);
  port.onError((error) => {
    log.warn("updater error", { error: readErrorName(error) });
    if (phase === "downloading") setPhase("idle"); // that download ended — the next check may start another
  });
  port.onDownloaded((update) => {
    void verifyDownload(update);
  });
  timer = setTimeout(() => {
    void checkNow();
    interval = setInterval(() => void checkNow(), CHECK_INTERVAL_MS);
  }, START_DELAY_MS);

  return {
    checkNow,
    quitAndInstall,
    holdQuitForInstall,
    isReady: () => isReadyPhase(phase),
    stop: () => {
      if (timer !== null) clearTimeout(timer);
      if (interval !== null) clearInterval(interval);
    },
  };
}
