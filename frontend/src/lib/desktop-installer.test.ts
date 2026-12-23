// 설치 파일 이름 읽기 시험 — electron-builder가 쓴 목록에서 이 폴더의 .exe 하나만. 화면(HTML)이나 다른 곳을 가리키는 목록이면 없는 것이다.
import { describe, expect, it } from "vitest";

import { readInstallerName } from "./desktop-installer";

describe("readInstallerName", () => {
  it.each([
    ["version: 0.2.0\nfiles:\n  - url: setup-0.2.0.exe\n    size: 1\npath: setup-0.2.0.exe\n", "setup-0.2.0.exe"],
    ["files:\r\n  - url: setup.exe.blockmap\r\n  - url: 'SOP Editor Setup (x64) 1.0.0.exe'\r\n", "SOP Editor Setup (x64) 1.0.0.exe"],
    ['version: 0.1.0\npath: "setup.exe"\n', "setup.exe"],
  ])("reads %j", (feed, name) => {
    expect(readInstallerName(feed)).toBe(name);
  });

  it.each(["", "<!doctype html><p>path: setup.exe</p>", "path: ../setup.exe", "path: http://other.test/setup.exe", "path: a/b.exe", "path: latest.yml", "path: .exe"])("finds none in %j", (feed) => {
    expect(readInstallerName(feed)).toBeNull();
  });
});
