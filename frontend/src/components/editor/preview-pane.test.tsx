// 미리보기 칸 시험 — 화면이 다시 그려져도 채운 그림이 남는다(저장 상태가 바뀔 때마다 편집 화면은 다시 그린다), 흐름도의 상자는 누르면 골라져 의견을 달고(긁어서 일부만도 된다) 두 번 누르면 그리기 창이 열린다.
import { act, useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useMediaLoader } from "@/lib/use-media-blobs";
import { clickTestId, findTestId, hasTestId, installDomHarness, renderUi, settle, stubApi } from "@/test-utils/dom-harness";
import { installRangeBoxes, pressOn } from "@/test-utils/review-page";

import { PreviewPane } from "./preview-pane";

installDomHarness();

const PICTURE = "GET /api/assets/a-abcd1234";
const realUrl = { create: URL.createObjectURL, revoke: URL.revokeObjectURL }; // jsdom에는 없을 수 있다 — 시험 뒤 그대로 돌려놓는다

beforeEach(() => {
  URL.createObjectURL = vi.fn(() => "blob:test/picture");
  URL.revokeObjectURL = vi.fn();
});

afterEach(() => {
  URL.createObjectURL = realUrl.create;
  URL.revokeObjectURL = realUrl.revoke;
});

/** 부모가 다시 그리는 것을 단추로 — 편집 화면은 저장 상태 · 기록 열기로 자주 다시 그린다 */
function Host({ html }: { html: string }) {
  const mediaLoader = useMediaLoader();
  const [count, setCount] = useState(0);
  return (
    <div data-count={count}>
      <button type="button" data-testid="redraw" onClick={() => setCount(count + 1)} />
      <PreviewPane html={html} pending={false} isLoaded error={null} view={null} mediaLoader={mediaLoader} onSelectLine={() => undefined} />
    </div>
  );
}

describe("PreviewPane — drawing again", () => {
  it("keeps the pictures it filled in", async () => {
    const fetchMock = stubApi({ [PICTURE]: () => new Response(new Blob(["png"], { type: "image/png" }), { status: 200 }) });
    const host = await renderUi(<Host html={'<p data-line="0"><img data-asset-id="a-abcd1234" alt=""></p>'} />);
    const readSrc = () => host.querySelector("img")?.getAttribute("src");
    await vi.waitFor(() => expect(readSrc()).toMatch(/^(blob|data):/));
    const filled = readSrc();

    await clickTestId("redraw");

    expect(readSrc()).toBe(filled);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

describe("PreviewPane — a flowchart", () => {
  const makeFigure = (line: number, text: string, attributes: string) =>
    `<figure class="md-flow-figure" data-line="${line}"${attributes}><svg class="md-flow" viewBox="0 0 92 26" width="129" height="36"><g class="md-flow-box" data-box-id="n1"><text x="46" y="16">${text}</text></g></svg></figure>`;
  const HTML = makeFigure(4, "시작한다", ' data-block-id="b-flow"');

  interface FlowHostProps {
    onOpen: ((line: number) => void) | null;
    onPick: (() => void) | null; // null = 의견을 남길 수 없는 때
    onSelectLine?: (line: number) => void;
    first?: string;
    next?: string; // "new-preview" 단추를 누르면 오는 새 미리보기
  }

  function FlowHost({ onOpen, onPick, onSelectLine = () => undefined, first = HTML, next = HTML }: FlowHostProps) {
    const mediaLoader = useMediaLoader();
    const [html, setHtml] = useState(first);
    return (
      <>
        <button type="button" data-testid="new-preview" onClick={() => setHtml(next)} />
        <PreviewPane
          html={html}
          pending={false}
          isLoaded
          error={null}
          view={null}
          pick={onPick ? { canComment: true, canSuggest: false, isPaused: false, onPick } : null}
          mediaLoader={mediaLoader}
          onSelectLine={onSelectLine}
          onOpenFlowchart={onOpen}
        />
      </>
    );
  }

  function press(target: Element, type: string, detail: number): boolean {
    const event = new MouseEvent(type, { bubbles: true, cancelable: true, detail });
    target.dispatchEvent(event);
    return event.defaultPrevented;
  }

  function findText(): Element {
    const text = findTestId("preview-pane").querySelector("text");
    if (!text) throw new Error("the flowchart is not in the preview");
    return text;
  }

  beforeEach(installRangeBoxes);

  it("still takes a comment on text dragged over inside it", async () => {
    const onOpen = vi.fn();
    const onPick = vi.fn();
    await renderUi(<FlowHost onOpen={onOpen} onPick={onPick} />);
    const text = findText();
    let isBlocked = true;
    await act(async () => {
      text.dispatchEvent(new Event("pointerdown", { bubbles: true }));
      isBlocked = press(text, "mousedown", 1);
      document.getSelection()?.setBaseAndExtent(text.firstChild as Node, 0, text.firstChild as Node, 2);
      text.dispatchEvent(new Event("pointerup", { bubbles: true }));
    });
    await settle();
    expect(isBlocked).toBe(false);
    await clickTestId("review-toolbar-comment");
    expect(onPick).toHaveBeenCalledWith("comment", expect.objectContaining({ block_id: "b-flow", quote: "시작" }));
    expect(onOpen).not.toHaveBeenCalled();
  });

  it("picks the box that was pressed instead of going to its source line", async () => {
    const onPick = vi.fn();
    const onSelectLine = vi.fn();
    await renderUi(<FlowHost onOpen={vi.fn()} onPick={onPick} onSelectLine={onSelectLine} />);
    await pressOn(findText());
    expect(findTestId("review-toolbar").className).toContain("review-toolbar-late"); // 두 번 누르는 것일 수 있다
    expect(findText().closest("g")?.hasAttribute("data-review-picked")).toBe(true);
    await clickTestId("review-toolbar-comment");
    expect(onPick).toHaveBeenCalledWith("comment", expect.objectContaining({ block_id: "b-flow", quote: "시작한다", start: 0 }));
    expect(onSelectLine).not.toHaveBeenCalled();
    await pressOn(findTestId("preview-pane").querySelector("svg") as Element); // 상자 밖의 그림은 여느 블록처럼
    expect(onSelectLine.mock.calls).toEqual([[4]]);
  });

  it("goes to the source line as before while there is nothing to comment on", async () => {
    const onSelectLine = vi.fn();
    await renderUi(<FlowHost onOpen={vi.fn()} onPick={null} onSelectLine={onSelectLine} />);
    await pressOn(findText());
    expect(onSelectLine.mock.calls).toEqual([[4]]);
    expect(findText().closest("g")?.hasAttribute("tabindex")).toBe(false);
  });

  it("goes to the source line of a flowchart the save has not marked yet, which cannot take a comment", async () => {
    const onSelectLine = vi.fn();
    await renderUi(<FlowHost onOpen={vi.fn()} onPick={vi.fn()} onSelectLine={onSelectLine} first={HTML.replace(' data-block-id="b-flow"', "")} />);
    await pressOn(findText());
    expect(onSelectLine.mock.calls).toEqual([[4]]);
  });

  it("puts the tools away when the second press opens the drawing window", async () => {
    const onOpen = vi.fn();
    await renderUi(<FlowHost onOpen={onOpen} onPick={vi.fn()} />);
    await pressOn(findText());
    expect(hasTestId("review-toolbar")).toBe(true);
    await pressOn(findText(), 2);
    await act(async () => press(findText(), "dblclick", 2));
    await settle();
    expect(onOpen.mock.calls).toEqual([[4]]);
    expect(hasTestId("review-toolbar")).toBe(false);
    expect(document.getSelection()?.isCollapsed).toBe(true); // 창을 닫은 뒤에 되살아나지 않게
    expect(findText().closest("g")?.hasAttribute("data-review-picked")).toBe(false);
  });

  it("shows the tools at once where a double click opens nothing", async () => {
    await renderUi(<FlowHost onOpen={null} onPick={vi.fn()} />);
    await pressOn(findText());
    expect(findTestId("review-toolbar").className).not.toContain("review-toolbar-late");
  });

  it("opens on a double click without picking the word under it", async () => {
    const onOpen = vi.fn();
    await renderUi(<FlowHost onOpen={onOpen} onPick={vi.fn()} />);
    const text = findText();
    await act(async () => {
      press(text, "mousedown", 1);
      press(text, "click", 1);
      expect(press(text, "mousedown", 2)).toBe(true);
      press(text, "click", 2);
      press(text, "dblclick", 2);
    });
    expect(onOpen.mock.calls).toEqual([[4]]);
    expect(hasTestId("review-toolbar")).toBe(false);
  });

  /** 첫 누름이 상자를 고른 뒤 새 미리보기가 왔다 — 둘째 누름은 그 자리에 새로 온 그림에 닿는다 */
  async function doubleClickAcross(next: string) {
    const onOpen = vi.fn();
    await renderUi(<FlowHost onOpen={onOpen} onPick={vi.fn()} next={next} />);
    await pressOn(findText());
    expect(hasTestId("review-toolbar")).toBe(true);
    await clickTestId("new-preview");
    await pressOn(findText(), 2);
    await act(async () => press(findText(), "dblclick", 2));
    await settle();
    expect(hasTestId("review-toolbar")).toBe(false); // 새 그림에도 도구는 따라오지 않는다
    expect(findTestId("preview-pane").querySelector("[data-review-picked]")).toBeNull();
    return onOpen.mock.calls;
  }

  it("opens the flowchart that was pressed when a new preview came in between, at its new line", async () => {
    const above = makeFigure(4, "다른 흐름도", ' data-block-id="b-other"');
    expect(await doubleClickAcross(above + makeFigure(9, "시작한다", ' data-block-id="b-flow"'))).toEqual([[9]]);
  });

  it("opens nothing when the flowchart that was pressed is not in the new preview", async () => {
    expect(await doubleClickAcross(makeFigure(4, "다른 흐름도", ' data-block-id="b-other"') + makeFigure(9, "표지 없음", ""))).toEqual([]);
  });

  it("leaves the double click to the browser when it cannot be edited", async () => {
    await renderUi(<FlowHost onOpen={null} onPick={vi.fn()} />);
    await act(async () => {
      press(findText(), "mousedown", 1);
      expect(press(findText(), "mousedown", 2)).toBe(false);
      press(findText(), "dblclick", 2);
    });
  });
});
