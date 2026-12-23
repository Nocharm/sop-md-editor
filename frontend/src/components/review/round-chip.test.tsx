// 차수 칩 시험 — 열린 차수의 마감, 초안, 지난 마감의 경고, 해를 넘긴 마감의 온전한 날짜.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ActiveRound } from "@/lib/api-review";
import { findTestId, installDomHarness, renderUi } from "@/test-utils/dom-harness";

import { RoundChip } from "./round-chip";

installDomHarness();

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-22T15:00:00+09:00"));
  window.localStorage.setItem("smde.lang", "ko");
});

afterEach(() => {
  vi.useRealTimers();
});

describe("RoundChip", () => {
  it.each<[string, ActiveRound, string, string, string]>([
    ["an open round", { no: 1, state: "open", due_on: "2026-12-30" }, "검토 R1 · 12-30까지", "8일 남음", "false"],
    ["a late round", { no: 2, state: "open", due_on: "2026-12-21" }, "검토 R2 · 12-21까지", "1일 지남", "true"],
    ["a round due next year", { no: 1, state: "open", due_on: "2027-01-05" }, "검토 R1 · 2027-01-05까지", "14일 남음", "false"],
    ["a round not sent yet", { no: 3, state: "draft", due_on: "2026-12-01" }, "검토 R3 보내기 전", "", "false"],
  ])("names %s", async (_, round, label, title, isOverdue) => {
    await renderUi(<RoundChip round={round} />);
    const chip = findTestId("review-round-chip");
    expect(chip.textContent).toBe(label);
    expect(chip.title).toBe(title);
    expect(chip.dataset.overdue).toBe(isOverdue);
  });
});
