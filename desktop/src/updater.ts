// Updates (W10): the installer that electron-updater downloaded is installed only when its Ed25519 signature (`<installer>.sig`, signed with our key) matches — on plain HTTP the feed and the file can be swapped together, and an unsigned build gets no check from electron-updater. Pure: no electron or electron-updater import (main hands in a port).
import { createPublicKey, verify } from "node:crypto";

import { readErrorName } from "./error-name";
import { parseHttpUrl } from "./navigation";

const START_DELAY_MS = 30_000; // ms — after start, so the first screen is not competing with the check
const CHECK_INTERVAL_MS = 6 * 60 * 60 * 1000; // ms — W10: every 6 hours
const SIGNATURE_TIMEOUT_MS = 30_000; // ms — a feed that does not answer must not hold the update forever
const SIGNATURE_MAX_CHARS = 1024; // an Ed25519 signature is 88 base64 characters — anything bigger is not one

export interface UpdateSettings {
  updatePublicKey: string | null;
  updateUrl: string | null;
}

/** What the updater reports after a download: the file on disk and the file list of latest.yml (relative to the feed) */
export interface DownloadedUpdate {
  file: string;
  files: Array<{ url: string }>;
  path: string | undefined;
}

/** electron-updater seen through the five things this module needs — main wires the real one, tests a fake */
export interface UpdaterPort {
  setFeedUrl(url: string): void;
  setAutoInstallOnQuit(isEnabled: boolean): void;
  onDownloaded(listener: (update: DownloadedUpdate) => void): void;
  onError(listener: (error: unknown) => void): void;
  /** true when a newer version exists (the download starts by itself) */
  check(): Promise<boolean>;
  quitAndInstall(): void;
}

export interface SignatureResponse {
  ok: boolean;
  status: number;
  text(): Promise<string>;
}

export type SignatureFetch = (url: string, init: { signal: AbortSignal; redirect: "error"; cache: "no-store" }) => Promise<SignatureResponse>;

export interface UpdaterLog {
  info(message: string, fields?: Record<string, string | number>): void;
  warn(message: string, fields?: Record<string, string | number>): void;
}

export interface UpdaterDeps {
  isPackaged: boolean;
  platform: string;
  settings: UpdateSettings;
  createPort(): UpdaterPort;
  fetchFn: SignatureFetch;
  readFile(file: string): Promise<Buffer>;
  removeFile(file: string): Promise<void>;
  /** The "restart to update" menu item follows this */
  onReadyChange(isReady: boolean): void;
  log: UpdaterLog;
}

export type CheckOutcome = "up-to-date" | "available" | "ready" | "failed";

export interface UpdaterHandle {
  checkNow(): Promise<CheckOutcome>;
  quitAndInstall(): void;
  isReady(): boolean;
  stop(): void;
}

/** Ed25519 check of the whole installer; a wrong key, a changed byte or a broken signature is false — never a throw */
export function verifyInstallerSignature(data: Buffer, signatureBase64: string, publicKeyPem: string): boolean {
  try {
    const key = createPublicKey(publicKeyPem);
    if (key.asymmetricKeyType !== "ed25519") return false;
    const signature = Buffer.from(signatureBase64.trim(), "base64");
    return signature.length > 0 && verify(null, data, key, signature);
  } catch {
    return false;
  }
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
    return createPublicKey(pem).asymmetricKeyType === "ed25519";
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

async function fetchSignature(url: string, fetchFn: SignatureFetch): Promise<string> {
  const response = await fetchFn(url, { signal: AbortSignal.timeout(SIGNATURE_TIMEOUT_MS), redirect: "error", cache: "no-store" });
  if (!response.ok) throw new Error(`signature status ${response.status}`);
  const text = await response.text();
  if (text.length > SIGNATURE_MAX_CHARS) throw new Error("signature too large");
  return text;
}

/** Not packaged, not Windows, no public key or no feed: no updater at all (null) — the build without a key never starts an update */
export function startUpdater(deps: UpdaterDeps): UpdaterHandle | null {
  const { settings, log } = deps;
  if (!deps.isPackaged || deps.platform !== "win32") return null;
  const publicKey = settings.updatePublicKey;
  const feedUrl = readFeedUrl(settings.updateUrl);
  if (publicKey === null || feedUrl === null || !isUsablePublicKey(publicKey)) {
    log.info("updates off", { reason: "not configured" });
    return null;
  }
  const port = deps.createPort();
  let isReady = false;
  let generation = 0; // a newer download replaces a check that is still reading
  let timer: ReturnType<typeof setTimeout> | null = null;
  let interval: ReturnType<typeof setInterval> | null = null;

  function setReady(next: boolean): void {
    if (isReady === next) return;
    isReady = next;
    deps.onReadyChange(next);
  }

  async function verifyDownload(update: DownloadedUpdate): Promise<void> {
    const current = ++generation;
    // Not installable until this download's signature is checked — also the one that was ready before
    port.setAutoInstallOnQuit(false);
    setReady(false);
    let step = "address";
    try {
      const installerUrl = pickInstallerUrl(update);
      if (installerUrl === null) throw new Error("no installer in the update");
      const signatureUrl = buildSignatureUrl(feedUrl as string, installerUrl);
      step = "signature";
      const signature = await fetchSignature(signatureUrl, deps.fetchFn);
      step = "file";
      const data = await deps.readFile(update.file);
      if (current !== generation) return;
      step = "verify";
      if (!verifyInstallerSignature(data, signature, publicKey as string)) throw new Error("signature does not match");
    } catch (error) {
      if (current !== generation) return;
      log.warn("update rejected", { step, error: readErrorName(error) });
      await deps.removeFile(update.file).catch((removeError: unknown) => {
        log.warn("rejected update file not removed", { error: readErrorName(removeError) });
      });
      return;
    }
    if (current !== generation) return;
    port.setAutoInstallOnQuit(true);
    setReady(true);
    log.info("update verified");
  }

  async function checkNow(): Promise<CheckOutcome> {
    if (isReady) return "ready";
    try {
      return (await port.check()) ? "available" : "up-to-date";
    } catch {
      return "failed"; // the error event logged it
    }
  }

  port.setFeedUrl(feedUrl);
  port.setAutoInstallOnQuit(false); // until a download has passed the signature check
  port.onError((error) => log.warn("updater error", { error: readErrorName(error) }));
  port.onDownloaded((update) => {
    void verifyDownload(update);
  });
  timer = setTimeout(() => {
    void checkNow();
    interval = setInterval(() => void checkNow(), CHECK_INTERVAL_MS);
  }, START_DELAY_MS);

  return {
    checkNow,
    quitAndInstall: () => {
      if (isReady) port.quitAndInstall();
    },
    isReady: () => isReady,
    stop: () => {
      if (timer !== null) clearTimeout(timer);
      if (interval !== null) clearInterval(interval);
    },
  };
}
