// / 메뉴 — 줄 머리 "/" 읽기, 자동 완성 원천이 내는 항목, 넣기 한 거래(지울 "/…" 포함) · 읽기 전용 거절.
import { EditorState, type Extension } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { afterEach, describe, expect, it } from "vitest";

import { dispatchInsertion, INSERT_EVENT, readSlashQuery, slashMenuExtension } from "./cm-slash-menu";
import { INSERT_ITEMS } from "./insert-model";

type SlashSource = (context: { state: EditorState; pos: number }) => { from: number; to: number; options: { detail: string }[] } | null;

let views: EditorView[] = [];

afterEach(() => {
  views.forEach((view) => view.destroy());
  views = [];
});

function createView(doc: string, extensions: Extension[] = []): EditorView {
  const view = new EditorView({ state: EditorState.create({ doc, extensions }) });
  views.push(view);
  return view;
}

function completeAt(view: EditorView, pos: number) {
  const [source] = view.state.languageDataAt<SlashSource>("autocomplete", pos);
  return source({ state: view.state, pos });
}

const SLASH_MENU = slashMenuExtension({
  readItems: () => INSERT_ITEMS.filter((item) => item.kind !== "image"),
  readLabel: (item) => item.id,
  onPick: () => {},
});

describe("readSlashQuery", () => {
  it("reads a slash at the line head, after indentation only", () => {
    expect(readSlashQuery("/")).toEqual({ offset: 0, query: "" });
    expect(readSlashQuery("   /tab")).toEqual({ offset: 3, query: "tab" });
    expect(readSlashQuery("a /tab")).toBeNull();
    expect(readSlashQuery("/a b")).toBeNull();
    expect(readSlashQuery("//")).toBeNull();
  });
});

describe("slashMenuExtension", () => {
  it("offers the items the slash text matches and covers the slash text", () => {
    const view = createView("x\n  /war", [SLASH_MENU]);
    const result = completeAt(view, view.state.doc.length);
    expect(result?.options.map((option) => option.detail)).toEqual(["/warning"]);
    expect([result?.from, result?.to]).toEqual([4, 8]);
  });

  it("offers nothing the items leave out, off the line head or in a read-only editor", () => {
    expect(completeAt(createView("/picture", [SLASH_MENU]), 8)).toBeNull();
    expect(completeAt(createView("a /h", [SLASH_MENU]), 4)).toBeNull();
    expect(completeAt(createView("/", [SLASH_MENU, EditorState.readOnly.of(true)]), 1)).toBeNull();
  });
});

describe("dispatchInsertion", () => {
  it("removes the slash text and inserts in one transaction marked as an insert", () => {
    const events: boolean[] = [];
    const view = createView("a\n/h2", [EditorView.updateListener.of((update) => update.transactions.forEach((tr) => events.push(tr.isUserEvent(INSERT_EVENT))))]);
    view.dispatch({ selection: { anchor: 5 } });
    events.length = 0;
    expect(dispatchInsertion(view, "heading", { level: 2, remove: { from: 2, to: 5 } })).toBe(true);
    expect(view.state.doc.toString()).toBe("a\n\n## ");
    expect(view.state.selection.main.head).toBe(6);
    expect(events).toEqual([true]);
  });

  it("separates the block from the paragraph below with a blank line", () => {
    const view = createView("## h\npara");
    view.dispatch({ selection: { anchor: 4 } });
    expect(dispatchInsertion(view, "table", { payload: "| a |\n| --- |" })).toBe(true);
    expect(view.state.doc.toString()).toBe("## h\n\n| a |\n| --- |\n\npara");
  });

  it("inserts under the line of a given place", () => {
    const view = createView("ab\ncd");
    expect(dispatchInsertion(view, "image", { at: 5, payload: "![](asset:a-abcdefgh)" })).toBe(true);
    expect(view.state.doc.toString()).toBe("ab\ncd\n\n![](asset:a-abcdefgh)");
  });

  it("refuses to insert into a read-only editor", () => {
    const view = createView("a", [EditorState.readOnly.of(true)]);
    expect(dispatchInsertion(view, "hr")).toBe(false);
    expect(view.state.doc.toString()).toBe("a");
  });
});
