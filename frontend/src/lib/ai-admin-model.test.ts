// AI 탭 계산 시험 — 문구 열쇠(있는 것만), 걸린 시간 표시, 까닭 차례, 수만 복사 글.
import { describe, expect, it } from "vitest";

import type { AiAdmin } from "@/lib/api-admin";

import { buildAiUsageText, findAiLabelKey, findFailureHintKey, formatLatency, sortFailures } from "./ai-admin-model";

const DATA: AiAdmin = {
  is_on: true,
  is_private_only: true,
  problems: [],
  days: 30,
  models: [
    { name: "main/model-a", state: "ok", median_ms: 3200, last_ok_at: "2026-12-22T09:00:00+09:00", last_failed_at: "2026-12-21T10:00:00+09:00", last_code: "timeout" },
    { name: "model-b", state: "unused", median_ms: null, last_ok_at: null, last_failed_at: null, last_code: null },
  ],
  uses: [{ feature: "draft", calls: 12, items: 40, failed: { timeout: 1, language: 3, same: 0 }, median_ms: 3200, tokens: 12345 }],
};

describe("findAiLabelKey / findFailureHintKey", () => {
  it("finds only labels that exist", () => {
    expect(findAiLabelKey("problem", "bad_url")).toBe("admin.ai.problem.bad_url");
    expect(findAiLabelKey("problem", "brand_new")).toBeNull();
    expect(findAiLabelKey("test", "refused")).toBe("admin.ai.test.refused");
  });

  it("explains a call code first and a piece reason by the draft screen's own text", () => {
    expect(findFailureHintKey("timeout")).toBe("admin.ai.code.timeout");
    expect(findFailureHintKey("language")).toBe("ai.reason.language");
    expect(findFailureHintKey("brand_new")).toBeNull();
  });
});

describe("formatLatency", () => {
  it("counts in seconds in the words of the language, never zero, and shows a dash for none", () => {
    expect(formatLatency(420)).toBe("0.4 s");
    expect(formatLatency(3200, "ko")).toBe("3.2초");
    expect(formatLatency(3, "ko")).toBe("0.1초");
    expect(formatLatency(null)).toBe("-");
  });
});

describe("sortFailures", () => {
  it("orders by count then code and drops zeros", () => {
    expect(sortFailures({ b: 2, a: 2, c: 5, z: 0 })).toEqual([["c", 5], ["a", 2], ["b", 2]]);
  });
});

describe("buildAiUsageText", () => {
  it("writes models and numbers with the reason codes as they are", () => {
    expect(buildAiUsageText(DATA)).toBe(
      [
        "AI usage, last 30 days (KST)",
        "state: on",
        "problems: none",
        "models:",
        "- main/model-a: last ok 2026-12-22T09:00:00+09:00, last failed 2026-12-21T10:00:00+09:00 (timeout)",
        "- model-b: last ok never, last failed never",
        "features:",
        "- draft: calls 12, pieces 40, sent back language=3 timeout=1, median 3.2 s, tokens 12345",
      ].join("\n"),
    );
  });

  it("says none when nothing was called and the problems when there are some", () => {
    const text = buildAiUsageText({ is_on: false, is_private_only: true, problems: ["bad_url", "no_model"], days: 30, models: [], uses: [] });
    expect(text).toContain("state: off");
    expect(text).toContain("problems: bad_url, no_model");
    expect(text.match(/- none/g)).toHaveLength(2);
  });
});
