// 원문의 왼쪽 막대 시험 — 온 줄 · 넣은 줄에만 서고, 치기 시작하면 사라지는지.
import { EditorView } from "@codemirror/view";
import { afterEach, describe, expect, it, vi } from "vitest";

import { arrivalExtension, goToPosition, showArrival } from "./cm-arrival";

let view: EditorView | null = null;

function createView(doc: string): EditorView {
  view = new EditorView({ parent: document.body, doc, extensions: [arrivalExtension({ insertEvent: "input.insert", fixEvent: "check.fix" })] });
  return view;
}

const readMarked = () => [...document.querySelectorAll(".cm-arrival")].map((line) => line.textContent);

afterEach(() => {
  view?.destroy();
  view = null;
});

describe("arrivalExtension", () => {
  it("marks the line it goes to, and every line of a table", () => {
    const editor = createView("가\n나\n| a |\n| - |\n\n끝");
    goToPosition(editor, 2);
    expect([readMarked(), editor.state.selection.main.head]).toEqual([["나"], 2]);
    goToPosition(editor, 4, 10);
    expect(readMarked()).toEqual(["| a |", "| - |"]);
  });

  it("keeps one bar over the blank line inside a box", () => {
    const editor = createView("가");
    editor.dispatch({ changes: { from: 1, insert: "\n\n::: why\n\n:::\n" }, userEvent: "input.insert" });
    expect(readMarked()).toEqual(["::: why", "", ":::"]);
  });

  it("draws again when it comes to the same line twice", () => {
    const editor = createView("가");
    const names = [0, 0].map((from) => {
      editor.dispatch({ effects: showArrival.of([{ from }]) });
      return document.querySelector(".cm-arrival")?.className;
    });
    expect(names[0]).not.toBe(names[1]);
  });

  it("leaves when the person types, but not when the app adds a marker", () => {
    const editor = createView("가\n나");
    goToPosition(editor, 0);
    editor.dispatch({ changes: { from: 3, insert: " {#b-aaaa}" } });
    expect(readMarked()).toEqual(["가"]);
    editor.dispatch({ changes: { from: 1, insert: "a" }, userEvent: "input.type" });
    expect(readMarked()).toEqual([]);
  });

  it("marks a new paragraph and a fix, not an icon put into a line", () => {
    const editor = createView("가 20분");
    editor.dispatch({ changes: { from: 1, insert: ":icon:" }, userEvent: "input.insert" });
    expect(readMarked()).toEqual([]);
    editor.dispatch({ changes: { from: editor.state.doc.length, insert: "\n\n새 조항" }, userEvent: "input.insert" });
    expect(readMarked()).toEqual(["새 조항"]); // 그 위의 글은 바뀌지 않았다
    editor.dispatch({ changes: { from: 0, to: 1, insert: "나" }, userEvent: "check.fix" });
    expect(readMarked()).toEqual(["나:icon: 20분"]);
  });

  it("does not draw an old mark again when its line comes back into sight", () => {
    const editor = createView("가\n나");
    const now = vi.spyOn(performance, "now").mockReturnValue(0);
    goToPosition(editor, 0);
    expect(readMarked()).toEqual(["가"]);
    now.mockReturnValue(60_000);
    editor.dispatch({ selection: { anchor: 2 } }); // 굴려 돌아온 때처럼 줄을 다시 그린다
    expect(readMarked()).toEqual([]);
    now.mockRestore();
  });

  it("clears the mark once it has faded", () => {
    const editor = createView("가");
    goToPosition(editor, 0);
    document.querySelector(".cm-arrival")?.dispatchEvent(Object.assign(new Event("animationend", { bubbles: true }), { animationName: "bar-fade" }));
    expect(readMarked()).toEqual([]);
  });
});
