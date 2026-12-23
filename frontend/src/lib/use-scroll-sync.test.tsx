// 미리보기가 커서를 따라오기 시험 — 켜면 커서가 든 글이 보이게 구르고, 끄면 커서를 옮기거나 글을 쳐도 그대로다. 끄더라도 누른 곳으로 가는 것(앱이 옮긴 커서)은 보이고, 굴림은 함께 간다.
import { EditorState } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { act, useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { clickTestId, findTestId, installDomHarness, renderUi } from "@/test-utils/dom-harness";

import { useScrollSync } from "./use-scroll-sync";

installDomHarness();

const FAR_LINE = 30; // 미리보기에서는 큰 그림 뒤라 1000px 아래에 있다
let view: EditorView;

beforeEach(() => {
  Range.prototype.getClientRects = () => [] as unknown as DOMRectList; // jsdom에는 글자 자리가 없다
});

afterEach(() => view.destroy());

function setHeight(element: Element, height: number): void {
  Object.defineProperty(element, "clientHeight", { value: height, configurable: true }); // jsdom에는 배치가 없다
}

function Preview({ isFollowed }: { isFollowed: boolean }) {
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  const [isCursorFollowed, setIsCursorFollowed] = useState(isFollowed);
  const [html, setHtml] = useState("<p>…</p>");
  useScrollSync(view, root, html, { isCursorFollowed, textSize: "normal" });
  return (
    <>
      <button type="button" data-testid="toggle" onClick={() => setIsCursorFollowed((isOn) => !isOn)} />
      <button type="button" data-testid="redraw" onClick={() => setHtml((drawn) => `${drawn}<p>…</p>`)} />
      <div ref={setRoot} data-testid="preview">
        <p data-line={FAR_LINE} />
      </div>
    </>
  );
}

async function open(isFollowed: boolean): Promise<HTMLElement> {
  view = new EditorView({ parent: document.body, state: EditorState.create({ doc: "글\n".repeat(60) }) });
  setHeight(view.scrollDOM, 2000); // 60줄이 모두 보인다
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function measure(this: HTMLElement) {
    return new DOMRect(0, this.dataset.line ? 1000 - (this.parentElement?.scrollTop ?? 0) : 0, 100, 20);
  });
  await renderUi(<Preview isFollowed={isFollowed} />);
  const preview = findTestId("preview");
  setHeight(preview, 200);
  return preview;
}

const lineStart = (line: number) => view.state.doc.line(line + 1).from;

async function moveTo(line: number, userEvent?: string): Promise<void> {
  await act(async () => view.dispatch({ selection: { anchor: lineStart(line) }, userEvent }));
}

describe("useScrollSync", () => {
  it("brings the text of the cursor into sight", async () => {
    const preview = await open(true);
    await moveTo(FAR_LINE, "select.pointer");
    expect(preview.scrollTop).toBeGreaterThan(400);
    preview.scrollTop = 0;
    await clickTestId("redraw");
    expect(preview.scrollTop).toBeGreaterThan(400);
  });

  it("stays where it is for someone who turned that off — moving the cursor, typing — but goes where they pressed", async () => {
    const preview = await open(false);
    await moveTo(FAR_LINE, "select");
    await act(async () => view.dispatch({ changes: { from: lineStart(FAR_LINE), insert: "가" }, selection: { anchor: lineStart(FAR_LINE) + 1 }, userEvent: "input.type" }));
    await clickTestId("redraw"); // 친 글의 새 미리보기
    expect(preview.scrollTop).toBe(0);
    await moveTo(0, "select");
    await moveTo(FAR_LINE); // 검사 항목 · 미리보기의 링크 — userEvent가 없다
    expect(preview.scrollTop).toBeGreaterThan(400);
  });

  it("can be turned on and off while the editor is open", async () => {
    const preview = await open(false);
    await moveTo(FAR_LINE, "select");
    expect(preview.scrollTop).toBe(0);
    await clickTestId("toggle");
    expect(preview.scrollTop).toBeGreaterThan(400); // 켜는 순간 커서가 든 글로
    await clickTestId("toggle");
    preview.scrollTop = 0;
    await moveTo(FAR_LINE + 1, "select");
    expect(preview.scrollTop).toBe(0);
  });
});
