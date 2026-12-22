// 붙여넣기 확장 — 서식 글은 바꿔 넣되 블록(표 · 제목 · 목록)은 앞뒤 글과 빈 줄로 가르고, 글만 오면 CodeMirror에 맡긴다. 잠긴 사이 다 올라간 그림은 풀린 뒤 제자리에.
import { Compartment, EditorState, type Extension } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { installRangeBoxes } from "@/test-utils/review-page";

import { pasteExtension, type PasteNote } from "./cm-paste";

let view: EditorView | null = null;
const notes: (PasteNote | null)[] = [];

beforeEach(installRangeBoxes); // 답을 기다리는 사이 CodeMirror가 다음 틀에서 잰다

afterEach(() => {
  view?.destroy();
  view = null;
  notes.length = 0;
});

function createView(doc: string, anchor: number, uploadImage?: (file: File) => Promise<string>, extra: Extension = []): EditorView {
  const extension = pasteExtension({ canUploadImages: uploadImage !== undefined, uploadImage: uploadImage ?? (() => Promise.reject(new Error("no upload"))), onNote: (note) => notes.push(note) });
  view = new EditorView({ state: EditorState.create({ doc, selection: { anchor }, extensions: [extension, extra] }), parent: document.body });
  return view;
}

function paste(target: EditorView, data: Record<string, string>, files: File[] = []): void {
  const event = new Event("paste", { bubbles: true, cancelable: true });
  Object.defineProperty(event, "clipboardData", { value: { getData: (type: string) => data[type] ?? "", files } });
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

describe("pictures that finish uploading while the source is locked", () => {
  const lock = new Compartment();
  const setLocked = (target: EditorView, isLocked: boolean) => target.dispatch({ effects: lock.reconfigure(EditorState.readOnly.of(isLocked)) });
  const settle = () => new Promise((resolve) => setTimeout(resolve, 0));

  it("wait, follow the text the server puts in meanwhile, and go in — in the order they were picked — once it is open", async () => {
    const uploads: ((id: string) => void)[] = [];
    const target = createView("가\n\n나\n", 1, () => new Promise((resolve) => uploads.push(resolve)), lock.of([]));
    paste(target, {}, [new File(["1"], "1.png", { type: "image/png" }), new File(["2"], "2.png", { type: "image/png" })]);
    setLocked(target, true);
    uploads[0]("a-first000");
    uploads[1]("a-second00");
    await settle();
    expect(target.state.doc.toString()).toBe("가\n\n나\n");
    expect(notes).toEqual([{ kind: "uploading" }, { kind: "uploading" }]);

    target.dispatch({ changes: { from: 0, insert: "서버가 넣은 줄\n\n" } });
    setLocked(target, false);
    await settle();
    expect(target.state.doc.toString()).toBe("서버가 넣은 줄\n\n가\n\n![](asset:a-first000)\n\n![](asset:a-second00)\n\n나\n");
    expect(notes.at(-1)).toBeNull();
  });

  it("do nothing when the editor closed before it was open again", async () => {
    let finish: (id: string) => void = () => {};
    const target = createView("가\n", 1, () => new Promise((resolve) => (finish = resolve)), lock.of([]));
    paste(target, {}, [new File(["1"], "1.png", { type: "image/png" })]);
    setLocked(target, true);
    finish("a-first000");
    await settle();
    setLocked(target, false);
    target.destroy();
    await settle();
    expect(target.state.doc.toString()).toBe("가\n");
  });
});
