// updater-port 시험 — electron-updater를 가짜로 바꿔(vi.mock) 어댑터가 넘기는 것만 본다: 끝낼 때 저절로 깔기는 늘 꺼짐(켤 길도 없음), 내려받기 시작 알림, 받은 사건의 파일 · 알린 판 · 파일 목록, 조용한 설치.
import { beforeEach, describe, expect, it, vi } from "vitest";

import { createElectronUpdaterPort } from "../src/updater-port";

const fake = vi.hoisted(() => {
  const listeners = new Map<string, Array<(...args: unknown[]) => void>>();
  const autoUpdater = {
    autoDownload: false,
    autoInstallOnAppQuit: true, // electron-updater's own default
    logger: {} as unknown,
    feed: null as unknown,
    installs: [] as unknown[][],
    setFeedURL(options: unknown): void {
      autoUpdater.feed = options;
    },
    on(event: string, listener: (...args: unknown[]) => void): unknown {
      listeners.set(event, [...(listeners.get(event) ?? []), listener]);
      return autoUpdater;
    },
    async checkForUpdates(): Promise<unknown> {
      return { isUpdateAvailable: true };
    },
    quitAndInstall(...args: unknown[]): void {
      autoUpdater.installs.push(args);
    },
  };
  return {
    listeners,
    autoUpdater,
    emit(event: string, ...args: unknown[]): void {
      for (const listener of listeners.get(event) ?? []) listener(...args);
    },
  };
});

vi.mock("electron-updater", () => ({ autoUpdater: fake.autoUpdater }));

beforeEach(() => {
  fake.listeners.clear();
  fake.autoUpdater.autoInstallOnAppQuit = true;
  fake.autoUpdater.installs = [];
});

describe("createElectronUpdaterPort", () => {
  it("keeps electron-updater's own install-on-quit off and gives the app no switch for it", () => {
    const port = createElectronUpdaterPort();
    expect(fake.autoUpdater.autoInstallOnAppQuit).toBe(false);
    expect(fake.autoUpdater.autoDownload).toBe(true);
    expect(fake.autoUpdater.logger).toBeNull();
    expect(Object.keys(port).sort()).toEqual(["check", "onAvailable", "onDownloaded", "onError", "quitAndInstall", "setFeedUrl"]);
  });

  it("tells the app as soon as a download starts", () => {
    const port = createElectronUpdaterPort();
    let starts = 0;
    port.onAvailable(() => {
      starts += 1;
    });
    fake.emit("update-available", { version: "0.2.0", files: [], path: "x.exe", sha512: "abc", releaseDate: "2026-12-22T00:00:00.000Z" });
    expect(starts).toBe(1);
  });

  it("passes the downloaded file with the version latest.yml announced and its file list", () => {
    const port = createElectronUpdaterPort();
    const received: unknown[] = [];
    port.onDownloaded((update) => received.push(update));
    fake.emit("update-downloaded", {
      version: "0.2.0",
      files: [{ url: "sop-md-editor-setup-0.2.0.exe", sha512: "abc", size: 3 }],
      path: "sop-md-editor-setup-0.2.0.exe",
      sha512: "abc",
      releaseDate: "2026-12-22T00:00:00.000Z",
      downloadedFile: "C:\\cache\\pending\\sop-md-editor-setup-0.2.0.exe",
    });
    expect(received).toEqual([{ file: "C:\\cache\\pending\\sop-md-editor-setup-0.2.0.exe", version: "0.2.0", files: [{ url: "sop-md-editor-setup-0.2.0.exe", sha512: "abc", size: 3 }], path: "sop-md-editor-setup-0.2.0.exe" }]);
  });

  it("installs silently, and runs the app again only when asked — not for an install on quit", () => {
    const port = createElectronUpdaterPort();
    port.quitAndInstall(true);
    port.quitAndInstall(false);
    expect(fake.autoUpdater.installs).toEqual([
      [true, true],
      [true, false],
    ]);
  });
});
