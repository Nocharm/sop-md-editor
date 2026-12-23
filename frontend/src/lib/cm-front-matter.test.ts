// 문서 머리 보기 시험 — 머리의 끝 찾기, 칸 이름을 화면 말로, 이름을 지키는 커서와 지우기.
import { EditorSelection, EditorState } from "@codemirror/state";
import { EditorView, runScopeHandlers } from "@codemirror/view";
import { afterEach, describe, expect, it } from "vitest";

import { frontMatterExtension, readHead } from "./cm-front-matter";

const HEAD = '---\ndoc_no: "SOP-1"\ntitle: ""\nother: x\n---\n\n# 1 목적\n';
let view: EditorView | null = null;

function open(doc: string, anchor = 0): EditorView {
  view = new EditorView({ parent: document.body, state: EditorState.create({ doc, selection: { anchor }, extensions: frontMatterExtension((name) => "[" + name + "]") }) });
  return view;
}

function press(target: EditorView, key: string): boolean {
  return runScopeHandlers(target, new KeyboardEvent("keydown", { key }), "editor");
}

afterEach(() => {
  view?.destroy();
  view = null;
});

describe("readHead", () => {
  it("finds the header and the fields the screen has a name for", () => {
    const { doc } = EditorState.create({ doc: HEAD });
    expect(readHead(doc)).toEqual({ lines: 5, keys: [{ name: "doc_no", from: 4, to: 12 }, { name: "title", from: 20, to: 27 }] });
  });

  it("reads a text without a closed header as body", () => {
    for (const doc of ["", "# 1", "---\ntitle: a\n", "text\n---\ntitle: a\n---\n"]) expect(readHead(EditorState.create({ doc }).doc).lines).toBe(0);
  });
});

describe("frontMatterExtension", () => {
  it("shows names instead of codes and leaves the text as it is", () => {
    const shown = open(HEAD);
    expect([...shown.dom.querySelectorAll(".cm-front-key")].map((key) => key.textContent)).toEqual(["[doc_no]", "[title]"]);
    expect(shown.dom.querySelectorAll(".cm-front-matter")).toHaveLength(5);
    expect(shown.state.doc.toString()).toBe(HEAD);
  });

  it("keeps the cursor in the value and the name in the text", () => {
    const shown = open(HEAD, 27);
    expect(press(shown, "Backspace")).toBe(true);
    shown.dispatch({ selection: EditorSelection.cursor(20) }); // 값 머리에서 왼쪽 — 앞 줄 끝으로
    expect(shown.state.selection.main.head).toBe(19);
    shown.dispatch({ selection: EditorSelection.cursor(4) }); // 줄 머리로 온 커서는 값 앞으로
    expect(shown.state.selection.main.head).toBe(12);
    shown.dispatch({ selection: { anchor: 0, head: 20 } }); // 고른 범위는 그대로
    expect(shown.state.selection.main.head).toBe(20);
    expect(shown.state.doc.toString()).toBe(HEAD);
  });

  it("leaves the keys of the body alone", () => {
    const shown = open(HEAD, HEAD.length);
    expect(press(shown, "Backspace")).toBe(false);
  });
});
