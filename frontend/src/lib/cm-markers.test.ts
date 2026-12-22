// 블록 표지 보기 단위 시험 — {#b-…}만 흐리게 칠하고 한 덩어리로 건너뛰며, 줄 끝 표지 뒤에 친 글은 표지 앞으로 옮겨 표지가 블록 끝에 남는다.
import { EditorState, type RangeSet, type RangeValue } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { afterEach, describe, expect, it } from "vitest";

import { blockMarkerExtension } from "./cm-markers";
import { serverEditAnnotation } from "./editor-sync";

function readRanges(set: RangeSet<RangeValue>): [number, number][] {
  const found: [number, number][] = [];
  for (let cursor = set.iter(); cursor.value; cursor.next()) found.push([cursor.from, cursor.to]);
  return found;
}

afterEach(() => {
  document.body.replaceChildren();
});

describe("blockMarkerExtension", () => {
  it("marks block markers only and makes each one atomic", () => {
    const doc = "# 제목 {#b-aaaa}\n\n본문 {#b-bbbb1234}\n\n{#b-ABCD} {#b-toolongtoolong} {#x-aaaa}\n";
    const parent = document.createElement("div");
    document.body.append(parent);
    const view = new EditorView({ parent, state: EditorState.create({ doc, extensions: [blockMarkerExtension()] }) });

    const marked = [...view.contentDOM.querySelectorAll(".cm-block-marker")].map((node) => node.textContent);
    expect(marked).toEqual(["{#b-aaaa}", "{#b-bbbb1234}"]);

    const first = doc.indexOf("{#b-aaaa}");
    const second = doc.indexOf("{#b-bbbb1234}");
    const atomic = view.state.facet(EditorView.atomicRanges).flatMap((source) => readRanges(source(view)));
    expect(atomic).toEqual([
      [first, first + "{#b-aaaa}".length],
      [second, second + "{#b-bbbb1234}".length],
    ]);
    view.destroy();
  });
});

describe("typing after a block-end marker", () => {
  const line = "가 {#b-aaaa}";

  function typeAtEnd(doc: string, text: string, spec: { userEvent?: string; isServerEdit?: boolean } = {}): EditorState {
    const state = EditorState.create({ doc, extensions: [blockMarkerExtension()] });
    const at = doc.indexOf("\n") === -1 ? doc.length : doc.indexOf("\n");
    return state.update({
      changes: { from: at, insert: text },
      selection: { anchor: at + text.length },
      userEvent: spec.userEvent ?? "input.type",
      annotations: spec.isServerEdit ? serverEditAnnotation.of(true) : [],
    }).state;
  }

  it("puts typed text in front of the marker and the cursor after the text", () => {
    const next = typeAtEnd(line, "x");
    expect(next.doc.toString()).toBe("가x {#b-aaaa}");
    expect(next.selection.main.head).toBe(2);
  });

  it("keeps the cursor where the typing put it inside the moved text (closeBrackets puts it between the pair)", () => {
    const state = EditorState.create({ doc: line, extensions: [blockMarkerExtension()] });
    const next = state.update({ changes: { from: line.length, insert: "()" }, selection: { anchor: line.length + 1 }, userEvent: "input.type" }).state;
    expect(next.doc.toString()).toBe("가() {#b-aaaa}");
    expect(next.selection.main.head).toBe(2);
  });

  it("moves a one-line paste the same way", () => {
    expect(typeAtEnd(line + "  ", "붙임", { userEvent: "input.paste" }).doc.toString()).toBe("가붙임 {#b-aaaa}  ");
  });

  it("keeps Enter at the line end after the marker", () => {
    expect(typeAtEnd(line, "\n", { userEvent: "input" }).doc.toString()).toBe("가 {#b-aaaa}\n");
  });

  it("does not move a server edit", () => {
    expect(typeAtEnd(line, "x", { isServerEdit: true }).doc.toString()).toBe("가 {#b-aaaa}x");
  });

  it("leaves typing at the end of a line without a marker", () => {
    expect(typeAtEnd("가 나", "x").doc.toString()).toBe("가 나x");
  });

  it("leaves a marker-only line, which belongs to the table or fence below", () => {
    expect(typeAtEnd("{#b-aaaa}\n| a |", "x").doc.toString()).toBe("{#b-aaaa}x\n| a |");
  });

  it("leaves IME composition where the browser put it", () => {
    expect(typeAtEnd(line, "ㄱ", { userEvent: "input.type.compose" }).doc.toString()).toBe("가 {#b-aaaa}ㄱ");
  });

  it("moves the cursor in front of the marker when an IME is about to compose", () => {
    const parent = document.createElement("div");
    document.body.append(parent);
    const view = new EditorView({
      parent,
      state: EditorState.create({ doc: line + "\n", selection: { anchor: line.length }, extensions: [blockMarkerExtension()] }),
    });
    view.contentDOM.dispatchEvent(new KeyboardEvent("keydown", { key: "a", keyCode: 65, bubbles: true }));
    expect(view.state.selection.main.head).toBe(line.length);
    view.contentDOM.dispatchEvent(new KeyboardEvent("keydown", { key: "Process", keyCode: 229, bubbles: true }));
    expect(view.state.selection.main.head).toBe(1);
    view.destroy();
  });
});
