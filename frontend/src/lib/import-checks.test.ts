// "봄" 표시 시험 — 이 브라우저에 며칠이고 남고, 사람과 들여오기마다 따로이며, 문서 글을 담지 않는다. 저장소가 막혔거나 깨진 글이어도 화면은 돈다.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { buildChecksKey, buildCheckId, countSeenMust, forgetImportChecks, forgetKeptImportChecks, readImportChecks, setImportCheck } from "./import-checks";

const KEY = buildChecksKey("qa.member", 7);

beforeEach(() => {
  window.localStorage.clear();
  forgetKeptImportChecks();
});

afterEach(() => vi.restoreAllMocks());

describe("import checks", () => {
  it("keeps what was seen for each person and each import, and only numbers, codes and markers", () => {
    const id = buildCheckId({ level: "must", code: "text_lost", lang: "ko", block_id: "b-aaaa" }, 2);
    setImportCheck(KEY, id, true);
    forgetKeptImportChecks(); // 내일 다시 연 화면
    expect([...readImportChecks(KEY)]).toEqual(["must.2.text_lost.ko.b-aaaa"]);
    expect(readImportChecks(buildChecksKey("prod.member", 7)).size).toBe(0);
    expect(readImportChecks(buildChecksKey("qa.member", 8)).size).toBe(0);
    expect(window.localStorage.getItem(KEY)).toBe('["must.2.text_lost.ko.b-aaaa"]');
    setImportCheck(KEY, id, false);
    expect(readImportChecks(KEY).size).toBe(0);
  });

  it("gives the same set back while nothing changed — the screen draws again only when it did", () => {
    setImportCheck(KEY, "1.a.-.-", true);
    expect(readImportChecks(KEY)).toBe(readImportChecks(KEY));
    window.localStorage.setItem(KEY, '["1.a.-.-","2.b.-.-"]'); // 다른 탭
    expect(readImportChecks(KEY).has("2.b.-.-")).toBe(true);
  });

  it("goes on with what this screen knows when the storage is broken or refuses to write", () => {
    window.localStorage.setItem(KEY, "{not json");
    expect(readImportChecks(KEY).size).toBe(0);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("full", "QuotaExceededError");
    });
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    setImportCheck(KEY, "1.a.-.-", true);
    expect(readImportChecks(KEY).has("1.a.-.-")).toBe(true);
    expect(warn).toHaveBeenCalledWith("import checks: could not be kept in this browser", { error: "QuotaExceededError" });
  });

  it("counts what must be checked among what was seen, without the report", () => {
    setImportCheck(KEY, buildCheckId({ level: "must", code: "text_lost", lang: "ko", block_id: "b-aaaa" }, 1), true);
    setImportCheck(KEY, buildCheckId({ level: "note", code: "toc_dropped", lang: null, block_id: null }, 0), true);
    expect(countSeenMust(readImportChecks(KEY))).toBe(1);
  });

  it("forgets the import once it is finished", () => {
    setImportCheck(KEY, "1.a.-.-", true);
    forgetImportChecks(KEY);
    expect(window.localStorage.getItem(KEY)).toBeNull();
    expect(readImportChecks(KEY).size).toBe(0);
  });
});
