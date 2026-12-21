// 붙여넣기 확장 — 서식 글은 바꿔 넣되 블록(표 · 제목 · 목록)은 앞뒤 글과 빈 줄로 가르고, 글만 오면 CodeMirror에 맡긴다.
import { EditorState } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { afterEach, describe, expect, it } from "vitest";

import { pasteExtension, type PasteNote } from "./cm-paste";

let view: EditorView | null = null;
const notes: (PasteNote | null)[] = [];

afterEach(() => {
  view?.destroy();
  view = null;
  notes.length = 0;
});

function createView(doc: string, anchor: number): EditorView {
  const extension = pasteExtension({ canUploadImages: false, uploadImage: () => Promise.reject(new Error("no upload")), onNote: (note) => notes.push(note) });
  view = new EditorView({ state: EditorState.create({ doc, selection: { anchor }, extensions: [extension] }), parent: document.body });
  return view;
}

function paste(target: EditorView, data: Record<string, string>): void {
  const event = new Event("paste", { bubbles: true, cancelable: true });
  Object.defineProperty(event, "clipboardData", { value: { getData: (type: string) => data[type] ?? "", files: [] } });
  target.contentDOM.dispatchEvent(event);
}

describe("pasteExtension", () => {
  it("puts a pasted table on its own lines when the cursor is after text", () => {
    const target = createView("text", 4);
    paste(target, { "text/html": "<table><tr><th>a</th></tr></table>", "text/plain": "a" });
    expect(target.state.doc.toString()).toBe("text\n\n| a |\n| --- |");
    expect(target.state.selection.main.head).toBe(target.state.doc.length);
  });

  it("splits the line around a pasted heading and leaves the cursor at its end", () => {
    const target = createView("abcd", 2);
    paste(target, { "text/html": "<h2>Scope</h2>", "text/plain": "Scope" });
    expect(target.state.doc.toString()).toBe("ab\n\n## Scope\n\ncd");
    expect(target.state.selection.main.head).toBe("ab\n\n## Scope".length);
  });

  it("keeps pasted inline formatting inside the line", () => {
    const target = createView("abcd", 2);
    paste(target, { "text/html": "<b>x</b>", "text/plain": "x" });
    expect(target.state.doc.toString()).toBe("ab**x**cd");
  });
});
