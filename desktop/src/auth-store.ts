// Sign-in store behind window.smdeDesktop.authStore (W5): values in memory, and on disk only as one file sealed by safeStorage (DPAPI on Windows, the keychain on macOS). Never plaintext — without encryption it keeps memory only. Pure: no electron import (main hands in the encryptor).
import { readFile, rm } from "node:fs/promises";

import { writeFileAtomic } from "./atomic-file";
import { readErrorName } from "./error-name";

/** What a page may store through the bridge — oidc-client-ts keeps one user of a few KB; these stop a page from filling memory and disk */
export const AUTH_STORE_LIMITS = {
  keyLength: 512, // UTF-16 code units — "user:<authority>:<client_id>" is under 200
  valueBytes: 65536, // UTF-8 bytes of one value — a user with id, access and refresh tokens is 3–10 KB
  entries: 32, // keys at once — the web app writes one
} as const;

const FILE_VERSION = 1; // bump when the sealed JSON changes shape — a file of an unknown version starts empty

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
  clear(): Promise<void>;
  /** false when this PC cannot encrypt: the sign-in then lasts until the app closes */
  readonly persistent: boolean;
}

export function isStorableKey(key: unknown): key is string {
  return typeof key === "string" && key.length > 0 && key.length <= AUTH_STORE_LIMITS.keyLength;
}

export function isStorableValue(value: unknown): value is string {
  return typeof value === "string" && Buffer.byteLength(value, "utf8") <= AUTH_STORE_LIMITS.valueBytes;
}

/** The entries of a decrypted file, or null when it is not one this build wrote (JSON errors throw) */
function parseEntries(text: string): Array<[string, string]> | null {
  const data: unknown = JSON.parse(text);
  if (typeof data !== "object" || data === null || !("version" in data) || data.version !== FILE_VERSION) return null;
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

/** A file that cannot be read or decrypted is no sign-in: start empty, and the next write replaces it */
async function readSealedEntries(file: string, encryptor: Encryptor): Promise<Array<[string, string]>> {
  let sealed: Buffer;
  try {
    sealed = await readFile(file);
  } catch (error) {
    // No file is the first start (or a signed-out app); any other failure is logged
    if (!(error instanceof Error && "code" in error && error.code === "ENOENT")) console.warn("auth store: file unreadable", { error: readErrorName(error) });
    return [];
  }
  try {
    const entries = parseEntries(await encryptor.decrypt(sealed));
    if (entries !== null) return entries;
    console.warn("auth store: file unreadable", { error: "shape" });
  } catch (error) {
    console.warn("auth store: file unreadable", { error: readErrorName(error) });
  }
  return [];
}

export async function openAuthStore(file: string, encryptor: Encryptor): Promise<AuthStore> {
  const persistent = await checkEncryption(encryptor);
  const memory = new Map<string, string>(persistent ? await readSealedEntries(file, encryptor) : []);
  let queue: Promise<void> = Promise.resolve();

  /** File work runs one job after another, each reading the memory when its turn comes — a slow write cannot land after a newer one */
  function enqueue(job: () => Promise<void>): Promise<void> {
    const run = queue.then(job);
    queue = run;
    return run;
  }

  async function writeMemory(): Promise<void> {
    if (!persistent) return;
    try {
      if (memory.size === 0) {
        await rm(file, { force: true });
        return;
      }
      const sealed = await encryptor.encrypt(JSON.stringify({ version: FILE_VERSION, entries: [...memory] }));
      writeFileAtomic(file, sealed);
    } catch (error) {
      // The sign-in goes on from memory and the next change tries the file again — a page must not see its login fail over a disk error
      console.warn("auth store: file not written", { error: readErrorName(error) });
    }
  }

  async function removeFile(): Promise<void> {
    try {
      await rm(file, { force: true });
    } catch (error) {
      console.error("auth store: file not removed", { error: readErrorName(error) });
    }
  }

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
      await enqueue(removeFile); // without encryption too — a file from an earlier start must not outlive a sign-out
    },
  };
}
