// 되돌리기 기록 비우기 시험 — 비우기 전에는 basicSetup처럼 되돌리고, 비운 뒤에는 그 앞의 것을 되돌리지도 다시 하지도 않는다. 그 뒤에 친 것은 다시 되돌린다.
import { EditorState } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { afterEach, describe, expect, it } from "vitest";

import { clearHistory, editorSetup } from "./cm-history";

let view: EditorView;

afterEach(() => view.destroy());

function open(doc: string) {
  view = new EditorView({ parent: document.body, state: EditorState.create({ doc, extensions: [editorSetup] }) });
}

function type(from: number, insert: string) {
  view.dispatch({ changes: { from, insert }, userEvent: "input.type" });
}

function press(key: "z" | "y") {
  view.contentDOM.dispatchEvent(new KeyboardEvent("keydown", { key, code: `Key${key.toUpperCase()}`, ctrlKey: true, bubbles: true, cancelable: true }));
  return view.state.doc.toString();
}

describe("clearHistory", () => {
  it("leaves nothing from before to undo or redo, and starts a new history", () => {
    open("가");
    type(1, "나");
    expect(press("z")).toBe("가");
    expect(press("y")).toBe("가나");

    type(2, "다");
    expect(press("z")).toBe("가나");
    clearHistory(view);
    expect([press("z"), press("y")]).toEqual(["가나", "가나"]);

    type(2, "라");
    expect(press("z")).toBe("가나");
  });
});
