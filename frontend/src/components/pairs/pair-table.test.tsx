// 짝 보기 표 시험 — 1,700행에서 한 묶음이 오면 그 행만 다시 그려짐(그린 수를 센다), 글쇠(행 옮기기 · Enter · 누른 채 두기 · Tab이 서는 곳), 쓸 수 없는 사람의 표, 두 쪽 모두 초안인 행.
import { act, useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { AiState } from "@/lib/api-ai";
import type { PairRow } from "@/lib/api-pairs";
import { buildDraftPlan, createRun, takeBatches, type AiRun } from "@/lib/ai-run-model";
import { buildPairView, placeReread, replaceRows, type PairRequest } from "@/lib/pairs-model";
import { clickTestId, findTestId, hasTestId, installDomHarness, renderUi } from "@/test-utils/dom-harness";
import { makeAiState, makeCopiedRow, makeDraftRow, makeMissingRow, makePairRow, makeSide } from "@/test-utils/pair-fixtures";

import { PairTable } from "./pair-table";

// 행이 그려질 때마다 두 칸의 미리보기가 한 번씩 그려진다 — 그것을 세면 다시 그려진 행을 안다
const drawn = vi.hoisted(() => ({ htmls: [] as string[] }));
vi.mock("@/components/preview-html", () => ({
  PreviewHtml: ({ html }: { html: string }) => {
    drawn.htmls.push(html);
    return <div className="md-doc">{html}</div>;
  },
}));

installDomHarness();

const NONE: ReadonlySet<string> = new Set();

interface Shown {
  rows: PairRow[];
  state: AiState;
  run?: AiRun | null;
  settling?: ReadonlySet<string>;
  selected?: string | null;
}

/** 표를 그리고, 받은 부탁과 다시 그리기를 돌려준다 */
async function mountTable(initial: Shown) {
  const onRequest = vi.fn<(request: PairRequest) => void>();
  let change: (next: Partial<Shown>) => void = () => undefined;
  function Host() {
    const [shown, setShown] = useState(initial);
    change = (next) => setShown((current) => ({ ...current, ...next }));
    const { rows, state, run = null, settling = NONE, selected = null } = shown;
    return <PairTable rows={rows} view={buildPairView(rows, { state, run, settling, notices: new Map(), ask: null })} selected={selected} arrival={null} hasCheck={false} bar={null} onRequest={onRequest} />;
  }
  await renderUi(<Host />);
  return {
    onRequest,
    /** 바꾸고, 그사이 다시 그려진 행의 수 */
    async redraw(next: Partial<Shown>): Promise<number> {
      drawn.htmls = [];
      await act(async () => change(next));
      return drawn.htmls.length / 2;
    },
  };
}

async function press(target: Element, key: string, init: KeyboardEventInit = {}): Promise<KeyboardEvent> {
  const event = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...init });
  await act(async () => {
    target.dispatchEvent(event);
  });
  return event;
}

beforeEach(() => {
  drawn.htmls = [];
});

describe("PairTable with 1,700 rows", () => {
  const ids = Array.from({ length: 1700 }, (_, index) => `b-${index}`);
  const rows = ids.map((id, index) => (index % 2 === 0 ? makeCopiedRow(id, { chapter: "b-0" }) : makePairRow(id, { chapter: "b-0" })));
  const batches = [["b-2", "b-4", "b-6"], ["b-8"], ["b-10"]];

  function makeRun(state: AiState): AiRun {
    const plan = buildDraftPlan(state, "en");
    if (!plan) throw new Error("nothing to draft");
    return takeBatches(createRun(plan)).run;
  }

  it("redraws only the rows of the batch that came, not the other 1,697", async () => {
    const state = makeAiState(batches);
    const run = makeRun(state);
    const { redraw } = await mountTable({ rows, state, run });
    const node = findTestId("pairs-cell-9-en").firstChild;

    const answered = batches[0].map((id) => makeDraftRow(id, { chapter: "b-0" }));
    const count = await redraw({ rows: replaceRows(rows, answered), state: makeAiState(batches.slice(1)) });
    expect(count).toBe(4); // 온 셋과, 확인할 초안 수가 바뀐 장 제목
    expect(hasTestId("pairs-draft-2-en")).toBe(true);
    expect(findTestId("pairs-cell-9-en").firstChild).toBe(node);
  });

  it("redraws nothing when everything was read again and is the same", async () => {
    const state = makeAiState(batches);
    const { redraw } = await mountTable({ rows, state });
    const show = (shown: PairRow[]) => ({ rows: shown, notices: new Map(), confirmed: new Set<string>(), readAt: 0 });
    const again = placeReread(show(rows), show(rows.map((row) => structuredClone(row)))).rows;
    expect(await redraw({ rows: again, state: makeAiState(batches) })).toBe(0);
  });

  it("redraws two rows when another row is picked, and only the rows with something to make when a run starts", async () => {
    const state = makeAiState(batches);
    const { redraw } = await mountTable({ rows, state, selected: "b-100" });
    expect(await redraw({ selected: "b-101" })).toBe(2);
    expect(await redraw({ run: makeRun(state) })).toBe(850); // 단추가 꺼진 행뿐 — 옮긴 행 850은 그대로
    expect(await redraw({ settling: new Set(["b-3"]) })).toBe(1);
  });
});

describe("PairTable keys", () => {
  const rows = [makePairRow("b-1"), makeDraftRow("b-2"), makePairRow("b-3"), makeDraftRow("b-4")];
  const state = makeAiState([]);

  it("moves between the rows with the arrow keys and lets the page scroll at the ends", async () => {
    const { onRequest } = await mountTable({ rows, state, selected: "b-2" });
    expect((await press(findTestId("pairs-row-1"), "ArrowDown")).defaultPrevented).toBe(true);
    expect(onRequest).toHaveBeenLastCalledWith({ type: "move", blockId: "b-3" });
    await press(findTestId("pairs-confirm-1-en"), "ArrowUp"); // 단추에 서 있어도 행을 옮긴다
    expect(onRequest).toHaveBeenLastCalledWith({ type: "move", blockId: "b-1" });
    onRequest.mockClear();
    expect((await press(findTestId("pairs-row-3"), "ArrowDown")).defaultPrevented).toBe(false);
    expect((await press(findTestId("pairs-row-0"), "ArrowUp")).defaultPrevented).toBe(false);
    await press(findTestId("pairs-row-1"), "ArrowDown", { altKey: true });
    expect(onRequest).not.toHaveBeenCalled();
  });

  it("confirms with Enter on the row or its button, and only a draft", async () => {
    const { onRequest } = await mountTable({ rows, state });
    const onRow = await press(findTestId("pairs-row-1"), "Enter");
    expect(onRequest).toHaveBeenLastCalledWith({ type: "confirm", blockId: "b-2", lang: null, isMovingOn: true, pressedAt: onRow.timeStamp });
    const onButton = await press(findTestId("pairs-confirm-1-en"), "Enter");
    expect(onRequest).toHaveBeenLastCalledWith({ type: "confirm", blockId: "b-2", lang: "en", isMovingOn: true, pressedAt: onButton.timeStamp });
    expect(onButton.defaultPrevented).toBe(true); // 브라우저가 누름으로 또 부르지 않게
    onRequest.mockClear();
    await press(findTestId("pairs-row-0"), "Enter");
    expect(onRequest).not.toHaveBeenCalled();
  });

  it("shows ↵ only where Enter would confirm — with the focus on the row or on that button, not on a row that is merely picked", async () => {
    await mountTable({ rows, state, selected: "b-2" });
    const hint = findTestId("pairs-confirm-1-en").querySelector("[aria-hidden]");
    expect(hint?.textContent).toBe("↵");
    expect(hint?.className.split(" ")).toEqual(expect.arrayContaining(["invisible", "in-focus:visible"]));
  });

  it("does not confirm row after row while Enter is held down", async () => {
    const { onRequest } = await mountTable({ rows, state });
    for (const id of ["pairs-row-1", "pairs-confirm-1-en", "pairs-discard-1-en"]) {
      expect((await press(findTestId(id), "Enter", { repeat: true })).defaultPrevented).toBe(true);
    }
    expect(onRequest).not.toHaveBeenCalled();
  });

  it("has one row in the Tab order, with its buttons", async () => {
    const { redraw } = await mountTable({ rows, state });
    const listStops = () => Array.from(findTestId("pairs-table").querySelectorAll<HTMLElement>("[data-testid]")).filter((element) => element.tabIndex === 0).map((element) => element.dataset.testid);
    expect(listStops()).toEqual(["pairs-row-0"]); // 고른 것이 없으면 첫 행
    await redraw({ selected: "b-4" });
    expect(listStops()).toEqual(["pairs-row-3", "pairs-confirm-3-en", "pairs-discard-3-en"]);
    await redraw({ selected: "b-gone" });
    expect(listStops()).toEqual(["pairs-row-0"]); // 고른 행이 사라져도 표에 들어갈 길은 있다
  });
});

describe("PairTable for different people", () => {
  it("shows the AI mark but no button to someone who cannot write the language", async () => {
    await mountTable({ rows: [makeDraftRow("b-1"), makeCopiedRow("b-2", { en: makeSide("b-2 한국어") })], state: makeAiState([], { drafts: [] }) });
    expect(findTestId("pairs-draft-0-en").textContent).toContain("Suggested");
    expect(findTestId("pairs-table").querySelectorAll("button")).toHaveLength(0);
    expect(findTestId("pairs-cell-0-en").parentElement?.children).toHaveLength(2); // 글 칸 둘뿐이다 — 단추 칸이 따로 없다
  });

  it("has the buttons in the cell of each draft, named by its language, when both sides are drafts", async () => {
    const both = makeDraftRow("b-1", { ko: makeSide("AI가 쓴 한국어", { is_draft: true }) });
    const { onRequest } = await mountTable({ rows: [both], state: makeAiState([], { drafts: ["en", "ko"].map((lang) => ({ lang: lang as "en" | "ko", blocks: 0, batches: [] })) }) });
    expect(["en", "ko"].map((lang) => findTestId(`pairs-cell-0-${lang}`).contains(findTestId(`pairs-confirm-0-${lang}`)))).toEqual([true, true]);
    expect(["en", "ko"].map((lang) => findTestId(`pairs-confirm-0-${lang}`).getAttribute("aria-label"))).toEqual(["Confirm - English", "Confirm - 한국어"]);
    await clickTestId("pairs-confirm-0-ko");
    expect(onRequest).toHaveBeenNthCalledWith(1, { type: "confirm", blockId: "b-1", lang: "ko", isMovingOn: false, pressedAt: expect.any(Number) });
  });

  it("offers one draft button on a copied text and on an empty cell", async () => {
    const { onRequest } = await mountTable({ rows: [makePairRow("b-1"), makeCopiedRow("b-2"), makeMissingRow("b-3")], state: makeAiState([["b-2", "b-3"]]) });
    expect(hasTestId("pairs-make-0")).toBe(false);
    expect(hasTestId("pairs-make-1")).toBe(true);
    await clickTestId("pairs-make-2");
    expect(onRequest).toHaveBeenNthCalledWith(1, { type: "make", blockId: "b-3", lang: "en" });
  });
});
