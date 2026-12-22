// Sign-in store behind window.smdeDesktop.authStore (W5): values in memory, and on disk only as one file sealed by safeStorage (DPAPI on Windows, the keychain on macOS), bound to the server origin it was made for. Never plaintext — without encryption it keeps memory only. Pure: no electron import (main hands in the encryptor).
import { readFile, rm } from "node:fs/promises";

import { writeFileAtomic } from "./atomic-file";
import { readErrorName } from "./error-name";

/** What a page may store through the bridge — oidc-client-ts keeps one user of a few KB; these stop a page from filling memory and disk */
export const AUTH_STORE_LIMITS = {
  keyLength: 512, // UTF-16 code units — "user:<authority>:<client_id>" is under 200
  valueBytes: 65536, // UTF-8 bytes of one value — a user with id, access and refresh tokens is 3–10 KB
  entries: 32, // keys at once — the web app writes one
} as const;

const FILE_VERSION = 2; // bump when the sealed JSON changes shape — a file of an unknown version starts empty. 2 sealed the server origin in
const VERSION_WITHOUT_ORIGIN = 1; // whose server a file of this format belongs to is unknown, so it is deleted rather than read
const REMOVE_RETRIES = 4; // further tries of a delete that meets EBUSY · EPERM — Windows antivirus and indexers hold a file for a moment
const REMOVE_RETRY_DELAY_MS = 100; // ms, longer by this much on each try (Node's linear backoff) — about 1 s in all

export interface Encryptor {
  isAvailable(): Promise<boolean>;
  encrypt(plain: string): Promise<Buffer>;
  decrypt(data: Buffer): Promise<string>;
}

/** The part of electron's safeStorage used here — the asynchronous calls (Electron 45 deprecates the synchronous ones) */
export interface AsyncSafeStorage {
  isAsyncEncryptionAvailable(): Promise<boolean>;
  encryptStringAsync(plainText: string): Promise<Buffer>;
  decryptStringAsync(encrypted: Buffer): Promise<{ shouldReEncrypt: boolean; result: string }>;
}

export function createSafeStorageEncryptor(safeStorage: AsyncSafeStorage): Encryptor {
  return {
    isAvailable: () => safeStorage.isAsyncEncryptionAvailable(),
    encrypt: (plain) => safeStorage.encryptStringAsync(plain),
    // shouldReEncrypt needs no step of its own: every change seals the whole file again, and the web app writes on each token refresh
    decrypt: async (data) => (await safeStorage.decryptStringAsync(data)).result,
  };
}

export interface AuthStore {
  get(key: string): Promise<string | null>;
  set(key: string, value: string): Promise<void>;
  remove(key: string): Promise<string | null>;
  getAllKeys(): Promise<string[]>;
  entries(): Promise<Array<[string, string]>>;
  /** false when the file may still hold the sign-in: it could be neither deleted nor sealed empty — sign-out then tells the person */
  clear(): Promise<boolean>;
  /** false when this PC cannot encrypt: the sign-in then lasts until the app closes */
  readonly persistent: boolean;
}

export function isStorableKey(key: unknown): key is string {
  return typeof key === "string" && key.length > 0 && key.length <= AUTH_STORE_LIMITS.keyLength;
}

export function isStorableValue(value: unknown): value is string {
  return typeof value === "string" && Buffer.byteLength(value, "utf8") <= AUTH_STORE_LIMITS.valueBytes;
}

/** What a decrypted file holds: this server's entries, the sign-in of another server (or of a format without the origin), or nothing this build wrote */
type SealedContent = { kind: "entries"; entries: Array<[string, string]> } | { kind: "foreign"; reason: "origin" | "version" } | { kind: "invalid" };

/** JSON errors throw */
function parseSealedContent(text: string, serverOrigin: string): SealedContent {
  const data: unknown = JSON.parse(text);
  if (typeof data !== "object" || data === null || !("version" in data)) return { kind: "invalid" };
  if (data.version === VERSION_WITHOUT_ORIGIN) return { kind: "foreign", reason: "version" };
  if (data.version !== FILE_VERSION || !("origin" in data) || typeof data.origin !== "string") return { kind: "invalid" };
  // After a server change the new server's page must not read the old server's tokens through the bridge
  if (data.origin !== serverOrigin) return { kind: "foreign", reason: "origin" };
  const entries = parseEntries(data);
  return entries === null ? { kind: "invalid" } : { kind: "entries", entries };
}

/** The entries of a file of this format, or null when they are not of the stored shape */
function parseEntries(data: object): Array<[string, string]> | null {
  if (!("entries" in data) || !Array.isArray(data.entries)) return null;
  const items: unknown[] = data.entries;
  if (items.length > AUTH_STORE_LIMITS.entries) return null;
  const entries: Array<[string, string]> = [];
  for (const item of items) {
    if (!Array.isArray(item) || item.length !== 2) return null;
    const pair: unknown[] = item;
    const [key, value] = pair;
    if (!isStorableKey(key) || !isStorableValue(value)) return null;
    entries.push([key, value]);
  }
  return entries;
}

async function checkEncryption(encryptor: Encryptor): Promise<boolean> {
  try {
    return await encryptor.isAvailable();
  } catch (error) {
    console.warn("auth store: encryption check failed", { error: readErrorName(error) });
    return false;
  }
}

interface SealedFile {
  entries: Array<[string, string]>;
  /** The file holds another server's sign-in (or one of the format without the origin): it is deleted, not kept for later */
  isForeign: boolean;
}

/** A file that cannot be read or decrypted is no sign-in: start empty, and the next write replaces it */
async function readSealedFile(file: string, encryptor: Encryptor, serverOrigin: string): Promise<SealedFile> {
  let sealed: Buffer;
  try {
    sealed = await readFile(file);
  } catch (error) {
    // No file is the first start (or a signed-out app); any other failure is logged
    if (!(error instanceof Error && "code" in error && error.code === "ENOENT")) console.warn("auth store: file unreadable", { error: readErrorName(error) });
    return { entries: [], isForeign: false };
  }
  try {
    const content = parseSealedContent(await encryptor.decrypt(sealed), serverOrigin);
    if (content.kind === "entries") return { entries: content.entries, isForeign: false };
    if (content.kind === "foreign") {
      console.warn("auth store: sign-in of another server dropped", { reason: content.reason }); // not the origins: addresses stay out of the log
      return { entries: [], isForeign: true };
    }
    console.warn("auth store: file unreadable", { error: "shape" });
  } catch (error) {
    console.warn("auth store: file unreadable", { error: readErrorName(error) });
  }
  return { entries: [], isForeign: false };
}

/** serverOrigin: the origin whose pages use this store — what the file holds for any other origin is not read */
export async function openAuthStore(file: string, encryptor: Encryptor, serverOrigin: string): Promise<AuthStore> {
  const persistent = await checkEncryption(encryptor);
  const sealedFile: SealedFile = persistent ? await readSealedFile(file, encryptor, serverOrigin) : { entries: [], isForeign: false };
  const memory = new Map<string, string>(sealedFile.entries);
  let queue: Promise<unknown> = Promise.resolve();

  /** File work runs one job after another, each reading the memory when its turn comes — a slow write cannot land after a newer one. Jobs never reject */
  function enqueue<T>(job: () => Promise<T>): Promise<T> {
    const run = queue.then(job);
    queue = run;
    return run;
  }

  function sealEntries(entries: Array<[string, string]>): Promise<Buffer> {
    return encryptor.encrypt(JSON.stringify({ version: FILE_VERSION, origin: serverOrigin, entries }));
  }

  /** Leaves no sign-in on disk: delete the file, trying again while Windows holds it, else seal an empty store over it — never plaintext. false when the file may still hold one */
  async function eraseFile(): Promise<boolean> {
    try {
      await rm(file, { force: true, maxRetries: REMOVE_RETRIES, retryDelay: REMOVE_RETRY_DELAY_MS });
      return true;
    } catch (error) {
      console.warn("auth store: file not removed", { error: readErrorName(error) });
    }
    if (!persistent) {
      console.error("auth store: file kept, encryption unavailable to seal it empty"); // an empty store is written sealed or not at all
      return false;
    }
    try {
      writeFileAtomic(file, await sealEntries([]));
      return true;
    } catch (error) {
      console.error("auth store: file neither removed nor emptied", { error: readErrorName(error) });
      return false;
    }
  }

  async function writeMemory(): Promise<void> {
    if (!persistent) return;
    if (memory.size === 0) {
      await eraseFile();
      return;
    }
    try {
      writeFileAtomic(file, await sealEntries([...memory]));
    } catch (error) {
      // The sign-in goes on from memory and the next change tries the file again — a page must not see its login fail over a disk error
      console.warn("auth store: file not written", { error: readErrorName(error) });
    }
  }

  if (sealedFile.isForeign) await eraseFile(); // at once — another server's tokens must not wait on disk for a write that may never come

  return {
    persistent,
    async get(key) {
      return memory.get(key) ?? null;
    },
    async set(key, value) {
      if (!isStorableKey(key)) throw new RangeError("auth store key is empty or too long");
      if (!isStorableValue(value)) throw new RangeError("auth store value is too large");
      if (!memory.has(key) && memory.size >= AUTH_STORE_LIMITS.entries) throw new RangeError("auth store is full");
      memory.set(key, value);
      await enqueue(writeMemory);
    },
    async remove(key) {
      const value = memory.get(key) ?? null;
      if (value === null) return null;
      memory.delete(key);
      await enqueue(writeMemory);
      return value;
    },
    async getAllKeys() {
      return [...memory.keys()];
    },
    async entries() {
      return [...memory];
    },
    async clear() {
      memory.clear();
      return enqueue(eraseFile); // without encryption too — a file from an earlier start must not outlive a sign-out
    },
  };
}
