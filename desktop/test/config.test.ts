// config 시험 — 서버 주소 다듬기 · 고르는 차례 · 평문 HTTP를 안전한 곳으로 볼지, 빌드 설정 · 사용자 설정 파일 읽기 쓰기.
import { mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  normalizeServerUrl,
  readAppConfig,
  readUserSettings,
  resolveServerOrigin,
  shouldTreatAsSecure,
  writeUserSettings,
  type AppConfig,
} from "../src/config";

const EMPTY_CONFIG: AppConfig = { serverUrl: null, updatePublicKey: null, updateUrl: null };

let dir: string;

beforeEach(() => {
  dir = mkdtempSync(join(tmpdir(), "smde-config-"));
});

afterEach(() => {
  rmSync(dir, { recursive: true, force: true });
});

describe("normalizeServerUrl", () => {
  it("keeps http(s) origins and drops the trailing slash", () => {
    expect(normalizeServerUrl("http://10.0.0.5:8080/")).toBe("http://10.0.0.5:8080");
    expect(normalizeServerUrl("https://editor.example")).toBe("https://editor.example");
    expect(normalizeServerUrl("  http://10.0.0.5:8080  ")).toBe("http://10.0.0.5:8080");
    expect(normalizeServerUrl("HTTP://Editor.Example:80/")).toBe("http://editor.example");
  });

  it("refuses anything that is not a bare http(s) origin", () => {
    const bad = ["ftp://x", "http://u:p@x", "http://u@x", "http://x/app", "http://x/?a=1", "http://x/#h", "http://x/?", "http://x\\app", "javascript:alert(1)", "file:///C:/x", "http://", "", "   ", 42, null, undefined, {}];
    for (const value of bad) expect(normalizeServerUrl(value), JSON.stringify(value)).toBeNull();
  });
});

describe("resolveServerOrigin", () => {
  const config: AppConfig = { serverUrl: "http://c:3", updatePublicKey: null, updateUrl: null };

  it("takes the user setting first", () => {
    expect(resolveServerOrigin({ settings: { serverUrl: "http://a:1" }, config, env: "http://b:2", isPackaged: false })).toBe("http://a:1");
  });

  it("takes the env only when not packaged", () => {
    expect(resolveServerOrigin({ settings: {}, config, env: "http://b:2", isPackaged: false })).toBe("http://b:2");
    expect(resolveServerOrigin({ settings: {}, config, env: "http://b:2", isPackaged: true })).toBe("http://c:3");
  });

  it("skips broken values and falls through to the build config", () => {
    expect(resolveServerOrigin({ settings: { serverUrl: "http://a/app" }, config, env: "not a url", isPackaged: false })).toBe("http://c:3");
  });

  it("gives null when nothing usable is set", () => {
    expect(resolveServerOrigin({ settings: {}, config: EMPTY_CONFIG, env: undefined, isPackaged: true })).toBeNull();
  });
});

describe("shouldTreatAsSecure", () => {
  it("is true only for plain http on a non-loopback host", () => {
    expect(shouldTreatAsSecure("http://10.0.0.5:8080")).toBe(true);
    expect(shouldTreatAsSecure("http://localhost:3787")).toBe(false);
    expect(shouldTreatAsSecure("http://127.0.0.1:3787")).toBe(false);
    expect(shouldTreatAsSecure("http://[::1]:3787")).toBe(false);
    expect(shouldTreatAsSecure("https://x")).toBe(false);
    expect(shouldTreatAsSecure("not a url")).toBe(false);
  });
});

describe("readAppConfig", () => {
  it("reads the three values", () => {
    const file = join(dir, "app-config.json");
    writeFileSync(file, JSON.stringify({ serverUrl: "http://10.0.0.5:8080", updatePublicKey: "-----BEGIN PUBLIC KEY-----", updateUrl: "http://10.0.0.5:8080/desktop/" }));
    expect(readAppConfig(file)).toEqual({ serverUrl: "http://10.0.0.5:8080", updatePublicKey: "-----BEGIN PUBLIC KEY-----", updateUrl: "http://10.0.0.5:8080/desktop/" });
  });

  it("gives all null for a missing file, broken JSON or a wrong shape", () => {
    const broken = join(dir, "broken.json");
    writeFileSync(broken, "{ not json");
    const wrong = join(dir, "wrong.json");
    writeFileSync(wrong, JSON.stringify({ serverUrl: 42 }));
    const list = join(dir, "list.json");
    writeFileSync(list, JSON.stringify(["http://10.0.0.5:8080"]));
    for (const file of [join(dir, "missing.json"), broken, wrong, list]) expect(readAppConfig(file), file).toEqual(EMPTY_CONFIG);
  });

  it("logs only the error class, never the path or the content", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const file = join(dir, "secret-folder", "app-config.json");
    writeUserSettings(file, {});
    writeFileSync(file, '{ "serverUrl": "http://10.0.0.5:8080", oops');
    readAppConfig(file);
    const logged = JSON.stringify(warn.mock.calls);
    expect(logged).toContain("SyntaxError");
    expect(logged).not.toContain("secret-folder");
    expect(logged).not.toContain("10.0.0.5");
    warn.mockRestore();
  });

  it("treats missing keys as null", () => {
    const file = join(dir, "partial.json");
    writeFileSync(file, JSON.stringify({ serverUrl: "http://10.0.0.5:8080" }));
    expect(readAppConfig(file)).toEqual({ ...EMPTY_CONFIG, serverUrl: "http://10.0.0.5:8080" });
  });
});

describe("user settings", () => {
  it("round-trips through the file and leaves no temporary file", () => {
    const file = join(dir, "nested", "settings.json");
    writeUserSettings(file, { serverUrl: "http://10.0.0.5:8080" });
    expect(readUserSettings(file)).toEqual({ serverUrl: "http://10.0.0.5:8080" });
    expect(readdirSync(join(dir, "nested"))).toEqual(["settings.json"]);
  });

  it("replaces the old settings", () => {
    const file = join(dir, "settings.json");
    writeUserSettings(file, { serverUrl: "http://10.0.0.5:8080" });
    writeUserSettings(file, { serverUrl: "http://10.0.0.6:8080" });
    expect(JSON.parse(readFileSync(file, "utf8"))).toEqual({ serverUrl: "http://10.0.0.6:8080" });
  });

  it("starts empty when the file is missing, broken or the wrong shape", () => {
    const broken = join(dir, "broken.json");
    writeFileSync(broken, "nope");
    const wrong = join(dir, "wrong.json");
    writeFileSync(wrong, JSON.stringify({ serverUrl: ["http://10.0.0.5:8080"] }));
    for (const file of [join(dir, "missing.json"), broken, wrong]) expect(readUserSettings(file), file).toEqual({});
  });
});
