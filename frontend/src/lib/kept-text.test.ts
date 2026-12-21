// 다시 로그인 전 남긴 글 단위 시험 — 판 · 언어마다 sessionStorage 열쇠 하나, 저장소가 막히면 남기지 못했다고 알린다, 서버 글과 같으면 보일 것이 없다.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { buildKeptTextKey, keepText, pickOfferedText, readKeptText, removeKeptText } from "./kept-text";

beforeEach(() => {
  window.sessionStorage.clear();
});

afterEach(() => {
  vi.restoreAllMocks();
  window.sessionStorage.clear();
});

describe("kept text", () => {
  it("keeps one text per revision and language under smde.keptText.<revision>.<lang>", () => {
    expect(buildKeptTextKey(7, "ko")).toBe("smde.keptText.7.ko");
    expect(keepText(7, "ko", "가!\n")).toBe(true);
    expect(keepText(7, "en", "A!\n")).toBe(true);

    expect(window.sessionStorage.getItem("smde.keptText.7.ko")).toBe("가!\n");
    expect(readKeptText(7, "ko")).toBe("가!\n");
    expect(readKeptText(7, "en")).toBe("A!\n");
    expect(readKeptText(8, "ko")).toBeNull();

    removeKeptText(7, "ko");
    expect(readKeptText(7, "ko")).toBeNull();
    expect(readKeptText(7, "en")).toBe("A!\n");
  });

  it("says so when the tab cannot keep the text (storage full or blocked)", () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("full", "QuotaExceededError");
    });
    expect(keepText(7, "ko", "가!\n")).toBe(false);
    expect(console.warn).toHaveBeenCalledWith(expect.stringContaining("kept text"), { error: "QuotaExceededError" });
  });

  it("offers a kept text only when it differs from the server text", () => {
    expect(pickOfferedText(null, "가\n")).toBeNull();
    expect(pickOfferedText("가\n", "가\n")).toBeNull();
    expect(pickOfferedText("가!\n", "가\n")).toBe("가!\n");
    expect(pickOfferedText("", "가\n")).toBe("");
  });
});
