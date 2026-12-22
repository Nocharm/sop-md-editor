// 언어 탭 · 같은 자리 전환의 순수 규칙 시험 — 탭 차례(영어 먼저), 오갈 다른 언어, URL ?top 읽기, 커서 줄 높이 맞추기, Alt+L 판별, 편집기 주소.
import { describe, expect, it } from "vitest";

import { buildPairsHref, buildSourceHref, buildThreadHref, fitTop, isLangShortcut, orderLangs, parseTop, pickOtherLang } from "./lang-switch-model";

describe("orderLangs", () => {
  it("puts English first whatever order the server sent", () => {
    expect(orderLangs(["ko", "en"])).toEqual(["en", "ko"]);
    expect(orderLangs(["ko"])).toEqual(["ko"]);
    expect(orderLangs([])).toEqual([]);
  });
});

describe("pickOtherLang", () => {
  it("gives the other of two languages and null when there is one", () => {
    expect(pickOtherLang(["en", "ko"], "en")).toBe("ko");
    expect(pickOtherLang(["ko", "en"], "ko")).toBe("en");
    expect(pickOtherLang(["ko"], "ko")).toBeNull();
  });
});

describe("parseTop", () => {
  it("reads only whole numbers from 0 to 10000", () => {
    expect(parseTop("120")).toBe(120);
    expect(parseTop("0")).toBe(0);
    expect(parseTop("10000")).toBe(10000);
    expect(parseTop("10001")).toBeUndefined();
    expect(parseTop("-1")).toBeUndefined();
    expect(parseTop("1e3")).toBeUndefined();
    expect(parseTop("12.5")).toBeUndefined();
    expect(parseTop(" 12")).toBeUndefined();
    expect(parseTop("")).toBeUndefined();
    expect(parseTop(null)).toBeUndefined();
  });
});

describe("fitTop", () => {
  it("keeps the line inside the visible editor, in whole pixels", () => {
    expect(fitTop(120.4, 400, 20)).toBe(120);
    expect(fitTop(-35, 400, 20)).toBe(0); // 위로 굴려 지나간 줄은 맨 위에
    expect(fitTop(512, 400, 20)).toBe(380); // 아래로 벗어난 줄은 맨 아래 줄에
    expect(fitTop(50, 0, 20)).toBe(0); // 높이를 못 잰 편집기
  });
});

describe("isLangShortcut", () => {
  const base = { code: "KeyL", altKey: true, ctrlKey: false, metaKey: false, shiftKey: false };

  it("takes Alt with the L key by its place, whatever character the layout types", () => {
    expect(isLangShortcut(base)).toBe(true); // macOS Option+L(¬) · 한국어 자판(ㅣ)도 code는 KeyL
  });

  it("leaves L alone, other keys and other modifiers", () => {
    expect(isLangShortcut({ ...base, altKey: false })).toBe(false);
    expect(isLangShortcut({ ...base, code: "KeyK" })).toBe(false);
    expect(isLangShortcut({ ...base, ctrlKey: true })).toBe(false);
    expect(isLangShortcut({ ...base, metaKey: true })).toBe(false);
    expect(isLangShortcut({ ...base, shiftKey: true })).toBe(false);
  });
});

describe("buildThreadHref", () => {
  it("opens a language on one comment", () => {
    expect(buildThreadHref(9, 5, "en", 12)).toBe("/documents/9/revisions/5?lang=en&thread=12");
  });
});

describe("buildPairsHref", () => {
  it("opens the side-by-side view, at a block when there is one", () => {
    expect(buildPairsHref("9", 5)).toBe("/documents/9/revisions/5/pairs");
    expect(buildPairsHref("9", 5, "b-x7k2")).toBe("/documents/9/revisions/5/pairs?block=b-x7k2");
  });
});

describe("buildSourceHref", () => {
  it("opens a language at a line, with the height only when there is one", () => {
    expect(buildSourceHref("9", 5, "en", 7, 120)).toBe("/documents/9/revisions/5?lang=en&line=7&top=120");
    expect(buildSourceHref("9", 5, "ko", 0)).toBe("/documents/9/revisions/5?lang=ko&line=0");
  });
});
