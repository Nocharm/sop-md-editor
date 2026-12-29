// 커서의 낱말 표시 — 원문과 미리보기에 같은 낱말이 서고, 글을 치면 거두고, 다시 옮기면 선다. jsdom에는 Highlight가 없어 가짜로 둔다.
import { EditorView } from "@codemirror/view";
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { installDomHarness, renderUi } from "@/test-utils/dom-harness";

import type { TextPlace } from "./api-preview";
import { cursorWordExtension } from "./cm-cursor-word";
import { findSourcePos, findTextSpot } from "./text-places";
import { useCursorWord } from "./use-cursor-word";

installDomHarness();

const SOURCE = "**배출 밸브**를 연다";
const HTML = '<p data-line="0"><strong>배출 밸브</strong>를 연다</p>';
const PLACES: TextPlace[] = [{ line: 0, length: 9, spans: [[0, 5, 2, 7], [5, 4, 9, 13]] }];

const highlights = new Map<string, Range[]>();
let view: EditorView;
let root: HTMLElement;

function Host() {
  useCursorWord(view, root, HTML, { findSpotAt: (pos) => findTextSpot(PLACES, view.state.doc, pos), findTextPos: (spot) => findSourcePos(PLACES, spot) });
  return null;
}

const readDrawn = () => highlights.get("cursor-word")?.map(String) ?? [];
const readSource = () => [...view.dom.querySelectorAll(".cm-cursor-word")].map((mark) => mark.textContent).join("");
const moveTo = (pos: number) => act(async () => {
  view.dispatch({ selection: { anchor: pos } });
  await new Promise((resolve) => requestAnimationFrame(resolve));
});

beforeEach(async () => {
  vi.stubGlobal("requestAnimationFrame", (callback: FrameRequestCallback) => setTimeout(callback, 0));
  vi.stubGlobal("cancelAnimationFrame", clearTimeout);
  vi.stubGlobal("Highlight", class extends Array<Range> {});
  vi.stubGlobal("CSS", { highlights });
  highlights.clear();
  root = document.createElement("div");
  root.innerHTML = HTML;
  view = new EditorView({ parent: document.body, doc: SOURCE, extensions: [cursorWordExtension()] });
  await renderUi(<Host />);
});

afterEach(() => {
  view.destroy();
  vi.unstubAllGlobals();
});

describe("useCursorWord", () => {
  it("shows the word under the cursor on both sides", async () => {
    await moveTo(3);
    expect([readDrawn(), readSource()]).toEqual([["배출"], "배출"]);
    await moveTo(12);
    expect([readDrawn(), readSource()]).toEqual([["연다"], "연다"]);
  });

  it("clears both as soon as the text is edited, and while text is selected", async () => {
    await moveTo(3);
    act(() => view.dispatch({ changes: { from: 13, insert: "!" } }));
    expect([readDrawn(), readSource()]).toEqual([[], ""]);
    await moveTo(3);
    expect(readDrawn()).toEqual(["배출"]);
    await act(async () => {
      view.dispatch({ selection: { anchor: 2, head: 7 } });
      await new Promise((resolve) => requestAnimationFrame(resolve));
    });
    expect([readDrawn(), readSource()]).toEqual([[], ""]);
  });
});
