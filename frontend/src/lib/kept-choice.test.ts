// 이 브라우저에 두는 고름의 시험 — 허용 값 아닌 저장값은 기본값, 고르면 저장하고 <html>에 칠함, 저장소가 막힌 브라우저에서도 죽지 않음, 다른 탭에서 바꾼 것을 따라감. 머리 스크립트도 같은 허용 값으로 첫 그림 전에 칠한다.
import { afterEach, describe, expect, it, vi } from "vitest";

import { accentChoice } from "./accent";
import { cursorFollowChoice, lineNumbersChoice } from "./editor-choices";
import { LOOK_BOOT_SCRIPT } from "./look-boot";
import { langChoice } from "./screen-lang";
import { textSizeChoice } from "./text-size";

const html = document.documentElement;

afterEach(() => {
  vi.restoreAllMocks();
  window.localStorage.clear();
  for (const name of ["lang", "data-accent", "data-text-size"]) html.removeAttribute(name);
});

function blockStorage(method: "getItem" | "setItem") {
  vi.spyOn(Storage.prototype, method).mockImplementation(() => {
    throw new Error("blocked");
  });
}

describe("a kept choice", () => {
  it("keeps the names this app has used so far, so a browser does not forget what was chosen in it", () => {
    expect([langChoice, accentChoice, textSizeChoice, lineNumbersChoice, cursorFollowChoice].map(({ key, fallback }) => [key, fallback])).toEqual([
      ["smde.lang", "en"], ["smde.accent", "indigo"], ["smde.textSize", "normal"], ["smde.lineNumbers", "on"], ["smde.cursorFollow", "on"],
    ]);
  });

  it("stores the choice and paints <html>", () => {
    accentChoice.write("green");
    expect(window.localStorage.getItem("smde.accent")).toBe("green");
    expect(html.dataset.accent).toBe("green");
    expect([accentChoice.read(), accentChoice.readKept()]).toEqual(["green", "green"]);
  });

  it.each([null, "", "teal", "<img>", "Indigo"])("reads the default when %s is stored, and says that nothing was chosen", (value) => {
    if (value !== null) window.localStorage.setItem("smde.accent", value);
    expect([accentChoice.read(), accentChoice.readKept()]).toEqual(["indigo", null]);
  });

  it("reads the default when storage throws (private mode)", () => {
    blockStorage("getItem");
    expect(textSizeChoice.read()).toBe("normal");
  });

  it("still paints when storage refuses to save", () => {
    blockStorage("setItem");
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    expect(() => accentChoice.write("amber")).not.toThrow();
    expect(html.dataset.accent).toBe("amber");
    expect(warn).toHaveBeenCalledTimes(1);
  });

  it("follows another tab while somebody listens", () => {
    const listener = vi.fn();
    const stop = textSizeChoice.subscribe(listener);
    window.localStorage.setItem("smde.textSize", "large"); // 다른 탭이 썼다
    window.dispatchEvent(new StorageEvent("storage", { key: "smde.accent" }));
    expect(listener).not.toHaveBeenCalled();
    window.dispatchEvent(new StorageEvent("storage", { key: "smde.textSize" }));
    expect(listener).toHaveBeenCalledTimes(1);
    expect(html.dataset.textSize).toBe("large");
    stop();
    window.dispatchEvent(new StorageEvent("storage", { key: "smde.textSize" }));
    expect(listener).toHaveBeenCalledTimes(1);
  });
});

describe("LOOK_BOOT_SCRIPT", () => {
  const runBootScript = () => new Function(LOOK_BOOT_SCRIPT)();
  const readPainted = () => [html.lang, html.dataset.accent, html.dataset.textSize];

  it("applies the stored language, colour and size before the first paint", () => {
    window.localStorage.setItem("smde.lang", "ko");
    window.localStorage.setItem("smde.accent", "rose");
    window.localStorage.setItem("smde.textSize", "small");
    runBootScript();
    expect(readPainted()).toEqual(["ko", "rose", "small"]);
  });

  it("applies the defaults for values outside the lists", () => {
    for (const key of ["smde.lang", "smde.accent", "smde.textSize"]) window.localStorage.setItem(key, "<img>");
    runBootScript();
    expect(readPainted()).toEqual(["en", "indigo", "normal"]);
  });

  it("applies the defaults and does not throw when storage throws", () => {
    blockStorage("getItem");
    expect(runBootScript).not.toThrow();
    expect(readPainted()).toEqual(["en", "indigo", "normal"]);
  });
});
