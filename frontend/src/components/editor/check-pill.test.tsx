// 검사 알약 시험 — 막음 · 경고 수, 누르면 판, 항목을 눌러도 열린 채, Escape로 닫고 알약으로 포커스, 글을 지우는 고침은 묻기, AI 초안은 짝 보기로, 판 높이 한도와 안 굴림.
import { act, useState } from "react";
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
  const handlers = { onSelect: vi.fn(), onFix: vi.fn(), onOpenView: vi.fn() };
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

  it("asks before a fix that deletes text and shows which text", async () => {
    const lossy: Issue = { ...makeIssue("pair_flowchart_boxes", "block", 3), args: { mine: "{적합한가?}", other: "—", lost: "{적합한가?}" }, fix: [{ start: 0, end: 1, text: "" }] };
    const { onFix } = await mountPill([lossy]);
    await clickTestId("check-pill");

    await clickTestId("check-fix-0");
    expect(onFix).not.toHaveBeenCalled();
    expect(readTestId("check-fix-ask-0")).toContain("{적합한가?}");
    await clickTestId("check-fix-cancel-0");
    expect(hasTestId("check-fix-ask-0")).toBe(false);

    await clickTestId("check-fix-0");
    await clickTestId("check-fix-confirm-0");
    expect(onFix).toHaveBeenCalledExactlyOnceWith(lossy);
    expect(hasTestId("check-fix-ask-0")).toBe(false);
  });

  it("names the fix of an unconfirmed AI draft \"Confirm\" and applies it at once", async () => {
    const draft: Issue = { ...makeIssue("ai_draft", "block", 3), fix: [{ start: 8, end: 18, text: "" }] };
    const { onFix } = await mountPill([draft]);
    await clickTestId("check-pill");

    expect(readTestId("check-fix-0")).toBe("Confirm");
    await clickTestId("check-fix-0");
    expect(onFix).toHaveBeenCalledExactlyOnceWith(draft);
  });

  it("applies a fix that deletes nothing at once", async () => {
    const plain: Issue = { ...makeIssue("pair_flowchart_boxes", "block", 3), args: { mine: "—", other: "[격리]", lost: "" }, fix: [{ start: 0, end: 1, text: "" }] };
    const { onFix } = await mountPill([plain]);
    await clickTestId("check-pill");
    await clickTestId("check-fix-0");
    expect(onFix).toHaveBeenCalledExactlyOnceWith(plain);
  });

  it("takes the question back when a new preview brings new checks", async () => {
    const lossy: Issue = { ...makeIssue("pair_flowchart_boxes", "block", 3), args: { mine: "[격리]", other: "—", lost: "[격리]" }, fix: [{ start: 0, end: 1, text: "" }] };
    const onFix = vi.fn();
    let refresh: (checks: Issue[]) => void = () => {};
    function Host() {
      const [checks, setChecks] = useState<Issue[]>([lossy]);
      refresh = setChecks;
      return <CheckPill checks={checks} canFix onSelect={() => {}} onFix={onFix} onOpenView={null} />;
    }
    await renderUi(<Host />);
    await clickTestId("check-pill");
    await clickTestId("check-fix-0");
    expect(hasTestId("check-fix-confirm-0")).toBe(true);

    await act(async () => refresh([{ ...lossy }])); // 같은 검사라도 고침의 자리는 새 글의 것이다
    expect(hasTestId("check-fix-confirm-0")).toBe(false);
    expect(hasTestId("check-fix-0")).toBe(true);
    expect(onFix).not.toHaveBeenCalled();
  });

  it("leads to the first AI draft in the side-by-side view, with how many there are", async () => {
    const drafts = [4, 9].map((line) => ({ ...makeIssue("ai_draft", "block", line), block_id: `b-line${line}` }));
    const { onOpenView } = await mountPill([...CHECKS, ...drafts]);
    await clickTestId("check-pill");
    expect(readTestId("check-open-drafts")).toBe("Confirm 2 suggested translations");
    await clickTestId("check-open-drafts");
    expect(onOpenView).toHaveBeenCalledExactlyOnceWith("drafts", "b-line4");
  });

  it("offers no way there without a draft, or without a second language", async () => {
    await mountPill();
    await clickTestId("check-pill");
    expect(hasTestId("check-open-drafts")).toBe(false);
  });

  it("offers no way there when the revision has one language", async () => {
    const draft = { ...makeIssue("ai_draft", "block", 4), block_id: "b-line4" }; // 표지를 손으로 붙여 넣은 글
    await renderUi(<CheckPill checks={[draft]} canFix onSelect={() => {}} onFix={() => {}} onOpenView={null} />);
    await clickTestId("check-pill");
    expect(hasTestId("check-open-drafts")).toBe(false);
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

describe("CheckPill — AI suspicions", () => {
  const SUSPECT: Issue = { code: "ai_suspect", severity: "suspect", line: 6, args: { mine: "Do not", other: "한다" }, block_id: "b-1", fix: [] };

  it("counts suspicions on their own, not as warnings, and does not change the pill's weight", async () => {
    await mountPill([makeIssue("why_outside_list", "warn", 0), SUSPECT, { ...SUSPECT, line: 8 }]);
    expect(readTestId("check-count-block")).toBe("Blocking 0");
    expect(readTestId("check-count-warn")).toBe("Warnings 1");
    expect(readTestId("check-count-suspect")).toBe("? Look again 2");
    expect(findTestId("check-pill").getAttribute("data-severity")).toBe("warn");
  });

  it("has no suspicion count at zero", async () => {
    await mountPill();
    expect(hasTestId("check-count-suspect")).toBe(false);
  });

  it("is not a warning when the only thing is a suspicion", async () => {
    await mountPill([SUSPECT]);
    expect(findTestId("check-pill").getAttribute("data-severity")).toBe("none");
  });

  it("lists suspicions last, with their own mark, and a button to the side-by-side view", async () => {
    const handlers = await mountPill([SUSPECT, makeIssue("code_fence", "block", 2)]);
    await clickTestId("check-pill");
    expect(readTestId("check-item-0")).toContain("Blocking");
    expect(readTestId("check-item-1")).toContain("Look again");
    expect(readTestId("check-item-1")).toContain("Do not / 한다");
    expect(hasTestId("check-fix-1")).toBe(false); // 고칠 글이 없다 — 닫는 것은 짝 보기에서
    await clickTestId("check-open-pairs-1");
    expect(handlers.onOpenView).toHaveBeenCalledWith("pairs", "b-1");
  });
});
