// 빌드 설정 시험 — package.json의 electron-builder 설정: appId는 앱의 APP_ID와 같고, 사용자별 NSIS · 업데이트 피드 · 퓨즈 · 필요한 파일이 있고, electron-builder 스키마에 맞는다.
import { readFileSync } from "node:fs";
import { join } from "node:path";

import Ajv from "ajv";
import { describe, expect, it } from "vitest";

import { APP_ID } from "../src/config";

const root = join(__dirname, "..");
const pkg = JSON.parse(readFileSync(join(root, "package.json"), "utf8")) as { name: string; version: string; productName: string; main: string; dependencies: Record<string, string>; devDependencies: Record<string, string>; scripts: Record<string, string>; build: Record<string, unknown> };

describe("electron-builder config", () => {
  it("uses the app's AppUserModelID as appId and builds a per-user one-click NSIS installer", () => {
    expect(pkg.build.appId).toBe(APP_ID);
    expect(pkg.build.productName).toBe(pkg.productName);
    expect(pkg.build.nsis).toMatchObject({ oneClick: true, perMachine: false, allowElevation: false, deleteAppDataOnUninstall: true });
    expect(pkg.build.win).toMatchObject({ target: [{ target: "nsis", arch: ["x64"] }], icon: "assets/icon.ico" });
    expect(pkg.build.publish).toMatchObject({ provider: "generic" });
    expect(pkg.build.artifactName).toBe("sop-md-editor-setup-${version}.${ext}");
  });

  it("packs the compiled app, pages and icon, and copies the build config next to the app", () => {
    const files = pkg.build.files as string[];
    expect(files).toEqual(expect.arrayContaining(["dist/**", "pages/**", "assets/icon.png", "package.json"]));
    expect(pkg.main).toBe("dist/main.js");
    expect(pkg.build.extraResources).toEqual([{ from: "build/app-config.json", to: "app-config.json" }]);
  });

  it("turns off RunAsNode, NODE_OPTIONS and --inspect, and turns on cookie encryption, asar integrity and asar-only loading", () => {
    expect(pkg.build.electronFuses).toEqual({
      runAsNode: false,
      enableNodeOptionsEnvironmentVariable: false,
      enableNodeCliInspectArguments: false,
      enableCookieEncryption: true,
      enableEmbeddedAsarIntegrityValidation: true,
      onlyLoadAppFromAsar: true,
    });
  });

  it("pins every dependency to an exact version", () => {
    for (const [name, version] of [...Object.entries(pkg.dependencies), ...Object.entries(pkg.devDependencies)]) expect(version, name).toMatch(/^\d+\.\d+\.\d+$/);
    expect(Object.keys(pkg.dependencies)).toEqual(["electron-updater"]);
  });

  it("has the scripts of the plan", () => {
    for (const name of ["icons", "config", "dist:win", "release:keygen", "release:sign"]) expect(pkg.scripts[name], name).toBeTruthy();
    expect(pkg.scripts["dist:win"]).toBe("npm run build && npm run config && electron-builder --win nsis --x64 --publish never");
  });

  it("matches the electron-builder schema (a typo in a key would otherwise show only at packaging)", () => {
    const schema = JSON.parse(readFileSync(join(root, "node_modules", "app-builder-lib", "scheme.json"), "utf8")) as object;
    const ajv = new Ajv({ allErrors: true, strict: false });
    const validate = ajv.compile(schema);
    expect(validate(pkg.build), JSON.stringify(validate.errors)).toBe(true);
  });
});
