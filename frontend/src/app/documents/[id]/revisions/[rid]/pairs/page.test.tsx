// 짝 보기 화면 시험 — 두 언어 칸이 한 행에, 빠진 칸 표시, 어긋난 행 수 · 이전 다음, 칸 두 번 누름으로 편집 화면 이동, 한 언어뿐일 때 까닭.
import { act } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { RevisionDetail } from "@/lib/api-documents";
import type { PairRow } from "@/lib/api-pairs";
import { trackLastSave } from "@/lib/last-saves";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";
import { makeAiState, makePairRow, makeSide } from "@/test-utils/pair-fixtures";

import PairsPage from "./page";

const navigation = vi.hoisted(() => ({ push: vi.fn<(href: string) => void>() }));
vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "9", rid: "5" }),
  useRouter: () => ({ push: navigation.push }),
  useSearchParams: () => new URLSearchParams(),
}));

installDomHarness();

const REVISION_ROUTE = "GET /api/revisions/5";
const PAIRS_ROUTE = "GET /api/revisions/5/pairs";
const AI_ROUTE = "GET /api/ai/revisions/5"; // AI 초안은 drafts.test.tsx가 본다 — 여기서는 할 일이 없는 판
const REVISION: RevisionDetail = {
  id: 5,
  document: { id: 9, doc_no: "SOP-QA-001", title: "Weighing", kind: "SOP" },
  seq: 1,
  state: "draft",
  rev: "1",
  rule_set: { id: 1, version: 1 },
  frozen_at: null,
  published_at: null,
  approved_on: null,
  effective_on: null,
  sources: [
    { lang: "en", version: 1, author_login: "writer.one", author_name: "Writer One", updated_at: "2026-12-21T12:00:00+09:00", updated_by: "writer.one" },
    { lang: "ko", version: 1, author_login: "writer.one", author_name: "Writer One", updated_at: "2026-12-21T12:00:00+09:00", updated_by: "writer.one" },
  ],
  actions: [],
  steps: [],
  addable_langs: [],
  review: { round: null, open_counts: {}, closed_no: null },
  imported: null,
  previous: null,
  next_rev: null,
  reimport: null,
};

const ROWS: PairRow[] = [
  makePairRow("front-matter", { en: makeSide("", { html: "<table class='md-meta'></table>" }), ko: makeSide("", { html: "<table class='md-meta'></table>" }) }),
  makePairRow("b-p001", {
    en: makeSide("Weigh the sample.", { line: 5 }),
    ko: makeSide("시료를 답니다.", { line: 7 }),
    issues: [{ lang: "ko", code: "pair_same_text", severity: "warn", line: 7, args: {} }],
  }),
  makePairRow("b-p002", {
    en: makeSide("Record it.", { line: 9 }),
    ko: null,
    issues: [{ lang: "ko", code: "pair_missing", severity: "block", line: 11, args: { lang: "en" } }],
  }),
  makePairRow("b-p003", { en: makeSide("Done.", { line: 13 }), ko: makeSide("끝.", { line: 15 }) }),
];

beforeEach(() => {
  navigation.push.mockReset();
  Element.prototype.scrollIntoView = vi.fn();
});

describe("PairsPage", () => {
  it("draws both languages in one row and marks the missing side", async () => {
    stubApi({ [REVISION_ROUTE]: () => json(200, REVISION), [PAIRS_ROUTE]: () => json(200, { rows: ROWS }), [AI_ROUTE]: () => json(200, makeAiState()) });
    await renderUi(<PairsPage />);

    expect(findTestId("pairs-cell-1-en").textContent).toBe("Weigh the sample.");
    expect(findTestId("pairs-cell-1-ko").textContent).toBe("시료를 답니다.");
    expect(findTestId("pairs-cell-1-en").parentElement).toBe(findTestId("pairs-cell-1-ko").parentElement);
    expect(hasTestId("pairs-cell-2-ko")).toBe(false);
    expect(findTestId("pairs-missing-2-ko").textContent).toBe("No translation");
    expect(findTestId("pairs-row-2").dataset.hasIssues).toBe("true");
    expect(findTestId("pairs-row-3").dataset.hasIssues).toBe("false");
  });

  it("counts the rows that need a look and steps through them", async () => {
    stubApi({ [REVISION_ROUTE]: () => json(200, REVISION), [PAIRS_ROUTE]: () => json(200, { rows: ROWS }), [AI_ROUTE]: () => json(200, makeAiState()) });
    await renderUi(<PairsPage />);

    expect(readTestId("pairs-count")).toContain("2");
    await clickTestId("pairs-next");
    expect(findTestId("pairs-row-1").dataset.selected).toBe("true");
    expect(findTestId("pairs-issues-1").textContent).toContain("Same text as the other language");
    expect(Element.prototype.scrollIntoView).toHaveBeenCalled();
    await clickTestId("pairs-next");
    expect(findTestId("pairs-row-2").dataset.selected).toBe("true");
    expect(findTestId<HTMLButtonElement>("pairs-next").disabled).toBe(true);
    await clickTestId("pairs-prev");
    expect(findTestId("pairs-row-1").dataset.selected).toBe("true");
  });

  it("opens the source at the line of the cell that was double-clicked", async () => {
    stubApi({ [REVISION_ROUTE]: () => json(200, REVISION), [PAIRS_ROUTE]: () => json(200, { rows: ROWS }), [AI_ROUTE]: () => json(200, makeAiState()) });
    await renderUi(<PairsPage />);

    await act(async () => {
      findTestId("pairs-cell-1-en").dispatchEvent(new MouseEvent("dblclick", { bubbles: true }));
    });
    expect(navigation.push).toHaveBeenLastCalledWith("/documents/9/revisions/5?lang=en&line=5");

    await act(async () => {
      findTestId("pairs-missing-2-ko").dispatchEvent(new MouseEvent("dblclick", { bubbles: true }));
    });
    expect(navigation.push).toHaveBeenLastCalledWith("/documents/9/revisions/5?lang=ko&line=11");
  });

  it("goes to the row a link inside a paragraph leads to, and stays where there is none", async () => {
    const linked = (id: string) => `<a class="md-ref" href="#${id}" data-ref="${id}">1</a>`;
    const rows = ROWS.map((row) => (row.block_id === "b-p001" ? { ...row, en: makeSide("", { line: 5, html: `<p>${linked("b-p003")} ${linked("b-gone")}</p>` }) } : row));
    stubApi({ [REVISION_ROUTE]: () => json(200, REVISION), [PAIRS_ROUTE]: () => json(200, { rows }), [AI_ROUTE]: () => json(200, makeAiState()) });
    await renderUi(<PairsPage />);
    const [found, gone] = findTestId("pairs-cell-1-en").querySelectorAll("a");
    const press = async (link: Element) => {
      const event = new MouseEvent("click", { bubbles: true, cancelable: true });
      await act(async () => link.dispatchEvent(event));
      return event.defaultPrevented;
    };

    expect(await press(found)).toBe(true);
    expect([findTestId("pairs-row-1").dataset.selected, findTestId("pairs-row-3").dataset.selected]).toEqual(["false", "true"]);
    expect(document.activeElement).toBe(findTestId("pairs-row-3"));
    expect(Element.prototype.scrollIntoView).toHaveBeenCalledTimes(1);
    expect(await press(gone)).toBe(true);
    expect(findTestId("pairs-row-3").dataset.selected).toBe("true");
  });

  it("moves a language tab to the selected row, or to line 0 with none", async () => {
    stubApi({ [REVISION_ROUTE]: () => json(200, REVISION), [PAIRS_ROUTE]: () => json(200, { rows: ROWS }), [AI_ROUTE]: () => json(200, makeAiState()) });
    await renderUi(<PairsPage />);

    await clickTestId("lang-tab-ko");
    expect(navigation.push).toHaveBeenLastCalledWith("/documents/9/revisions/5?lang=ko&line=0");
    await clickTestId("pairs-row-1");
    await clickTestId("lang-tab-ko");
    expect(navigation.push).toHaveBeenLastCalledWith("/documents/9/revisions/5?lang=ko&line=7");
  });

  it("reads the rows after the last save of the editor that was just left — not the text before it", async () => {
    let endSaving: () => void = () => undefined;
    trackLastSave(5, "ko", new Promise<void>((resolve) => (endSaving = resolve)));
    const fetchMock = stubApi({ [REVISION_ROUTE]: () => json(200, REVISION), [PAIRS_ROUTE]: () => json(200, { rows: ROWS }), [AI_ROUTE]: () => json(200, makeAiState()) });
    await renderUi(<PairsPage />);
    expect(hasTestId("pairs-loading")).toBe(true);
    expect(listCalls(fetchMock)).toEqual([REVISION_ROUTE]);
    await act(async () => endSaving());
    await settle();
    expect(hasTestId("pairs-row-3")).toBe(true);
  });

  it("says why when the revision has one language", async () => {
    stubApi({
      [REVISION_ROUTE]: () => json(200, REVISION),
      [PAIRS_ROUTE]: () => json(409, { detail: { code: "pairs_need_two_langs" } }),
      [AI_ROUTE]: () => json(409, { detail: { code: "pairs_need_two_langs" } }),
    });
    await renderUi(<PairsPage />);

    expect(readTestId("pairs-error")).toBe("This revision has only one language.");
    expect(hasTestId("pairs-table")).toBe(false);
    expect(hasTestId("pairs-ai")).toBe(false); // 견줄 짝이 없으니 AI가 할 일도 없다
  });
});
