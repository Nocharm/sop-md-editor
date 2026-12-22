// release 스크립트 시험 — 키 만들기 → 서명 → 앱이 쓰는 확인 함수로 왕복, 저장소 안 --out 거절, 이미 있는 개인 키 덮어쓰기 거절, 서명이 .sig로 나감.
import { existsSync, mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

import { afterEach, describe, expect, it } from "vitest";

import { createReleaseKeys } from "../scripts/release-keygen.mjs";
import { signInstaller } from "../scripts/release-sign.mjs";
import { verifyInstallerSignature } from "../src/updater";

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
  it("makes a key pair, signs an installer and the app's check accepts it", () => {
    const out = join(makeTempFolder(), "keys");
    const keys = createReleaseKeys(out);
    if (process.platform !== "win32") expect(statSync(keys.privateKeyFile).mode & 0o777).toBe(0o600);
    const installer = join(makeTempFolder(), "setup.exe");
    writeFileSync(installer, Buffer.from("installer bytes"));
    const signatureFile = signInstaller(keys.privateKeyFile, installer);
    expect(signatureFile).toBe(`${installer}.sig`);
    const signature = readFileSync(signatureFile, "utf8");
    expect(verifyInstallerSignature(readFileSync(installer), signature, keys.publicKeyPem)).toBe(true);
    expect(verifyInstallerSignature(Buffer.from("other"), signature, keys.publicKeyPem)).toBe(false);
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
