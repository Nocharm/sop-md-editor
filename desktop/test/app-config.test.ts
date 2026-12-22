// app-config 시험 — 빌드 env → 빌드 설정: 빈 env는 모두 null, 주소 다듬기, 공개 키 PEM 확인(개인 키 · ML-DSA-87 아닌 종류 거절), 업데이트 주소 기본값.
import { generateKeyPairSync } from "node:crypto";

import { describe, expect, it } from "vitest";

import { buildAppConfig } from "../scripts/app-config.mjs";

const pair = generateKeyPairSync("ml-dsa-87");
const PUBLIC_PEM = pair.publicKey.export({ type: "spki", format: "pem" }).toString();
const PRIVATE_PEM = pair.privateKey.export({ type: "pkcs8", format: "pem" }).toString();

describe("buildAppConfig", () => {
  it("gives all null for an empty environment", () => {
    expect(buildAppConfig({})).toEqual({ serverUrl: null, updatePublicKey: null, updateUrl: null });
    expect(buildAppConfig({ SMDE_SERVER_URL: " ", SMDE_UPDATE_PUBLIC_KEY: "", SMDE_UPDATE_URL: "" })).toEqual({ serverUrl: null, updatePublicKey: null, updateUrl: null });
  });

  it("tidies the server address and defaults the feed to <server>/desktop/", () => {
    const config = buildAppConfig({ SMDE_SERVER_URL: "http://10.0.0.5:8080/" });
    expect(config.serverUrl).toBe("http://10.0.0.5:8080");
    expect(config.updateUrl).toBe("http://10.0.0.5:8080/desktop/");
  });

  it("throws for a server address the app would refuse", () => {
    expect(() => buildAppConfig({ SMDE_SERVER_URL: "10.0.0.5" })).toThrow(/SMDE_SERVER_URL/);
    expect(() => buildAppConfig({ SMDE_SERVER_URL: "http://10.0.0.5:8080/app" })).toThrow(/SMDE_SERVER_URL/);
  });

  it("takes a PEM public key as text, with literal backslash-n, or as a file path", () => {
    expect(buildAppConfig({ SMDE_UPDATE_PUBLIC_KEY: PUBLIC_PEM }).updatePublicKey).toBe(PUBLIC_PEM);
    expect(buildAppConfig({ SMDE_UPDATE_PUBLIC_KEY: PUBLIC_PEM.trim().replaceAll("\n", "\\n") }).updatePublicKey).toBe(PUBLIC_PEM);
    expect(buildAppConfig({ SMDE_UPDATE_PUBLIC_KEY: "keys/public.pem" }, { readText: (path) => (path === "keys/public.pem" ? PUBLIC_PEM : "") }).updatePublicKey).toBe(PUBLIC_PEM);
  });

  it("throws for a key that is not a PEM public ML-DSA-87 key — a private key above all, and the Ed25519 keys of before (W10)", () => {
    expect(() => buildAppConfig({ SMDE_UPDATE_PUBLIC_KEY: "not a key" }, { readText: () => "not a key" })).toThrow(/SMDE_UPDATE_PUBLIC_KEY/);
    expect(() => buildAppConfig({ SMDE_UPDATE_PUBLIC_KEY: PRIVATE_PEM })).toThrow(/private key/);
    const rsa = generateKeyPairSync("rsa", { modulusLength: 2048 }).publicKey.export({ type: "spki", format: "pem" }).toString();
    expect(() => buildAppConfig({ SMDE_UPDATE_PUBLIC_KEY: rsa })).toThrow(/ML-DSA-87/);
    const ed25519 = generateKeyPairSync("ed25519").publicKey.export({ type: "spki", format: "pem" }).toString();
    expect(() => buildAppConfig({ SMDE_UPDATE_PUBLIC_KEY: ed25519 })).toThrow(/ML-DSA-87/);
  });

  it("uses its own feed address when given and refuses a bad one", () => {
    expect(buildAppConfig({ SMDE_SERVER_URL: "http://10.0.0.5:8080", SMDE_UPDATE_URL: "https://files.example/sop" }).updateUrl).toBe("https://files.example/sop/");
    expect(() => buildAppConfig({ SMDE_UPDATE_URL: "ftp://x/" })).toThrow(/SMDE_UPDATE_URL/);
    expect(() => buildAppConfig({ SMDE_UPDATE_URL: "http://u:p@x/" })).toThrow(/SMDE_UPDATE_URL/);
  });
});
