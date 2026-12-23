// 대조하며 본 것의 시험 — 표시와 연 언어의 version이 이 브라우저에 며칠이고 남고, 사람과 들여오기마다 따로이며, 문서 글을 담지 않는다. 저장소가 막혔거나 깨진 글이어도 화면은 돈다.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { buildChecksKey, buildCheckId, countSeenMust, forgetImportChecks, forgetKeptImportChecks, readImportSeen, setImportCheck, setSeenVersion } from "./import-checks";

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
    setSeenVersion(KEY, "en", 4);
    forgetKeptImportChecks(); // 내일 다시 연 화면
    expect([...readImportSeen(KEY).marks]).toEqual(["must.2.text_lost.ko.b-aaaa"]);
    expect(readImportSeen(KEY).versions).toEqual({ en: 4 });
    for (const other of [buildChecksKey("prod.member", 7), buildChecksKey("qa.member", 8)]) expect(readImportSeen(other)).toEqual({ marks: new Set(), versions: {} });
    expect(window.localStorage.getItem(KEY)).toBe('{"marks":["must.2.text_lost.ko.b-aaaa"],"versions":{"en":4}}');
    setImportCheck(KEY, id, false);
    expect(readImportSeen(KEY)).toEqual({ marks: new Set(), versions: { en: 4 } }); // 표시를 지워도 본 글은 본 글이다
  });

  it("gives the same thing back while nothing changed — the screen draws again only when it did", () => {
    setImportCheck(KEY, "1.a.-.-", true);
    setSeenVersion(KEY, "ko", 2);
    const seen = readImportSeen(KEY);
    setSeenVersion(KEY, "ko", 2);
    expect(readImportSeen(KEY)).toBe(seen);
    window.localStorage.setItem(KEY, '{"marks":["1.a.-.-","2.b.-.-"],"versions":{"ko":3}}'); // 다른 탭
    expect(readImportSeen(KEY).marks.has("2.b.-.-")).toBe(true);
    expect(readImportSeen(KEY).versions.ko).toBe(3);
  });

  it.each(["{not json", "[]", '"text"', '{"marks":"x","versions":[1]}', '{"versions":{"ko":"3"}}'])("has seen nothing when the storage holds something else: %s", (text) => {
    window.localStorage.setItem(KEY, text);
    expect(readImportSeen(KEY)).toEqual({ marks: new Set(), versions: {} });
  });

  it("goes on with what this screen knows when the storage refuses to write", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("full", "QuotaExceededError");
    });
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    setImportCheck(KEY, "1.a.-.-", true);
    setSeenVersion(KEY, "en", 4);
    expect(readImportSeen(KEY)).toEqual({ marks: new Set(["1.a.-.-"]), versions: { en: 4 } });
    expect(warn).toHaveBeenCalledWith("import checks: could not be kept in this browser", { error: "QuotaExceededError" });
  });

  it("counts what must be checked among what was seen, without the report", () => {
    setImportCheck(KEY, buildCheckId({ level: "must", code: "text_lost", lang: "ko", block_id: "b-aaaa" }, 1), true);
    setImportCheck(KEY, buildCheckId({ level: "note", code: "toc_dropped", lang: null, block_id: null }, 0), true);
    expect(countSeenMust(readImportSeen(KEY).marks)).toBe(1);
  });

  it("forgets the import once it is finished", () => {
    setImportCheck(KEY, "1.a.-.-", true);
    setSeenVersion(KEY, "ko", 1);
    forgetImportChecks(KEY);
    expect(window.localStorage.getItem(KEY)).toBeNull();
    expect(readImportSeen(KEY)).toEqual({ marks: new Set(), versions: {} });
  });
});
