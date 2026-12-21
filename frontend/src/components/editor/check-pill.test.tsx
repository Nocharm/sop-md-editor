// 검사 알약 시험 — 막음 · 경고 수, 누르면 판, 항목을 눌러도 열린 채, Escape로 닫고 알약으로 포커스, 판 높이 한도와 안 굴림.
import { act } from "react";
import { describe, expect, it, vi } from "vitest";

import type { Issue } from "@/lib/api-preview";
import { clickTestId, findTestId, hasTestId, installDomHarness, readTestId, renderUi } from "@/test-utils/dom-harness";

import { CheckPill } from "./check-pill";

installDomHarness();

function makeIssue(code: string, severity: Issue["severity"], line: number): Issue {
  return { code, severity, line, args: {}, block_id: null, fix: [] };
}

const CHECKS = [makeIssue("why_outside_list", "warn", 0), makeIssue("code_fence", "block", 2), makeIssue("why_outside_list", "warn", 4)];

async function mountPill(checks: Issue[] = CHECKS) {
  const handlers = { onSelect: vi.fn(), onFix: vi.fn() };
  await renderUi(<CheckPill checks={checks} canFix {...handlers} />);
  return handlers;
}

describe("CheckPill", () => {
  it("counts blocking checks and warnings and marks itself blocking", async () => {
    await mountPill();
    expect(readTestId("check-count-block")).toBe("Blocking 1");
    expect(readTestId("check-count-warn")).toBe("Warnings 2");
    expect(findTestId("check-pill").getAttribute("data-severity")).toBe("block");
  });

  it("marks itself as a warning when nothing blocks", async () => {
    await mountPill([makeIssue("why_outside_list", "warn", 0)]);
    expect(findTestId("check-pill").getAttribute("data-severity")).toBe("warn");
  });

  it("marks itself clean without checks", async () => {
    await mountPill([]);
    expect(findTestId("check-pill").getAttribute("data-severity")).toBe("none");
  });

  it("opens the panel with the list, blocking first", async () => {
    await mountPill();
    expect(hasTestId("check-panel")).toBe(false);
    await clickTestId("check-pill");
    expect(findTestId("check-pill").getAttribute("aria-expanded")).toBe("true");
    expect(readTestId("check-item-0")).toContain("Line 3");
  });

  it("stays open after a check is picked", async () => {
    const { onSelect } = await mountPill();
    await clickTestId("check-pill");
    await clickTestId("check-item-1");
    expect(onSelect).toHaveBeenCalledWith(CHECKS[0]);
    expect(hasTestId("check-panel")).toBe(true);
  });

  it("closes on Escape and gives the focus back to the pill", async () => {
    await mountPill();
    await clickTestId("check-pill");
    findTestId("check-item-0").focus();
    await act(async () => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    });
    expect(hasTestId("check-panel")).toBe(false);
    expect(document.activeElement).toBe(findTestId("check-pill"));
  });

  it("closes on Escape from the editor and leaves the focus there", async () => {
    await mountPill();
    await clickTestId("check-pill");
    const editor = document.createElement("textarea"); // 항목을 눌러 원문으로 간 뒤 — 포커스는 판 밖
    document.body.append(editor);
    editor.focus();
    await act(async () => {
      editor.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    });
    expect(hasTestId("check-panel")).toBe(false);
    expect(document.activeElement).toBe(editor);
    editor.remove();
  });

  it("puts the panel after the pill so Tab goes from the pill into the list", async () => {
    await mountPill();
    await clickTestId("check-pill");
    const order = findTestId("check-pill").compareDocumentPosition(findTestId("check-panel"));
    expect(order & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("caps the panel height and scrolls inside it", async () => {
    await mountPill(Array.from({ length: 120 }, (_, index) => makeIssue("why_outside_list", "warn", index)));
    await clickTestId("check-pill");
    const panel = findTestId("check-panel");
    expect(panel.className).toContain("max-h-[60vh]");
    expect(panel.className).toContain("overflow-auto");
    expect(hasTestId("check-item-119")).toBe(true);
  });
});
