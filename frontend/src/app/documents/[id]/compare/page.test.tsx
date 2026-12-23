// 비교 화면 시험 — 두 쪽 · 블록 상태 · 낱말 칠 · 같은 블록 접기와 펴기 · 보기 둘(원문 낱말 · 미리보기 HTML).
import { act } from "react";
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
  return { status, block_id: id, old_source: `old ${id}`, new_source: `new ${id}`, old_html: `<p>old ${id}</p>`, new_html: `<p>new ${id}</p>`, words: null, layout_only: false, old_marks: null, new_marks: null, ...extra };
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
  makeBlock("changed", "b-0008", {
    old_html: '<figure class="md-flow-figure"><svg class="md-flow" viewBox="0 0 10 10"><g class="md-flow-box md-flow-removed" data-box-id="n1"><rect x="1" y="1" width="8" height="8"/><text x="5" y="5">Old</text></g></svg></figure>',
    new_html: '<figure class="md-flow-figure"><svg class="md-flow" viewBox="0 0 10 10"><g class="md-flow-box md-flow-added" data-box-id="n2"><rect x="1" y="1" width="8" height="8"/><text x="5" y="5">New</text></g></svg></figure>',
    old_marks: [{ kind: "removed", part: "box", text: "Old", box_kind: "decision" }],
    new_marks: [{ kind: "added", part: "box", text: "New", box_kind: "process" }],
  }),
  makeBlock("changed", "b-0009", { layout_only: true }),
];

async function mountCompare(blocks: BlockDiff[] = BLOCKS) {
  stubApi({ [COMPARE]: () => json(200, {
      document: { id: 3, doc_no: "SOP-1", title: "Weighing", kind: "SOP" },
      old: { label: "Rev. 1", revision_id: 7, snapshot: { version: 3, reason: "autosave", saved_at: "2026-12-21T12:30:00+09:00" } },
      new: { label: "Rev. 1", revision_id: 7, snapshot: null },
      blocks,
    }) });
  await renderUi(<ComparePage />);
}

describe("ComparePage", () => {
  it("names both sides and folds the same blocks around the changes", async () => {
    await mountCompare();
    expect(readTestId("compare-old-label")).toBe("Rev. 1, saved 2026-12-21 12:30");
    expect(readTestId("compare-new-label")).toBe("Rev. 1");
    expect(readTestId("compare-sides")).toBe("Rev. 1, saved 2026-12-21 12:30 → Rev. 1");
    expect(findTestId("compare-document").getAttribute("href")).toBe("/documents/3");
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

  it("keeps the marked flowchart classes and says the marks in words and in a legend, in the preview view only", async () => {
    await mountCompare();
    expect(hasTestId("compare-flow-legend-7")).toBe(false);
    await clickTestId("compare-mode-preview");
    expect(findTestId("compare-old-7").querySelector("g.md-flow-removed")?.getAttribute("data-box-id")).toBe("n1");
    expect(findTestId("compare-new-7").querySelector("g.md-flow-added")?.getAttribute("data-box-id")).toBe("n2");
    expect(findTestId("compare-old-7").querySelector("ul.sr-only")?.textContent).toBe(MESSAGES.en["compare.flow.note.removed.box"].replace("{text}", "Old").replace("{shape}", MESSAGES.en["flow.kind.decision"]));
    expect(findTestId("compare-new-7").querySelector("ul.sr-only")?.textContent).toBe(MESSAGES.en["compare.flow.note.added.box"].replace("{text}", "New").replace("{shape}", MESSAGES.en["flow.kind.process"]));
    const legend = findTestId("compare-flow-legend-7");
    expect(legend.textContent).toContain(MESSAGES.en["compare.flow.legend"]);
    expect(Array.from(legend.querySelectorAll("line"), (line) => line.getAttribute("data-kind"))).toEqual(["added", "removed", "changed"]);
    expect(hasTestId("compare-flow-legend-4")).toBe(false);
  });

  it("follows a link to the block on the same side, and stays where that block is folded or not there", async () => {
    const scrolled: Element[] = [];
    Element.prototype.scrollIntoView = function scrollIntoView(this: Element) {
      scrolled.push(this);
    };
    const links = ["b-0005", "b-0002", "b-gone"].map((id) => `<a class="md-ref" href="#${id}" data-ref="${id}">1</a>`).join("");
    await mountCompare(
      BLOCKS.map((block) => {
        if (block.block_id === "b-0006") return { ...block, new_html: `<p data-block-id="b-0006">${links}</p>` };
        return { ...block, old_html: `<p data-block-id="${block.block_id}">old</p>`, new_html: `<p data-block-id="${block.block_id}">new</p>` };
      }),
    );
    await clickTestId("compare-mode-preview");
    const [shown, folded, gone] = findTestId("compare-new-5").querySelectorAll("a");
    await act(async () => [folded, gone].forEach((link) => link.click()));
    expect(scrolled).toEqual([]);
    await act(async () => shown.click());
    expect(scrolled).toEqual([findTestId("compare-new-4").querySelector("p")]);
  });

  it("says when only the layout of a flowchart changed", async () => {
    await mountCompare();
    expect(readTestId("compare-layout-only-8")).toBe(MESSAGES.en["compare.flow.layout"]);
    expect(hasTestId("compare-layout-only-7")).toBe(false);
  });

  it("says why the comparison could not be made", async () => {
    stubApi({ [COMPARE]: () => json(422, { detail: { code: "compare_other_document" } }) });
    await renderUi(<ComparePage />);
    expect(readTestId("compare-error")).toBe(MESSAGES.en["rule.compare_other_document"]);
  });
});
