// 표의 열 경계 시험 — 끌거나 글쇠로 옮기면 이웃한 두 열이 폭을 주고받고 놓을 때 한 번 적는다. 적지 못하면 서버의 폭으로 돌아가고, 낡은 답은 옮긴 폭을 되돌리지 않는다.
import { act, useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { TableWidths } from "@/lib/api-preview";
import { useMediaLoader } from "@/lib/use-media-blobs";
import { clickTestId, findTestId, hasTestId, installDomHarness, readTestId, renderUi, settle } from "@/test-utils/dom-harness";
import { pressKey } from "@/test-utils/review-page";

import { PreviewPane } from "./preview-pane";
import type { ResizeTable } from "./table-borders";

installDomHarness();

const TABLE_WIDTH = 500; // px — 1%가 5px
const TABLE: TableWidths = { line: 3, shares: [20, 45, 35], is_auto: false, min_share: 6 };

interface Answer {
  tables: TableWidths[];
  pending?: boolean;
}

function drawTable({ line, shares }: TableWidths): string {
  const columns = shares.map((share) => `<col style="width:${share}%">`).join("");
  return `<table class="md-table" data-line="${line - 1}"><colgroup>${columns}</colgroup><tbody><tr>${shares.map(() => "<td>x</td>").join("")}</tr></tbody></table>`;
}

/** answers를 차례로 보이는 미리보기 칸 — "next-answer"를 누르면 다음 답이 온다 */
async function mountPane(onResizeTable: ResizeTable | null, ...answers: Answer[]) {
  function Host() {
    const mediaLoader = useMediaLoader();
    const [at, setAt] = useState(0);
    const { tables, pending = false } = answers[at];
    return (
      <>
        <button type="button" data-testid="next-answer" onClick={() => setAt(at + 1)} />
        <PreviewPane html={tables.map(drawTable).join("")} tables={tables} pending={pending} isLoaded error={null} view={null} mediaLoader={mediaLoader} onSelectLine={() => undefined} onResizeTable={onResizeTable} />
      </>
    );
  }
  await renderUi(<Host />);
}

function readColumns(): string[] {
  return [...findTestId("preview-pane").querySelectorAll("col")].map((column) => column.style.width);
}

function listBorders(): HTMLElement[] {
  return [...document.querySelectorAll<HTMLElement>('[role="separator"]')];
}

async function send(target: Element, ...events: [type: string, clientX?: number][]): Promise<void> {
  for (const [type, clientX = 0] of events) await act(async () => target.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, clientX })));
}

async function letGoKey(target: Element, key: string): Promise<void> {
  await act(async () => target.dispatchEvent(new KeyboardEvent("keyup", { key, bubbles: true })));
  await settle();
}

beforeEach(() => {
  HTMLElement.prototype.setPointerCapture = vi.fn(); // jsdom에 없다
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, TABLE_WIDTH, 90));
});

describe("a border dragged by hand", () => {
  it("trades width between its two columns, says both shares, and writes once when it is let go", async () => {
    const onResize = vi.fn<ResizeTable>(async () => true);
    await mountPane(onResize, { tables: [TABLE] });
    const [first] = listBorders();
    await send(first, ["pointerdown", 100], ["pointermove", 120], ["pointermove", 151]);
    expect(readColumns()).toEqual(["30%", "35%", "35%"]);
    expect(readTestId("table-border-shares")).toBe("30% · 35%");
    expect(first.style.left).toBe("30%");
    expect(onResize).not.toHaveBeenCalled();

    await send(first, ["pointerup", 151], ["lostpointercapture"]);
    expect(onResize.mock.calls).toEqual([[TABLE, [30, 35, 35], false]]);
    expect(hasTestId("table-border-shares")).toBe(false);
  });

  it("stops at the least share on both sides", async () => {
    await mountPane(async () => true, { tables: [TABLE] });
    const [first] = listBorders();
    await send(first, ["pointerdown", 100], ["pointermove", 900]);
    expect(readColumns()).toEqual(["59%", "6%", "35%"]);
    await send(first, ["pointermove", -900]);
    expect(readColumns()).toEqual(["6%", "59%", "35%"]);
  });

  it("writes nothing when it comes back to where it was, or when the browser takes the press away", async () => {
    const onResize = vi.fn<ResizeTable>(async () => true);
    await mountPane(onResize, { tables: [TABLE] });
    const [first] = listBorders();
    await send(first, ["pointerdown", 100], ["pointermove", 150], ["pointermove", 101], ["pointerup", 101]);
    await send(first, ["pointerdown", 100], ["pointermove", 150], ["lostpointercapture"]);
    expect(readColumns()).toEqual(["20%", "45%", "35%"]);
    expect(onResize).not.toHaveBeenCalled();
  });

  it("goes back to the widths of the server when nothing was written", async () => {
    await mountPane(async () => false, { tables: [TABLE] });
    await send(listBorders()[1], ["pointerdown", 325], ["pointermove", 300], ["pointerup", 300]);
    await settle();
    expect(readColumns()).toEqual(["20%", "45%", "35%"]);
  });

  it("writes once although the source takes the focus from the border", async () => {
    const onResize = vi.fn<ResizeTable>(async () => {
      if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
      return true;
    });
    await mountPane(onResize, { tables: [TABLE] });
    const [first] = listBorders();
    await act(async () => first.focus()); // Tab으로 와 있던 경계를 마우스로 끈다
    await send(first, ["pointerdown", 100], ["pointermove", 150], ["pointerup", 150]);
    expect(onResize).toHaveBeenCalledTimes(1);
  });
});

describe("the widths until the next preview", () => {
  const MOVED = { ...TABLE, shares: [30, 35, 35] };

  it("stay through an answer for older text, then are those of the answer for this text", async () => {
    // 적은 뒤 처음 온 답은 그 앞에 친 글의 것이다(pending) — 폭이 되돌아갔다 다시 오면 깜빡인다
    await mountPane(async () => true, { tables: [TABLE], pending: true }, { tables: [{ ...TABLE }], pending: true }, { tables: [MOVED] }, { tables: [{ ...TABLE, shares: [40, 25, 35] }], pending: true });
    await send(listBorders()[0], ["pointerdown", 100], ["pointermove", 150], ["pointerup", 150]);
    await settle();
    await clickTestId("next-answer");
    expect(readColumns()).toEqual(["30%", "35%", "35%"]);
    await clickTestId("next-answer");
    expect(readColumns()).toEqual(["30%", "35%", "35%"]);
    await clickTestId("next-answer"); // 그 뒤 원문에서 고친 폭 — 옮겼던 폭이 되살아나지 않는다
    expect(readColumns()).toEqual(["40%", "25%", "35%"]);
  });

  it("stay under the hand while a new preview takes the place of the table", async () => {
    const onResize = vi.fn<ResizeTable>(async () => true);
    const below = { ...TABLE, line: 5 }; // 그 앞에 친 두 줄만큼 밀렸다
    await mountPane(onResize, { tables: [TABLE], pending: true }, { tables: [below] });
    await send(listBorders()[0], ["pointerdown", 100], ["pointermove", 150]);
    await clickTestId("next-answer");
    expect(readColumns()).toEqual(["30%", "35%", "35%"]);
    await send(listBorders()[0], ["pointermove", 175], ["pointerup", 175]);
    expect(onResize.mock.calls).toEqual([[below, [35, 30, 35], false]]);
  });
});

describe("back to automatic", () => {
  it("takes a double click or Delete, and asks for nothing when the widths are automatic already", async () => {
    const onResize = vi.fn<ResizeTable>(async () => true);
    const automatic = { ...TABLE, line: 9, is_auto: true };
    await mountPane(onResize, { tables: [TABLE, automatic] });
    await send(findTestId("table-border-3-2"), ["dblclick"]);
    await pressKey(findTestId("table-border-3-1"), "Delete");
    await send(findTestId("table-border-9-1"), ["dblclick"]);
    expect(onResize.mock.calls).toEqual([[TABLE, null, false], [TABLE, null, true]]);
  });
});

describe("a border moved by keys", () => {
  it("moves by 1% a press and is written when the key is let go", async () => {
    const onResize = vi.fn<ResizeTable>(async () => true);
    await mountPane(onResize, { tables: [TABLE] });
    const [first] = listBorders();
    for (const key of ["ArrowRight", "ArrowRight", "ArrowRight", "ArrowLeft"]) await pressKey(first, key);
    expect(readColumns()).toEqual(["22%", "43%", "35%"]);
    expect([first.getAttribute("aria-valuenow"), first.getAttribute("aria-valuemin"), first.getAttribute("aria-valuemax"), first.getAttribute("aria-valuetext")]).toEqual(["22", "6", "59", "22% · 43%"]);
    expect(onResize).not.toHaveBeenCalled();
    await letGoKey(first, "ArrowLeft");
    expect(onResize.mock.calls).toEqual([[TABLE, [22, 43, 35], true]]);
  });

  it("stops Tab once for a table — up and down go to its other borders", async () => {
    await mountPane(async () => true, { tables: [TABLE, { ...TABLE, line: 9 }] });
    const readStops = () => listBorders().map((border) => border.tabIndex);
    expect(readStops()).toEqual([0, -1, 0, -1]);
    await act(async () => listBorders()[0].focus());
    await pressKey(listBorders()[0], "ArrowDown");
    expect(document.activeElement).toBe(findTestId("table-border-3-2"));
    expect(readStops()).toEqual([-1, 0, 0, -1]);
    await pressKey(findTestId("table-border-3-2"), "ArrowDown"); // 마지막 경계 — 다음 표로 새지 않는다
    expect(document.activeElement).toBe(findTestId("table-border-3-2"));
  });
});

describe("the frames over the tables", () => {
  it("are not there where the widths cannot be moved", async () => {
    await mountPane(null, { tables: [TABLE] });
    expect(listBorders()).toEqual([]);
  });

  it("leave out a table with so many columns that all are equal", async () => {
    await mountPane(async () => true, { tables: [{ ...TABLE, min_share: null }, { ...TABLE, line: 9 }] });
    expect(listBorders().map(({ dataset }) => dataset.testid)).toEqual(["table-border-9-1", "table-border-9-2"]);
  });

  it("lie on their tables and follow them when something above grows", async () => {
    let tableTop = 130;
    vi.mocked(HTMLElement.prototype.getBoundingClientRect).mockImplementation(function measure(this: HTMLElement) {
      return this.matches(".md-table") ? new DOMRect(40, tableTop, TABLE_WIDTH, 90) : new DOMRect(20, 100, 0, 0);
    });
    let notify: () => void = () => undefined;
    const observed: Element[] = [];
    vi.stubGlobal(
      "ResizeObserver",
      class {
        constructor(callback: () => void) {
          notify = callback;
        }
        observe(element: Element) {
          observed.push(element);
        }
        disconnect() {}
      },
    );
    await mountPane(async () => true, { tables: [TABLE] });
    const { style } = listBorders()[0].parentElement as HTMLElement;
    const readPlace = () => [style.top, style.left, style.width, style.height];
    expect(readPlace()).toEqual(["30px", "20px", "500px", "90px"]);
    expect(observed.map(({ classList }) => classList.item(classList.length - 1))).toEqual(["md-doc", "md-table"]);
    tableTop = 330; // 위의 그림이 들어왔다
    notify();
    expect(readPlace()).toEqual(["230px", "20px", "500px", "90px"]);
  });
});
