// release 스크립트 시험 — 키 만들기 → 설치 파일 이름 · 판 · 해시 매니페스트 서명 → 앱이 쓰는 확인 함수로 왕복, 판은 --version 아니면 파일 이름에서(없거나 어긋나면 거절), 명령줄 읽기, 저장소 안 --out 거절, 이미 있는 개인 키 덮어쓰기 거절, 서명이 .sig로 나감.
import { createPublicKey, generateKeyPairSync } from "node:crypto";
import { existsSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { afterEach, describe, expect, it } from "vitest";

import { createReleaseKeys } from "../scripts/release-keygen.mjs";
import { parseSignArguments, signInstaller } from "../scripts/release-sign.mjs";
import { verifyUpdateSignature } from "../src/updater";

const folders: string[] = [];

function makeTempFolder(): string {
  const folder = mkdtempSync(join(tmpdir(), "smde-release-"));
  folders.push(folder);
  return folder;
}

afterEach(() => {
  for (const folder of folders.splice(0)) rmSync(folder, { recursive: true, force: true });
});

describe("release scripts", () => {
  it("makes a key pair, signs a manifest of the installer's name, version and hash, and the app's check accepts it", () => {
    const out = join(makeTempFolder(), "keys");
    const keys = createReleaseKeys(out);
    if (process.platform !== "win32") expect(statSync(keys.privateKeyFile).mode & 0o777).toBe(0o600);
    const installer = join(makeTempFolder(), "sop-md-editor-setup-0.2.0.exe");
    writeFileSync(installer, Buffer.from("installer bytes"));
    const signatureFile = signInstaller(keys.privateKeyFile, installer);
    expect(signatureFile).toBe(`${installer}.sig`);
    const signature = readFileSync(signatureFile, "utf8");
    const facts = { fileName: "sop-md-editor-setup-0.2.0.exe", version: "0.2.0", data: readFileSync(installer) };
    expect(verifyUpdateSignature(signature, facts, keys.publicKeyPem)).toMatchObject({ isValid: true, manifest: { format: 1, file: facts.fileName, version: "0.2.0" } });
    expect(verifyUpdateSignature(signature, { ...facts, data: Buffer.from("other") }, keys.publicKeyPem)).toEqual({ isValid: false, reason: "hash" });
    expect(verifyUpdateSignature(signature, { ...facts, version: "0.1.0" }, keys.publicKeyPem)).toEqual({ isValid: false, reason: "version" });
    expect(verifyUpdateSignature(signature, { ...facts, fileName: "sop-md-editor-setup-0.1.0.exe" }, keys.publicKeyPem)).toEqual({ isValid: false, reason: "name" });
  });

  it("makes an ML-DSA-87 key pair and will not sign with an Ed25519 key (W10, 2026-12-22)", () => {
    const keys = createReleaseKeys(join(makeTempFolder(), "keys"));
    expect(createPublicKey(keys.publicKeyPem).asymmetricKeyType).toBe("ml-dsa-87");
    const edKey = join(makeTempFolder(), "ed25519.pem");
    writeFileSync(edKey, generateKeyPairSync("ed25519").privateKey.export({ type: "pkcs8", format: "pem" }));
    const installer = join(makeTempFolder(), "sop-md-editor-setup-0.2.0.exe");
    writeFileSync(installer, "x");
    expect(() => signInstaller(edKey, installer)).toThrow(/ML-DSA-87/);
    expect(existsSync(`${installer}.sig`)).toBe(false);
  });

  it("takes the version from --version, else from the file name, and refuses a missing, malformed or contradicting one", () => {
    const keys = createReleaseKeys(join(makeTempFolder(), "keys"));
    const folder = makeTempFolder();
    const renamed = join(folder, "setup.exe");
    writeFileSync(renamed, "x");
    expect(() => signInstaller(keys.privateKeyFile, renamed)).toThrow(/--version/);
    expect(existsSync(`${renamed}.sig`)).toBe(false);
    const signed = signInstaller(keys.privateKeyFile, renamed, { version: "1.2.3" });
    expect(verifyUpdateSignature(readFileSync(signed, "utf8"), { fileName: "setup.exe", version: "1.2.3", data: Buffer.from("x") }, keys.publicKeyPem).isValid).toBe(true);
    const named = join(folder, "sop-md-editor-setup-1.2.4.exe");
    writeFileSync(named, "y");
    expect(() => signInstaller(keys.privateKeyFile, named, { version: "1.2.3" })).toThrow(/does not match/);
    const badName = join(folder, "sop-md-editor-setup-1.2.exe");
    writeFileSync(badName, "z");
    for (const [installer, options] of [[renamed, { version: "1.2" }], [renamed, { version: "v1.2.3" }], [renamed, { version: "1.2.3-beta.1" }], [badName, {}]] as const) {
      expect(() => signInstaller(keys.privateKeyFile, installer, options)).toThrow(/x\.y\.z/);
    }
    expect(existsSync(`${named}.sig`)).toBe(false);
    expect(existsSync(`${badName}.sig`)).toBe(false);
  });

  it("reads --key, --version and the installer from the command line in any order", () => {
    expect(parseSignArguments(["--key", "k.pem", "--version", "1.2.3", "a.exe"])).toEqual({ key: "k.pem", version: "1.2.3", installer: "a.exe" });
    expect(parseSignArguments(["a.exe", "--key", "k.pem"])).toEqual({ key: "k.pem", version: undefined, installer: "a.exe" });
    expect(parseSignArguments(["--version", "1.2.3", "--key", "k.pem", "a.exe"])).toEqual({ key: "k.pem", version: "1.2.3", installer: "a.exe" });
    for (const argv of [[], ["--key", "k.pem"], ["a.exe"], ["--key"], ["--key", "k.pem", "--version"], ["--key", "k.pem", "a.exe", "b.exe"], ["--key", "k.pem", "--bogus", "a.exe"], ["--key", "k.pem", "--key", "l.pem", "a.exe"]]) {
      expect(parseSignArguments(argv)).toBeNull();
    }
  });

  it("refuses an output folder inside this repository and makes nothing there", () => {
    const inside = join(__dirname, "..", "..", "smde-keys-should-not-exist");
    expect(() => createReleaseKeys(inside)).toThrow(/inside this repository/);
    expect(existsSync(inside)).toBe(false);
    expect(() => createReleaseKeys(join(__dirname, "keys"))).toThrow(/inside this repository/);
  });

  it("does not replace a private key that already exists", () => {
    const out = join(makeTempFolder(), "keys");
    const first = createReleaseKeys(out);
    const before = readFileSync(first.privateKeyFile, "utf8");
    expect(() => createReleaseKeys(out)).toThrow(/already there/);
    expect(readFileSync(first.privateKeyFile, "utf8")).toBe(before);
  });

  it("refuses a file that is not a private key", () => {
    const folder = makeTempFolder();
    const notKey = join(folder, "k.pem");
    const installer = join(folder, "setup.exe");
    writeFileSync(notKey, "nope");
    writeFileSync(installer, "x");
    expect(() => signInstaller(notKey, installer)).toThrow(/PEM private key/);
    expect(existsSync(`${installer}.sig`)).toBe(false);
  });
});
