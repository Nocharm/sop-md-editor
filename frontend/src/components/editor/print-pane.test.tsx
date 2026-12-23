// 출력물 칸 시험 — 진짜 pdf.js와 합성 SOP의 PDF로: 보일 때 처음 받기, 가까운 종이만 그리고 먼 것은 놓기, 커서가 선 문단의 표시(찾지 못하면 앞 문단을 점선으로), 종이 누르기, 배율, 열지 못한 PDF.
// 그리는 것만 흉내다(jsdom에는 캔버스가 없다) — 종이에 무엇이 찍히는지는 브라우저 스모크가 본다.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { act, useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DocLang } from "@/lib/api-documents";
import type { BlockInfo } from "@/lib/api-preview";
import { MESSAGES } from "@/lib/i18n-messages";
import { forgetPrint } from "@/lib/use-print-view";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";

import { PrintPane } from "./print-pane";

const painted = vi.hoisted(() => ({ drawn: [] as [number, number][], released: [] as number[] }));
vi.mock("@/lib/print-render", async (load) => {
  const real = await load<typeof import("@/lib/print-render")>();
  return {
    ...real,
    openPrint: async (file: Blob) => ({
      ...(await real.openPrint(file)),
      drawPage: async (page: number, scale: number) => {
        painted.drawn.push([page, scale]);
        return document.createElement("canvas");
      },
      releasePage: (page: number) => void painted.released.push(page),
    }),
  };
});

installDomHarness();
beforeEach(forgetPrint);
beforeEach(() => {
  painted.drawn.length = 0;
  painted.released.length = 0;
});

const PRINT = "GET /api/imports/5/print";
const VIEW = "GET /api/imports/5/view";
const KO = "GET /api/imports/5/marks?lang=ko";
const EN = "GET /api/imports/5/marks?lang=en";
const readSample = (name: string) => JSON.parse(readFileSync(resolve(import.meta.dirname, "../../../../backend/tests", name), "utf8")) as unknown;
const unpack = (packed: string) => Uint8Array.from(atob(packed), (char) => char.charCodeAt(0));
const sample = readSample("imports/print_sample.json") as { view: string; pdf: string };
const pdf = unpack(sample.pdf);
const view = unpack(sample.view);

// 합성 SOP의 문단 번호(국문 벌) — print_sample.json의 차례
const COVER = 1;
const EMPTY_CELL = 4; // 글이 없는 문단 — 그림만 든 블록처럼 종이에서 찾을 수 없다
const PURPOSE = 6; // "• 이 절차는 합성 탱크의 운전을 정한다."
const SCOPE_TABLE = 10; // "구분" — 첫 표의 첫 칸
const TANKS = 45; // 안쪽 표 "DS-0001", 둘째 쪽
const BLOCKS: BlockInfo[] = [
  { id: "b-cover", kind: "heading", line_start: 3, line_end: 4 },
  { id: "b-lost", kind: "paragraph", line_start: 5, line_end: 6 },
  { id: "b-goal", kind: "paragraph", line_start: 7, line_end: 8 },
  { id: "b-table", kind: "table", line_start: 9, line_end: 14 },
  { id: "b-tanks", kind: "paragraph", line_start: 15, line_end: 16 },
  { id: "b-new", kind: "paragraph", line_start: 17, line_end: 18 }, // 들여온 뒤에 썼다
];
const MARKS = { "b-cover": COVER, "b-lost": EMPTY_CELL, "b-goal": PURPOSE, "b-table": SCOPE_TABLE, "b-tanks": TANKS };
const SHEET = 842 * (96 / 72) + 16; // 종이 하나와 그 아래 틈(px, 100 %)

interface PaneState {
  isActive: boolean;
  isMounted: boolean;
  cursorBlockId: string | null;
  lang: DocLang;
}

async function mountPane(routes: Parameters<typeof stubApi>[0] = {}, given: Partial<PaneState> = {}) {
  const fetchMock = stubApi({ [PRINT]: () => new Response(pdf), [VIEW]: () => new Response(view), [KO]: () => json(200, { marks: MARKS }), [EN]: () => json(200, { marks: {} }), ...routes });
  const onSelectLine = vi.fn<(line: number) => void>();
  let patch: (next: Partial<PaneState>) => void = () => {};
  function Host() {
    const [state, setState] = useState<PaneState>({ isActive: true, isMounted: true, cursorBlockId: null, lang: "ko", ...given });
    patch = (next) => setState((current) => ({ ...current, ...next }));
    const { isMounted, ...props } = state;
    return isMounted ? <PrintPane importId={5} readBlocks={() => BLOCKS} onSelectLine={onSelectLine} beside={null} {...props} /> : null;
  }
  await renderUi(<Host />);
  await waitForPaper();
  return {
    fetchMock,
    onSelectLine,
    update: async (next: Partial<PaneState>) => {
      await act(async () => patch(next));
      await waitForPaper();
    },
  };
}

/** 열고 글을 맞출 때까지 — 숨어 있거나 실패했으면 그대로 돌아간다 */
async function waitForPaper(): Promise<void> {
  const isWaiting = () => hasTestId("print-loading") || (hasTestId("print-pane") && findTestId("print-pane").dataset.traced === "false" && !hasTestId("print-trace-error"));
  for (let turn = 0; turn < 300 && isWaiting(); turn += 1) await settle();
  await settle();
}

const readMarks = () =>
  Array.from(document.querySelectorAll<HTMLElement>('[data-testid="print-mark"]'), (mark) => ({
    page: Number(mark.closest<HTMLElement>('[data-testid^="print-page-"]')?.dataset.testid?.slice("print-page-".length)),
    note: mark.title,
    height: Number.parseFloat(mark.style.height),
    left: Number.parseFloat(mark.style.left),
    top: Number.parseFloat(mark.style.top),
  }));
const listCanvases = () => Array.from(document.querySelectorAll<HTMLElement>('[data-testid^="print-page-"]'), (page, index) => (page.querySelector("canvas") ? index : -1)).filter((index) => index >= 0);

/** jsdom은 배치하지 않는다 — 굴림 칸에 높이를 준다 */
function giveHeight(height = 900): void {
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(height);
}

async function scrollTo(top: number): Promise<void> {
  const scroller = findTestId("print-scroller");
  await act(async () => {
    scroller.scrollTop = top;
    scroller.dispatchEvent(new Event("scroll"));
  });
  await settle();
}

async function pressPaper(page: number, left: number, top: number): Promise<void> {
  await act(async () => {
    findTestId(`print-page-${page}`).dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: left, clientY: top }));
  });
  for (let turn = 0; turn < 5; turn += 1) await settle(); // 링크인지 PDF에 묻는다
}

describe("PrintPane — showing the paper", () => {
  it("asks for nothing until it is shown, then once, also when the editor is built again", async () => {
    const { fetchMock, update } = await mountPane({}, { isActive: false });
    expect(listCalls(fetchMock).filter((call) => call !== KO && call !== EN)).toEqual([]);
    await update({ isActive: true });
    expect(readTestId("print-page-count")).toBe("Page 1 / 6");
    await update({ isMounted: false });
    await update({ isMounted: true, lang: "en" });
    expect(readTestId("print-page-count")).toBe("Page 1 / 6");
    expect(listCalls(fetchMock).filter((call) => call === PRINT || call === VIEW)).toEqual([PRINT, VIEW]);
    expect(fetchMock.mock.calls.every(([, init]) => init?.cache === "no-store")).toBe(true);
  });

  it("draws the sheets near the view and lets go of those far away", async () => {
    giveHeight();
    await mountPane();
    expect(listCanvases()).toEqual([0, 1]);
    await scrollTo(SHEET * 4);
    expect(readTestId("print-page-count")).toBe("Page 5 / 6");
    expect(listCanvases()).toEqual([3, 4, 5]);
    expect(painted.released).toEqual([0, 1]);
  });

  it("changes the size step by step and fits it to the pane again, at the same place of the paper", async () => {
    giveHeight();
    await mountPane();
    await scrollTo(16 + SHEET * 2 + 100);
    expect([readTestId("print-zoom"), findTestId("print-fit").getAttribute("aria-pressed")]).toEqual(["100%", "true"]);
    await clickTestId("print-zoom-in");
    expect([readTestId("print-zoom"), findTestId("print-fit").getAttribute("aria-pressed")]).toEqual(["110%", "false"]);
    expect(findTestId("print-scroller").scrollTop).toBeCloseTo(16 * 3 + 842 * (96 / 72) * 1.1 * 2 + 110, 0); // 셋째 쪽의 같은 곳
    expect(painted.drawn.at(-1)?.[1]).toBe(1.1);
    await clickTestId("print-zoom-out");
    await clickTestId("print-zoom-out");
    expect(readTestId("print-zoom")).toBe("90%");
    await clickTestId("print-fit");
    expect(readTestId("print-zoom")).toBe("100%"); // 폭을 모르는 칸이라 100 %
  });
});

describe("PrintPane — where am I", () => {
  it("marks the paragraph of the cursor on the paper, a table as a whole", async () => {
    giveHeight();
    const { update } = await mountPane({}, { cursorBlockId: "b-goal" });
    const [line, ...others] = readMarks();
    expect([line.page, line.note, others]).toEqual([1, "", []]);
    await update({ cursorBlockId: "b-table" });
    const [table] = readMarks();
    expect([table.page, table.note]).toEqual([1, ""]);
    expect(table.top).toBeGreaterThan(line.top);
    expect(table.height).toBeGreaterThan(line.height * 2); // 세 줄짜리 표
  });

  it("goes to the sheet of the paragraph, and leaves the hand alone when the cursor stays", async () => {
    giveHeight();
    const { update } = await mountPane({}, { cursorBlockId: "b-goal" });
    expect(readTestId("print-page-count")).toBe("Page 1 / 6");
    await update({ cursorBlockId: "b-tanks" });
    await scrollTo(findTestId("print-scroller").scrollTop); // 브라우저는 스스로 굴린 것도 알린다
    expect([readTestId("print-page-count"), readMarks().map(({ page }) => page)]).toEqual(["Page 2 / 6", [2]]);
    await scrollTo(SHEET * 5);
    await update({ isActive: false });
    await update({ isActive: true });
    expect(readTestId("print-page-count")).toBe("Page 6 / 6");
  });

  it("points at the paragraph before with a dashed mark when it does not know the place, and says why", async () => {
    const { update } = await mountPane({}, { cursorBlockId: "b-new" });
    expect(readMarks().map(({ page, note }) => [page, note])).toEqual([[2, MESSAGES.en["original.near"]]]); // 들여온 뒤에 썼다
    expect(findTestId("print-mark").className).toContain("border-dashed");
    await update({ cursorBlockId: "b-lost" });
    expect(readMarks().map(({ page, note }) => [page, note])).toEqual([[1, MESSAGES.en["print.near"]]]); // 가져왔지만 종이에 글이 없다
    await update({ cursorBlockId: null });
    expect(readMarks()).toEqual([]);
  });

  it("moves the editor to the pressed paragraph, and nowhere from an empty part of the sheet", async () => {
    const { onSelectLine } = await mountPane({}, { cursorBlockId: "b-goal" });
    const [{ left, top }] = readMarks();
    await pressPaper(1, left + 20, top + 8);
    expect(onSelectLine.mock.calls).toEqual([[7]]);
    await pressPaper(1, 780, 1_110);
    expect(onSelectLine).toHaveBeenCalledTimes(1);
  });
});

describe("PrintPane — what cannot be shown", () => {
  it("says that the PDF cannot be opened, and does not offer to try the same file again", async () => {
    await mountPane({ [PRINT]: () => new Response("%PDF-1.7 cut off") });
    expect(readTestId("print-error")).toBe(MESSAGES.en["print.broken"]);
    expect([hasTestId("print-retry"), hasTestId("print-scroller")]).toEqual([false, false]);
  });

  it("says why the file did not come, and tries again on a press", async () => {
    let isDown = true;
    const { fetchMock } = await mountPane({ [PRINT]: () => (isDown ? json(500, {}) : new Response(pdf)) });
    expect(readTestId("print-error")).toContain(MESSAGES.en["status.500"]);
    isDown = false;
    await clickTestId("print-retry");
    await waitForPaper();
    expect([hasTestId("print-error"), readTestId("print-page-count")]).toEqual([false, "Page 1 / 6"]);
    expect(listCalls(fetchMock).filter((call) => call === PRINT)).toHaveLength(2);
  });

  it("does not offer to try again when the PDF is gone", async () => {
    await mountPane({ [PRINT]: () => json(404, { detail: { code: "print_not_found" } }) });
    expect(readTestId("print-error")).toContain(MESSAGES.en["rule.print_not_found"]);
    expect(hasTestId("print-retry")).toBe(false);
  });

  it("still shows the paper when the original cannot be read, and says it does not follow", async () => {
    let isBusy = true;
    const { fetchMock, update } = await mountPane({ [VIEW]: () => (isBusy ? json(503, { detail: { code: "import_busy" } }) : new Response(view)) }, { cursorBlockId: "b-goal" });
    expect(readTestId("print-trace-error")).toContain(MESSAGES.en["rule.import_busy"]);
    expect([readTestId("print-page-count"), readMarks()]).toEqual(["Page 1 / 6", []]);
    isBusy = false;
    await update({ isActive: false });
    await update({ isActive: true }); // 칸을 다시 열면 자리만 다시 구한다
    expect([hasTestId("print-trace-error"), readMarks().length]).toEqual([false, 1]);
    expect(listCalls(fetchMock).filter((call) => call === PRINT)).toHaveLength(1);
  });

  it("warns that the PDF may be of another document when little of the original is on it", async () => {
    const [other] = (readSample("word/view_samples.json") as { name: string; docx: string }[]).filter(({ name }) => name === "look");
    await mountPane({ [VIEW]: () => new Response(unpack(other.docx)) });
    expect(readTestId("print-misfit")).toBe(MESSAGES.en["print.misfit"]);
    expect(readTestId("print-page-count")).toBe("Page 1 / 6");
  });
});
