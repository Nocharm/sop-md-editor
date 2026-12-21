// 문구 표 단위 시험 — en · ko가 같은 키와 같은 {변수}를 가진다.
import { describe, expect, it } from "vitest";

import { MESSAGES } from "./i18n-messages";

function placeholdersOf(text: string): string[] {
  return (text.match(/\{[A-Za-z0-9_]+\}/g) ?? []).sort();
}

describe("MESSAGES", () => {
  it("has the same keys in en and ko", () => {
    expect(Object.keys(MESSAGES.ko).sort()).toEqual(Object.keys(MESSAGES.en).sort());
  });

  it("has the same {placeholders} in en and ko", () => {
    for (const key of Object.keys(MESSAGES.en)) {
      expect(placeholdersOf(MESSAGES.ko[key] ?? ""), key).toEqual(placeholdersOf(MESSAGES.en[key]));
    }
  });

  it("has no empty text", () => {
    for (const lang of ["en", "ko"] as const) {
      for (const [key, text] of Object.entries(MESSAGES[lang])) {
        expect(text.trim(), `${lang}:${key}`).not.toBe("");
      }
    }
  });
});
