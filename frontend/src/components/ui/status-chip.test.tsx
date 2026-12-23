// 상태 칩 시험 — 세 상태의 data-state와 글. 상태 이름은 화면 언어와 상관없이 영어다(사용자 결정 2026-12-23).
import { describe, expect, it } from "vitest";

import { findTestId, installDomHarness, renderUi } from "@/test-utils/dom-harness";

import { StatusChip } from "./status-chip";

installDomHarness();

describe.each(["en", "ko"])("StatusChip on a screen in %s", (lang) => {
  it.each([
    ["draft", "Draft"],
    ["frozen", "Confirmed"],
    ["published", "Published"],
  ] as const)("shows %s as %s with its state attribute", async (state, label) => {
    window.localStorage.setItem("smde.lang", lang);
    await renderUi(<StatusChip state={state} testId="chip" />);
    const chip = findTestId("chip");
    expect(chip.getAttribute("data-state")).toBe(state);
    expect(chip.textContent).toBe(label);
  });
});
