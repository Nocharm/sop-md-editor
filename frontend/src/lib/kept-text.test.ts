// 저장하지 못해 남긴 글 단위 시험 — 사람 · 판 · 언어마다 한 자리, 여럿이면 새것부터 하나씩만, 로그인한 사람이 바뀌면 앞사람의 것(주인을 모르는 옛 꼴까지)은 지운다, 서버 글과 같으면 보일 것이 없다.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { buildKeptTextKey, forgetKeptTexts, forgetOthersText, forgetText, hasKeptText, keepText, listKeptLangs, listOfferedTexts, readKeptTexts } from "./kept-text";

const KEY = buildKeptTextKey("qa.member", 7, "ko");

beforeEach(() => {
  window.sessionStorage.clear();
  forgetKeptTexts();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("kept text", () => {
  it("has one place per person, revision and language", () => {
    expect(KEY).toBe("smde.keptText.1.qa.member.7.ko");
  });

  it("stays beside a newer one until it is forgotten itself — the newest first, each only once", () => {
    for (const text of ["가!\n", "나!\n", "가!\n"]) expect(keepText(KEY, text)).toBe(true);
    expect(readKeptTexts(KEY)).toEqual(["가!\n", "나!\n"]);
    forgetText(KEY, "가!\n");
    forgetKeptTexts(); // 새로 고쳤다 — 탭의 저장소만 남는다
    expect(readKeptTexts(KEY)).toEqual(["나!\n"]);
    forgetText(KEY, "나!\n");
    expect(Object.keys(window.sessionStorage)).toEqual([]);
  });

  it("is said not to be in the tab when the tab is full, and is still there on another screen of the app", () => {
    keepText(KEY, "가!\n");
    vi.spyOn(console, "warn").mockImplementation(() => {});
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("full", "QuotaExceededError");
    });
    expect(keepText(KEY, "나!\n")).toBe(false);
    expect(readKeptTexts(KEY)).toEqual(["나!\n", "가!\n"]);
    forgetKeptTexts();
    expect(readKeptTexts(KEY)).toEqual(["가!\n"]);
  });

  it("counts for the one who typed it, in whatever revision — also when the tab could not take it", () => {
    const other = buildKeptTextKey("qa.member", 8, "en");
    keepText(other, "가!\n");
    forgetKeptTexts(); // 새로 고쳤다
    expect([hasKeptText("qa.member"), hasKeptText("member")]).toEqual([true, false]);
    forgetText(other, "가!\n");
    expect(hasKeptText("qa.member")).toBe(false);

    vi.spyOn(console, "warn").mockImplementation(() => {});
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("full", "QuotaExceededError");
    });
    keepText(KEY, "나!\n");
    expect([hasKeptText("qa.member"), hasKeptText("member")]).toEqual([true, false]);
  });

  it("is found by the languages of its revision — after the page was loaded again too", () => {
    expect(listKeptLangs("qa.member", 7)).toEqual([]);
    for (const lang of ["ko", "en"] as const) keepText(buildKeptTextKey("qa.member", 7, lang), "가!\n");
    forgetKeptTexts();
    expect(listKeptLangs("qa.member", 7)).toEqual(["en", "ko"]);
    forgetText(KEY, "가!\n");
    expect(listKeptLangs("qa.member", 7)).toEqual(["en"]);
    expect([listKeptLangs("qa.member", 77), listKeptLangs("member", 7)]).toEqual([[], []]);
  });

  it("is given up when it cannot be read, instead of breaking the editor every time", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    window.sessionStorage.setItem(KEY, "{깨진 글");
    expect(readKeptTexts(KEY)).toEqual([]);
    expect(window.sessionStorage.getItem(KEY)).toBeNull();
    expect(warn).toHaveBeenCalledWith(expect.stringContaining("kept text"), { error: "SyntaxError" });
  });

  it("stays for the same person and goes when someone else signs in", () => {
    keepText(KEY, "가!\n");
    keepText(buildKeptTextKey("qa.lead", 7, "ko"), "남의 글\n");
    window.sessionStorage.setItem("smde.keptText.7.ko", "주인을 모르는 옛 꼴");
    forgetOthersText("qa.member");
    expect(Object.keys(window.sessionStorage)).toEqual([KEY]);
    expect(readKeptTexts(buildKeptTextKey("qa.lead", 7, "ko"))).toEqual([]);
    expect(readKeptTexts(KEY)).toEqual(["가!\n"]);
  });

  it("is offered only when it differs from the server text", () => {
    expect(listOfferedTexts([], "가\n")).toEqual([]);
    expect(listOfferedTexts(["가\n"], "가\n")).toEqual([]);
    expect(listOfferedTexts(["가!\n", "가\n", ""], "가\n")).toEqual(["가!\n", ""]);
  });
});
