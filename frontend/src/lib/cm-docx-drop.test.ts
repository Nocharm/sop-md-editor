// 편집기에 Word 파일을 놓으면 — 브라우저가 파일을 열지 않게 막고 창을 권하며, 다른 파일은 건드리지 않는다.
import { EditorState } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { afterEach, describe, expect, it, vi } from "vitest";

import { docxDropExtension } from "./cm-docx-drop";

let view: EditorView | null = null;

afterEach(() => {
  view?.destroy();
  view = null;
});

function createView(onWordFile: (file: File) => void): EditorView {
  view = new EditorView({ state: EditorState.create({ doc: "text", extensions: [docxDropExtension(onWordFile)] }), parent: document.body });
  return view;
}

function drop(target: EditorView, files: File[]): Event {
  const event = new Event("drop", { bubbles: true, cancelable: true });
  Object.defineProperty(event, "dataTransfer", { value: { files, types: ["Files"] } });
  target.contentDOM.dispatchEvent(event);
  return event;
}

describe("docxDropExtension", () => {
  it("hands a dropped .docx to the caller and stops the browser from opening it", () => {
    const onWordFile = vi.fn();
    const file = new File(["x"], "old-sop.docx");
    const event = drop(createView(onWordFile), [file]);
    expect(onWordFile).toHaveBeenCalledWith(file);
    expect(event.defaultPrevented).toBe(true);
  });

  it("also takes a .doc so the window can explain why it cannot be read", () => {
    const onWordFile = vi.fn();
    drop(createView(onWordFile), [new File(["x"], "old.doc")]);
    expect(onWordFile).toHaveBeenCalledOnce();
  });

  it("leaves other files alone", () => {
    const onWordFile = vi.fn();
    drop(createView(onWordFile), [new File(["x"], "picture.png", { type: "image/png" })]); // 그 뒤는 CodeMirror와 그림 놓기(cm-paste)의 몫
    expect(onWordFile).not.toHaveBeenCalled();
  });

  it("accepts a drag of files over the editor so the drop is delivered", () => {
    const target = createView(vi.fn());
    const event = new Event("dragover", { bubbles: true, cancelable: true });
    Object.defineProperty(event, "dataTransfer", { value: { files: [], types: ["Files"] } });
    target.contentDOM.dispatchEvent(event);
    expect(event.defaultPrevented).toBe(true);
  });
});
