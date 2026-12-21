// 비교 화면 시험 — 두 쪽 · 블록 상태 · 낱말 칠 · 같은 블록 접기와 펴기 · 보기 둘(원문 낱말 · 미리보기 HTML).
import { describe, expect, it, vi } from "vitest";

import type { BlockDiff } from "@/lib/api-revisions";
import { MESSAGES } from "@/lib/i18n-messages";
import { clickTestId, findTestId, hasTestId, json, readTestId, renderUi, stubApi, installDomHarness } from "@/test-utils/dom-harness";

import ComparePage from "./page";

const COMPARE = "GET /api/compare?lang=ko&old=snap-12&new=rev-7";

vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "3" }),
  useSearchParams: () => new URLSearchParams("lang=ko&old=snap-12&new=rev-7"),
}));

installDomHarness();

function makeBlock(status: BlockDiff["status"], id: string, extra: Partial<BlockDiff> = {}): BlockDiff {
  return { status, block_id: id, old_source: `old ${id}`, new_source: `new ${id}`, old_html: `<p>old ${id}</p>`, new_html: `<p>new ${id}</p>`, words: null, ...extra };
}

const BLOCKS: BlockDiff[] = [
  makeBlock("same", "b-0001"),
  makeBlock("same", "b-0002"),
  makeBlock("same", "b-0003"),
  makeBlock("same", "b-0004"),
  makeBlock("changed", "b-0005", {
    old_source: "Wear red gloves",
    new_source: "Wear blue gloves",
    old_html: "<p>Wear red gloves</p>",
    new_html: "<p>Wear blue gloves</p>",
    words: [["same", "Wear "], ["del", "red"], ["add", "blue"], ["same", " gloves"]],
  }),
  makeBlock("added", "b-0006", { old_source: null, old_html: null }),
  makeBlock("removed", "b-0007", { new_source: null, new_html: null }),
];

async function mountCompare() {
  stubApi({ [COMPARE]: () => json(200, { old: { label: "Rev. 1 (#1) · v3" }, new: { label: "Rev. 1 (#1)" }, blocks: BLOCKS }) });
  await renderUi(<ComparePage />);
}

describe("ComparePage", () => {
  it("names both sides and folds the same blocks around the changes", async () => {
    await mountCompare();
    expect(readTestId("compare-old-label")).toBe("Rev. 1 (#1) · v3");
    expect(readTestId("compare-new-label")).toBe("Rev. 1 (#1)");
    expect(hasTestId("compare-block-0")).toBe(true);
    expect(readTestId("compare-folded-1")).toBe(MESSAGES.en["compare.folded"].replace("{count}", "2"));
    expect(hasTestId("compare-block-3")).toBe(true);
  });

  it("marks each block with its status and paints removed and added words on their own side", async () => {
    await mountCompare();
    expect(findTestId("compare-block-4").dataset.status).toBe("changed");
    expect(findTestId("compare-block-5").dataset.status).toBe("added");
    expect(findTestId("compare-block-6").dataset.status).toBe("removed");
    expect(findTestId("compare-old-4").querySelector("del")?.textContent).toBe("red");
    expect(findTestId("compare-old-4").querySelector("ins")).toBeNull();
    expect(findTestId("compare-new-4").querySelector("ins")?.textContent).toBe("blue");
    expect(findTestId("compare-new-4").querySelector("del")).toBeNull();
  });

  it("opens the folded blocks when asked", async () => {
    await mountCompare();
    await clickTestId("compare-folded-1");
    expect(hasTestId("compare-folded-1")).toBe(false);
    expect(readTestId("compare-old-1")).toBe("old b-0002");
    expect(readTestId("compare-old-2")).toBe("old b-0003");
  });

  it("switches to the preview view with the server HTML of each side", async () => {
    await mountCompare();
    await clickTestId("compare-mode-preview");
    expect(findTestId("compare-old-4").querySelector(".md-doc")?.textContent).toBe("Wear red gloves");
    expect(findTestId("compare-new-4").querySelector(".md-doc")?.textContent).toBe("Wear blue gloves");
    await clickTestId("compare-mode-source");
    expect(findTestId("compare-old-4").querySelector("del")?.textContent).toBe("red");
  });

  it("says why the comparison could not be made", async () => {
    stubApi({ [COMPARE]: () => json(422, { detail: { code: "compare_other_document" } }) });
    await renderUi(<ComparePage />);
    expect(readTestId("compare-error")).toBe(MESSAGES.en["rule.compare_other_document"]);
  });
});
