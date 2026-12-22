// auth-store 시험 — 로그인 보관(DPAPI 자리에 가짜 암호기): 왕복 · 다시 열기 · 파일에 평문 없음 · 암호화를 못 쓰면 메모리만 · 깨진 파일 · 한도 · 동시 쓰기.
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AUTH_STORE_LIMITS, createSafeStorageEncryptor, openAuthStore, type Encryptor } from "../src/auth-store";

const FAKE_HEADER = "FAKE-CIPHER:";

/** Stands in for DPAPI: reverses the text behind a header — the stored file must not contain the plain value */
function createFakeEncryptor(options: { isAvailable?: boolean; encryptDelays?: number[] } = {}): Encryptor & { encryptCalls: number } {
  const delays = [...(options.encryptDelays ?? [])];
  const encryptor = {
    encryptCalls: 0,
    async isAvailable() {
      return options.isAvailable ?? true;
    },
    async encrypt(plain: string) {
      encryptor.encryptCalls += 1;
      const delay = delays.shift() ?? 0;
      if (delay > 0) await new Promise((resolve) => setTimeout(resolve, delay));
      return sealFake(plain);
    },
    async decrypt(data: Buffer) {
      const text = data.toString("utf8");
      if (!text.startsWith(FAKE_HEADER)) throw new TypeError("not ours");
      return [...text.slice(FAKE_HEADER.length)].reverse().join("");
    },
  };
  return encryptor;
}

function sealFake(plain: string): Buffer {
  return Buffer.from(FAKE_HEADER + [...plain].reverse().join(""), "utf8");
}

const USER_KEY = "user:http://10.0.0.6:8080/realms/ai-portal:sop-md-editor-frontend";
const USER_VALUE = JSON.stringify({ access_token: "access-SECRET-1", refresh_token: "refresh-SECRET-2", token_type: "Bearer" });

let dir: string;
let file: string;

beforeEach(() => {
  dir = mkdtempSync(join(tmpdir(), "smde-auth-"));
  file = join(dir, "auth-store.bin");
});

afterEach(() => {
  rmSync(dir, { recursive: true, force: true });
});

describe("openAuthStore", () => {
  it("keeps values and reads them back after a reopen", async () => {
    const store = await openAuthStore(file, createFakeEncryptor());
    expect(store.persistent).toBe(true);
    await store.set(USER_KEY, USER_VALUE);
    expect(await store.get(USER_KEY)).toBe(USER_VALUE);
    expect(await store.getAllKeys()).toEqual([USER_KEY]);
    expect(await store.entries()).toEqual([[USER_KEY, USER_VALUE]]);

    const reopened = await openAuthStore(file, createFakeEncryptor());
    expect(await reopened.get(USER_KEY)).toBe(USER_VALUE);
    expect(await reopened.get("missing")).toBeNull();
  });

  it("writes only ciphertext to the file", async () => {
    const store = await openAuthStore(file, createFakeEncryptor());
    await store.set(USER_KEY, USER_VALUE);
    const raw = readFileSync(file).toString("utf8");
    for (const plain of ["access-SECRET-1", "refresh-SECRET-2", "realms/ai-portal", "sop-md-editor-frontend"]) expect(raw).not.toContain(plain);
  });

  it("removes one value and clears everything, the file too", async () => {
    const store = await openAuthStore(file, createFakeEncryptor());
    await store.set(USER_KEY, USER_VALUE);
    await store.set("other", "x");
    expect(await store.remove(USER_KEY)).toBe(USER_VALUE);
    expect(await store.remove(USER_KEY)).toBeNull();
    expect(await (await openAuthStore(file, createFakeEncryptor())).getAllKeys()).toEqual(["other"]);
    await store.clear();
    expect(await store.getAllKeys()).toEqual([]);
    expect(existsSync(file)).toBe(false);
  });

  it("keeps values in memory only, and writes no file, when encryption is unavailable", async () => {
    const store = await openAuthStore(file, createFakeEncryptor({ isAvailable: false }));
    expect(store.persistent).toBe(false);
    await store.set(USER_KEY, USER_VALUE);
    expect(await store.get(USER_KEY)).toBe(USER_VALUE);
    expect(existsSync(file)).toBe(false);
  });

  it("treats a failing availability check as unavailable", async () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    const encryptor = createFakeEncryptor();
    const store = await openAuthStore(file, {
      ...encryptor,
      isAvailable: async () => {
        throw new Error("keychain locked");
      },
    });
    expect(store.persistent).toBe(false);
    await store.set(USER_KEY, USER_VALUE);
    expect(existsSync(file)).toBe(false);
    vi.restoreAllMocks();
  });

  it("starts empty on a file it cannot read, says so without the content, and the next write replaces it", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const garbage = [
      Buffer.from("not a store"), // does not decrypt
      Buffer.alloc(0),
      sealFake('{"version":1,"entries":[["broken-SECRET"'), // decrypts, not JSON
      sealFake(JSON.stringify({ version: 1, entries: [["a", 5]] })), // JSON, not the shape
      sealFake(JSON.stringify({ version: 1, entries: { a: "1" } })),
      sealFake(JSON.stringify({ version: 2, entries: [["a", "1"]] })), // a format this build does not know
      sealFake(JSON.stringify({ version: 1, entries: [["k".repeat(AUTH_STORE_LIMITS.keyLength + 1), "1"]] })),
    ];
    for (const sealed of garbage) {
      writeFileSync(file, sealed);
      const store = await openAuthStore(file, createFakeEncryptor());
      expect(await store.getAllKeys()).toEqual([]);
      await store.set("a", "1");
      expect(await (await openAuthStore(file, createFakeEncryptor())).get("a")).toBe("1");
    }
    expect(warn).toHaveBeenCalled();
    expect(JSON.stringify(warn.mock.calls)).not.toContain("SECRET");
    vi.restoreAllMocks();
  });

  it("starts empty without a word when there is no file yet", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const store = await openAuthStore(file, createFakeEncryptor());
    expect(await store.getAllKeys()).toEqual([]);
    expect(warn).not.toHaveBeenCalled();
    vi.restoreAllMocks();
  });

  it("removes an old file on clear even when encryption is unavailable now", async () => {
    const first = await openAuthStore(file, createFakeEncryptor());
    await first.set(USER_KEY, USER_VALUE);
    const locked = await openAuthStore(file, createFakeEncryptor({ isAvailable: false }));
    await locked.clear();
    expect(existsSync(file)).toBe(false);
  });

  it("refuses keys, values and entry counts over the limits", async () => {
    const store = await openAuthStore(file, createFakeEncryptor());
    await expect(store.set("k".repeat(AUTH_STORE_LIMITS.keyLength + 1), "v")).rejects.toThrow(RangeError);
    await expect(store.set("", "v")).rejects.toThrow(RangeError);
    await expect(store.set("big", "가".repeat(Math.floor(AUTH_STORE_LIMITS.valueBytes / 3) + 1))).rejects.toThrow(RangeError);
    await store.set("k".repeat(AUTH_STORE_LIMITS.keyLength), "v".repeat(AUTH_STORE_LIMITS.valueBytes));
    for (let index = 1; index < AUTH_STORE_LIMITS.entries; index += 1) await store.set(`key-${index}`, "v");
    await expect(store.set("one-too-many", "v")).rejects.toThrow(RangeError);
    await store.set("key-1", "changed"); // replacing an entry is not a new one
    expect(await store.getAllKeys()).toHaveLength(AUTH_STORE_LIMITS.entries);
  });

  it("keeps both of two writes that were not awaited one after the other", async () => {
    const encryptor = createFakeEncryptor({ encryptDelays: [30, 0, 0] });
    const store = await openAuthStore(file, encryptor);
    await Promise.all([store.set("a", "1"), store.set("b", "2")]);
    const reopened = await openAuthStore(file, createFakeEncryptor());
    expect(await reopened.get("a")).toBe("1");
    expect(await reopened.get("b")).toBe("2");
  });

  it("keeps the memory value when the file cannot be written, and says so by class name only", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const encryptor = createFakeEncryptor();
    const store = await openAuthStore(file, {
      ...encryptor,
      encrypt: async () => {
        throw new TypeError("refresh-SECRET-2 could not be encrypted");
      },
    });
    await store.set(USER_KEY, USER_VALUE);
    expect(await store.get(USER_KEY)).toBe(USER_VALUE);
    const logged = JSON.stringify(warn.mock.calls);
    expect(logged).toContain("TypeError");
    expect(logged).not.toContain("SECRET");
    vi.restoreAllMocks();
  });
});

describe("createSafeStorageEncryptor", () => {
  it("uses the asynchronous safeStorage calls", async () => {
    const safeStorage = {
      isAsyncEncryptionAvailable: vi.fn(async () => true),
      encryptStringAsync: vi.fn(async (plain: string) => Buffer.from(`enc:${plain}`)),
      decryptStringAsync: vi.fn(async (data: Buffer) => ({ result: data.toString().slice(4), shouldReEncrypt: false })),
    };
    const encryptor = createSafeStorageEncryptor(safeStorage);
    expect(await encryptor.isAvailable()).toBe(true);
    const sealed = await encryptor.encrypt("text");
    expect(await encryptor.decrypt(sealed)).toBe("text");
    expect(safeStorage.encryptStringAsync).toHaveBeenCalledWith("text");
  });
});
