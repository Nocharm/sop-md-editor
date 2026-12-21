// 포인트 색 시험 — 허용 값 아닌 저장값은 기본(indigo), 고르면 저장 · <html data-accent>, 저장소가 막힌 브라우저에서도 죽지 않음, 머리 스크립트도 같은 허용 값.
import { afterEach, describe, expect, it, vi } from "vitest";

import { ACCENT_BOOT_SCRIPT, ACCENT_STORAGE_KEY, normalizeAccent, readAccent, writeAccent } from "./accent";

afterEach(() => {
  vi.restoreAllMocks();
  window.localStorage.clear();
  delete document.documentElement.dataset.accent;
});

describe("normalizeAccent", () => {
  it("keeps an allowed id", () => {
    expect(normalizeAccent("rose")).toBe("rose");
  });

  it.each([null, "", "purple", "<img>", "Indigo"])("falls back to indigo for %s", (value) => {
    expect(normalizeAccent(value)).toBe("indigo");
  });
});

describe("readAccent · writeAccent", () => {
  it("stores the choice and sets <html data-accent>", () => {
    writeAccent("green");
    expect(window.localStorage.getItem(ACCENT_STORAGE_KEY)).toBe("green");
    expect(document.documentElement.dataset.accent).toBe("green");
    expect(readAccent()).toBe("green");
  });

  it("reads indigo when the stored value is unknown", () => {
    window.localStorage.setItem(ACCENT_STORAGE_KEY, "teal");
    expect(readAccent()).toBe("indigo");
  });

  it("reads indigo when storage throws (private mode)", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(readAccent()).toBe("indigo");
  });

  it("still paints the colour when storage refuses to save", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(() => writeAccent("amber")).not.toThrow();
    expect(document.documentElement.dataset.accent).toBe("amber");
  });
});

describe("ACCENT_BOOT_SCRIPT", () => {
  function runBootScript() {
    new Function(ACCENT_BOOT_SCRIPT)();
  }

  it("applies the stored accent before the first paint", () => {
    window.localStorage.setItem(ACCENT_STORAGE_KEY, "rose");
    runBootScript();
    expect(document.documentElement.dataset.accent).toBe("rose");
  });

  it("applies indigo for a value outside the list", () => {
    window.localStorage.setItem(ACCENT_STORAGE_KEY, "<img>");
    runBootScript();
    expect(document.documentElement.dataset.accent).toBe("indigo");
  });

  it("applies indigo and does not throw when storage throws", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(runBootScript).not.toThrow();
    expect(document.documentElement.dataset.accent).toBe("indigo");
  });
});
