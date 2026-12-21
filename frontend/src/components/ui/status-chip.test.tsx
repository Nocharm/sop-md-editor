// 상태 칩 시험 — 세 상태의 data-state와 en 글.
import { describe, expect, it } from "vitest";

import { findTestId, installDomHarness, renderUi } from "@/test-utils/dom-harness";

import { StatusChip } from "./status-chip";

installDomHarness();

describe("StatusChip", () => {
  it.each([
    ["draft", "Draft"],
    ["frozen", "Frozen"],
    ["published", "Published"],
  ] as const)("shows %s as %s with its state attribute", async (state, label) => {
    await renderUi(<StatusChip state={state} testId="chip" />);
    const chip = findTestId("chip");
    expect(chip.getAttribute("data-state")).toBe(state);
    expect(chip.textContent).toBe(label);
  });
});
