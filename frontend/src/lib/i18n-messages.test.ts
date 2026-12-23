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

  it("does not say AI or 초안 to a reader", () => {
    // 사용자 결정 2026-12-24(설계 S26) — 자동 번역 · 제안된 번역 · 다시 볼 곳 · 수정 추천으로 부른다. 서버 설정의 이름(AI_ENABLED …)은 그대로다
    const said = (["en", "ko"] as const).flatMap((lang) => Object.entries(MESSAGES[lang]).filter(([, text]) => /\bAI\b|초안/.test(text.replace(/\bAI_[A-Z_]+/g, ""))).map(([key]) => `${lang}:${key}`));
    expect(said).toEqual([]);
  });

  it("keeps 확인 for what a person does — the progress of the translation check says that the app looked", () => {
    // "확인 15 / 15"은 사람이 초안을 확인한 수로 읽혔다(이 화면의 확인은 초안 확인이다)
    expect(MESSAGES.ko["pairs.ai.progress.check"]).toBe("점검 {done} / {total}");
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
