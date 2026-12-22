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

  it("keeps 확인 for what a person does — the progress of the AI translation check says that the AI looked", () => {
    // "확인 15 / 15"은 사람이 초안을 확인한 수로 읽혔다(이 화면의 확인은 초안 확인이다)
    expect(MESSAGES.ko["pairs.ai.progress.check"]).toBe("AI가 봄 {done} / {total}");
    expect(MESSAGES.ko["pairs.ai.progress.check"]).not.toContain("확인");
  });

  it("has no empty text", () => {
    for (const lang of ["en", "ko"] as const) {
      for (const [key, text] of Object.entries(MESSAGES[lang])) {
        expect(text.trim(), `${lang}:${key}`).not.toBe("");
      }
    }
  });
});
