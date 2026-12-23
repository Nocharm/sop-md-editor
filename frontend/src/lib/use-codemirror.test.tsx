// 줄 번호 켜고 끄기 시험 — 되돌리기 기록과 커서는 그대로이고 접는 표시는 남는다. 글자 크기가 바뀌면 편집기가 줄 높이를 다시 잰다.
import { markdown } from "@codemirror/lang-markdown";
import { EditorView } from "@codemirror/view";
import { act, useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { clickTestId, findTestId, installDomHarness, renderUi } from "@/test-utils/dom-harness";

import { editorSetup } from "./cm-history";
import type { TextSize } from "./text-size";
import { useCodeMirror, useTextSizeMeasure } from "./use-codemirror";

installDomHarness();

const EXTENSIONS = [editorSetup, markdown()];

beforeEach(() => {
  Range.prototype.getClientRects = () => [] as unknown as DOMRectList; // jsdom에는 글자 자리가 없다 — 되돌리기가 커서로 굴리며 잰다
});

function Pane({ startsWith }: { startsWith: boolean }) {
  const [hasLineNumbers, setHasLineNumbers] = useState(startsWith);
  const [textSize, setTextSize] = useState<TextSize>("normal");
  const { ref, view } = useCodeMirror({ initial: "# 가\n\n글\n", readOnly: false, hasLineNumbers, extensions: EXTENSIONS, onDocChange: () => {} });
  useTextSizeMeasure(view, textSize);
  return (
    <>
      <button type="button" data-testid="toggle" onClick={() => setHasLineNumbers((isOn) => !isOn)} />
      <button type="button" data-testid="larger" onClick={() => setTextSize("large")} />
      <div ref={ref} data-testid="pane" />
    </>
  );
}

const listGutters = () => [...findTestId("pane").querySelectorAll(".cm-gutter")].map((gutter) => [...gutter.classList].find((name) => name !== "cm-gutter"));

function readView(): EditorView {
  const view = EditorView.findFromDOM(findTestId("pane"));
  if (!view) throw new Error("no editor");
  return view;
}

describe("useCodeMirror", () => {
  it("takes the line numbers away and puts them back without touching the undo history or the cursor", async () => {
    await renderUi(<Pane startsWith />);
    expect(listGutters()).toEqual(["cm-lineNumbers", "cm-foldGutter"]);
    const view = readView();
    await act(async () => view.dispatch({ changes: { from: 6, insert: " 더" }, selection: { anchor: 8 }, userEvent: "input.type" }));

    await clickTestId("toggle");
    expect(readView()).toBe(view);
    expect(listGutters()).toEqual(["cm-foldGutter"]);
    expect(view.state.selection.main.head).toBe(8);
    await act(async () => view.contentDOM.dispatchEvent(new KeyboardEvent("keydown", { key: "z", code: "KeyZ", ctrlKey: true, bubbles: true, cancelable: true })));
    expect(view.state.doc.toString()).toBe("# 가\n\n글\n");

    await clickTestId("toggle");
    expect(listGutters()).toEqual(["cm-lineNumbers", "cm-foldGutter"]); // 줄 번호가 다시 왼쪽 끝에
  });

  it("opens without them for someone who turned them off", async () => {
    await renderUi(<Pane startsWith={false} />);
    expect(listGutters()).toEqual(["cm-foldGutter"]);
  });

  it("measures its lines again when the text size changes, which only CSS knows", async () => {
    await renderUi(<Pane startsWith />);
    const measure = vi.spyOn(readView(), "requestMeasure");
    await clickTestId("larger");
    expect(measure).toHaveBeenCalled();
  });
});
