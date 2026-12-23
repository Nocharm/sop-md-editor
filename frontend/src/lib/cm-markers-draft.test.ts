// 초안 표시가 든 표지 `{#b-… .ai-draft}`(D73) — 한 덩어리로 경고 색이 붙고, 흔한 편집을 해도 표시가 AI의 글 곁에 남는다. 편집기가 보내는 글과 서버가 돌려주는 고침은
// backend 시험과 같은 파일(draft_edits.json)로 본다 — 글쇠가 만드는 글이 달라지면 여기서, 저장의 답이 달라지면 backend에서 깨진다.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { markdown } from "@codemirror/lang-markdown";
import { ChangeSet, EditorState } from "@codemirror/state";
import { EditorView, runScopeHandlers } from "@codemirror/view";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import type { TextEdit } from "./api-documents";
import { editorSetup } from "./cm-history";
import { blockMarkerExtension } from "./cm-markers";
import { pasteExtension } from "./cm-paste";
import { dispatchInsertion } from "./cm-slash-menu";
import { buildServerEditSpec, mapServerEdits } from "./editor-sync";
import { sanitizePreviewHtml } from "./preview-html";

vi.mock("./id", () => ({ genId: () => "c0ffee00-0000-4000-8000-000000000000" })); // 일부만 잘라낸 글 · 베껴 붙인 글의 새 표지

interface DraftEditCase {
  name: string;
  start: string;
  saves: { typed: string; id_edits: TextEdit[]; saved: string }[];
}

const CASES_PATH = resolve(import.meta.dirname, "../../../backend/tests/documents/draft_edits.json");
const cases = JSON.parse(readFileSync(CASES_PATH, "utf8")) as DraftEditCase[];
const KEY_CODES: Record<string, number> = { Enter: 13, Backspace: 8, Delete: 46 };

function mountEditor(doc: string): EditorView {
  const parent = document.createElement("div");
  document.body.append(parent);
  const extensions = [editorSetup, markdown(), EditorView.lineWrapping, blockMarkerExtension(), pasteExtension({ canUploadImages: false, uploadImage: () => Promise.reject(new Error("no upload in this test")), onNote: () => {} })];
  return new EditorView({ parent, state: EditorState.create({ doc, extensions }) });
}

function readDoc(view: EditorView): string {
  return view.state.doc.toString();
}

/** 글의 첫 자리(뒤로 offset)에 커서를 — to가 있으면 거기까지 고른다 */
function select(view: EditorView, text: string, { offset = 0, until }: { offset?: number; until?: string } = {}): void {
  const from = readDoc(view).indexOf(text) + offset;
  view.dispatch({ selection: { anchor: from, head: until === undefined ? from : readDoc(view).indexOf(until, from) + until.length } });
}

function press(view: EditorView, key: string, { times = 1, isCtrl = false } = {}): void {
  for (let turn = 0; turn < times; turn += 1) {
    const init = { key, keyCode: KEY_CODES[key] ?? key.toUpperCase().charCodeAt(0), ctrlKey: isCtrl, bubbles: true, cancelable: true };
    runScopeHandlers(view, new KeyboardEvent("keydown", init), "editor");
  }
}

function type(view: EditorView, text: string): void {
  for (const char of text) {
    const { from, to } = view.state.selection.main;
    view.dispatch(view.state.update({ changes: { from, to, insert: char }, selection: { anchor: from + char.length }, userEvent: "input.type" }));
  }
}

function sendClipboard(view: EditorView, kind: "cut" | "paste", data: Map<string, string>): void {
  const event = new Event(kind, { bubbles: true, cancelable: true });
  const clipboardData = { files: [], getData: (format: string) => data.get(format) ?? "", setData: (format: string, text: string) => data.set(format, text) };
  Object.defineProperty(event, "clipboardData", { value: clipboardData });
  view.contentDOM.dispatchEvent(event);
}

function cut(view: EditorView, text: string): string {
  const data = new Map<string, string>();
  select(view, text, { until: text });
  sendClipboard(view, "cut", data);
  return data.get("text/plain") ?? "";
}

function pasteText(view: EditorView, text: string): void {
  view.dispatch(view.state.replaceSelection(text), { userEvent: "input.paste" });
}

/** 자동 저장이 하는 일 — 편집기 글이 그 글인지 보고, 서버의 고침을 되돌리기 기록 밖에서 얹는다 */
function save(view: EditorView, { typed, id_edits, saved }: DraftEditCase["saves"][number]): void {
  expect(readDoc(view)).toBe(typed);
  const changes = mapServerEdits(id_edits, typed.length, ChangeSet.empty(typed.length));
  if (changes.length > 0) view.dispatch(buildServerEditSpec(changes));
  expect(readDoc(view)).toBe(saved);
}

const undo = (view: EditorView) => press(view, "z", { isCtrl: true });
const TABLE_START = "| Item";
const COPIED = "Weigh the material. {#b-aaaa .ai-draft}\n";
let clipboard = "";

// 사례마다 저장 사이에 사람이 하는 일
const EDITS: Record<string, ((view: EditorView) => void)[]> = {
  "Backspace at the line end": [(view) => (select(view, ".ai-draft}", { offset: ".ai-draft}".length }), press(view, "Backspace"))],
  "Delete in front of the marker": [(view) => (select(view, "%.", { offset: 2 }), press(view, "Delete"))],
  "words and a new paragraph at the end": [
    (view) => {
      select(view, ".ai-draft}", { offset: ".ai-draft}".length });
      type(view, " Record it.");
      press(view, "Enter", { times: 2 });
      type(view, "My own new paragraph.");
    },
  ],
  "words and the next list item": [
    (view) => {
      select(view, ".ai-draft}", { offset: ".ai-draft}".length });
      type(view, " Record it.");
      press(view, "Enter");
      type(view, "Tell the supervisor.");
    },
  ],
  "a split in the middle, saved and undone": [(view) => (select(view, "Record"), press(view, "Enter", { times: 2 })), undo],
  "Enter at the start of a table": [(view) => (select(view, TABLE_START), press(view, "Enter"))],
  "Enter on the marker line of a table": [(view) => (select(view, "\n"), press(view, "Enter"))],
  "a caption typed at the start of a table": [(view) => (select(view, TABLE_START), type(view, "Table 1. Limits"), press(view, "Enter"))],
  "a caption typed on the marker line of a table": [(view) => (select(view, "\n"), type(view, "Table 1. Limits"))],
  "Backspace at the start of a table": [(view) => (select(view, TABLE_START), press(view, "Backspace"))],
  "Backspace at the start of a flowchart": [(view) => (select(view, "```"), press(view, "Backspace"))],
  "the insert toolbar on the marker line of a table": [(view) => (select(view, "{#"), dispatchInsertion(view, "heading", { level: 2 }))],
  "two paragraphs joined, saved and undone": [(view) => (select(view, "Human"), press(view, "Backspace", { times: 2 })), undo],
  "the text wrapped in a box": [(view) => (select(view, "Weigh", { until: "material." }), dispatchInsertion(view, "note"))],
  "a table pasted in front of the marker": [
    (view) => {
      select(view, "material.", { offset: "material.".length });
      sendClipboard(view, "paste", new Map([["text/html", "<table><tr><td>x</td><td>y</td></tr><tr><td>1</td><td>2</td></tr></table>"]]));
    },
  ],
  "the text cut into another paragraph": [
    (view) => {
      const text = cut(view, "Weigh the material. Record the weight.");
      select(view, "Human.", { offset: "Human.".length });
      pasteText(view, " " + text);
    },
  ],
  "the text cut, saved, then pasted into another paragraph": [
    (view) => {
      clipboard = cut(view, "Weigh the material. Record the weight.");
    },
    (view) => (select(view, "Human.", { offset: "Human.".length }), pasteText(view, " " + clipboard)),
  ],
  "one sentence cut, saved, then pasted into another paragraph": [
    (view) => {
      clipboard = cut(view, "Record the weight.");
    },
    (view) => (select(view, "Human.", { offset: "Human.".length }), pasteText(view, " " + clipboard)),
  ],
  "the paragraph copied with its marker, saved and undone": [(view) => (view.dispatch({ selection: { anchor: view.state.doc.length } }), pasteText(view, COPIED)), undo],
  "only the text deleted, saved and undone": [(view) => (select(view, "Weigh", { until: "material." }), press(view, "Delete")), undo],
  "only the text deleted, saved, then written again": [
    (view) => (select(view, "Weigh", { until: "material." }), press(view, "Backspace")),
    (view) => (view.dispatch({ selection: { anchor: 0 } }), type(view, "My own words.")),
  ],
  "the text dragged into another paragraph": [
    (view) => {
      const text = "Weigh the material. Record the weight.";
      const from = readDoc(view).indexOf(text);
      view.dispatch({ changes: [{ from: "Human.".length, insert: " " + text }, { from, to: from + text.length }], userEvent: "move.drop" });
    },
  ],
  "a table cut from the end of its marker line, saved, then pasted": [
    (view) => {
      clipboard = cut(view, "\n| Item | Limit |\n|---|---|\n| Weight | 5 kg |");
    },
    (view) => (view.dispatch({ selection: { anchor: "Human. {#b-bbbb}\n\n".length } }), pasteText(view, clipboard)),
  ],
  "a pause behind a space, saved, then the next words": [(view) => (view.dispatch({ selection: { anchor: view.state.doc.length } }), type(view, "Weigh ")), (view) => type(view, "the material.")],
  "confirmed, saved and undone": [
    (view) => {
      const from = readDoc(view).indexOf(" .ai-draft");
      view.dispatch({ changes: { from, to: from + " .ai-draft".length }, userEvent: "check.fix" }); // 검사 판의 "확인"
    },
    undo,
  ],
};

// jsdom에는 글자 자리가 없다 — 줄을 재는 글쇠(Enter · Backspace의 굴림)가 던지지 않게
beforeAll(() => {
  Range.prototype.getClientRects = () => [] as unknown as DOMRectList;
  Range.prototype.getBoundingClientRect = () => new DOMRect();
});

afterEach(() => {
  document.body.replaceChildren();
});

describe("draft markers", () => {
  it("shows a draft marker as a tag and hides the plain one", () => {
    const view = mountEditor("Weigh. {#b-aaaa .ai-draft}\n\n본문 {#b-bbbb}\n\n{#b-cccc .other}\n");
    expect([...view.contentDOM.querySelectorAll(".cm-draft-tag")].map((node) => node.textContent)).toEqual(["draft"]);
    expect([...view.contentDOM.querySelectorAll(".cm-line")].map((node) => node.textContent)).toEqual(["Weigh. draft", "", "본문 ", "", "{#b-cccc .other}", ""]);
    view.destroy();
  });

  it("keeps the draft attribute through the sanitizer", () => {
    expect(sanitizePreviewHtml('<p data-line="0" data-block-id="b-aaaa" data-ai-draft="true">x</p>')).toContain('data-ai-draft="true"');
  });
});

describe("an unconfirmed draft through the editor and the save", () => {
  it("has an edit for every case the backend checks", () => {
    expect(Object.keys(EDITS).sort()).toEqual(cases.map(({ name }) => name).sort());
  });

  it.each(cases)("$name", ({ name, start, saves }) => {
    const view = mountEditor(start);
    expect(EDITS[name]).toHaveLength(saves.length);
    saves.forEach((step, turn) => {
      EDITS[name][turn](view);
      save(view, step);
    });
    view.destroy();
  });
});

describe("deleting around a draft marker", () => {
  const AI = "Weigh the material. {#b-aaaa .ai-draft}";
  const DOC = AI + "\n\nHuman text. {#b-bbbb}\n";
  const TABLE = "{#b-tttt .ai-draft}\n| Item | Limit |\n|---|---|\n| Weight | 5 kg |\n";

  it.each([
    ["a part of the text with the marker", DOC, "material", ".ai-draft}", "Weigh the  {#b-aaaa .ai-draft}\n\nHuman text. {#b-bbbb}\n"],
    ["the marker alone", DOC, "{#b-aaaa", ".ai-draft}", DOC],
    ["from the middle of the draft into the next paragraph", DOC, "material", "Human ", "Weigh the  {#b-aaaa .ai-draft}text. {#b-bbbb}\n"],
    ["a table's marker line with its first row", TABLE, "{#b-tttt", "Limit |", "{#b-tttt .ai-draft}\n\n|---|---|\n| Weight | 5 kg |\n"],
  ])("keeps the marker while some of its text is left — %s", (_, doc, from, until, left) => {
    const view = mountEditor(doc);
    select(view, from, { until });
    press(view, "Delete");
    expect(readDoc(view)).toBe(left);
    view.destroy();
  });

  it("lets the marker go with all of its text", () => {
    const view = mountEditor(DOC);
    select(view, "Weigh", { until: ".ai-draft}" });
    press(view, "Delete");
    expect(readDoc(view)).toBe("\n\nHuman text. {#b-bbbb}\n");
    view.destroy();
  });

  it("types over a part of the text in front of the marker, and Enter there starts the next line behind it", () => {
    const view = mountEditor(DOC);
    select(view, "material", { until: ".ai-draft}" });
    type(view, "mix");
    expect(readDoc(view)).toBe("Weigh the mix {#b-aaaa .ai-draft}\n\nHuman text. {#b-bbbb}\n");
    select(view, "mix", { until: ".ai-draft}" });
    press(view, "Enter");
    expect(readDoc(view)).toBe("Weigh the  {#b-aaaa .ai-draft}\n\n\nHuman text. {#b-bbbb}\n");
    view.destroy();
  });

  it("removes the marker of a paragraph once Backspace has emptied it", () => {
    const view = mountEditor("Human. {#b-bbbb}\n\nAI {#b-aaaa .ai-draft}\n");
    select(view, ".ai-draft}", { offset: ".ai-draft}".length });
    press(view, "Backspace", { times: 3 });
    expect(readDoc(view)).toBe("Human. {#b-bbbb}\n\n\n");
    view.destroy();
  });

  it("does not glue a table's marker line to the text above it", () => {
    const view = mountEditor("Human. {#b-bbbb}\n" + TABLE);
    select(view, "| Item");
    press(view, "Backspace"); // 지울 빈 줄이 없다 — 위 글의 끝으로 가기만 한다
    expect([readDoc(view), view.state.selection.main.head]).toEqual(["Human. {#b-bbbb}\n" + TABLE, "Human.".length]);
    select(view, "}\n", { offset: 1 });
    press(view, "Delete");
    expect(readDoc(view)).toBe("Human. {#b-bbbb}\n" + TABLE);
    view.destroy();
  });

  it("cuts one word of a draft without a marker", () => {
    const view = mountEditor(DOC);
    select(view, "material", { until: "material" });
    const data = new Map<string, string>();
    sendClipboard(view, "cut", data);
    expect(data.has("text/plain")).toBe(false); // CodeMirror에 맡긴다
    view.destroy();
  });

  it("cuts a whole table with the marker line above it", () => {
    const view = mountEditor(TABLE);
    expect(cut(view, TABLE.slice(TABLE.indexOf("|"), -1))).toBe(TABLE.slice(0, -1));
    expect(readDoc(view)).toBe("\n");
    view.destroy();
  });

  it.each([
    ["selected", (view: EditorView) => select(view, "{#b-n226", { until: ".ai-draft}" })],
    ["behind it", (view: EditorView) => select(view, "{#b-n226 .ai-draft}", { offset: "{#b-n226 .ai-draft}".length })],
  ])("deletes marker letters an undo left inside a flowchart, %s — they are code there and nothing else can remove them", (_, place) => {
    const flow = '{#b-ffff}\n```mermaid\nflowchart TD\n    n1["Weigh"]\n{#b-n226 .ai-draft}\n```\n';
    const view = mountEditor(flow);
    place(view);
    press(view, "Backspace");
    expect(readDoc(view)).toBe(flow.replace("{#b-n226 .ai-draft}", ""));
    view.destroy();
  });

  it("makes room above a table's marker line before an IME composes there", () => {
    const view = mountEditor(TABLE);
    select(view, "\n");
    view.contentDOM.dispatchEvent(new KeyboardEvent("keydown", { key: "Process", keyCode: 229, bubbles: true }));
    expect([readDoc(view), view.state.selection.main.head]).toEqual(["\n" + TABLE, 0]);
    view.destroy();
  });

  it("leaves the marker out of a selection an IME is about to replace", () => {
    const view = mountEditor(DOC);
    select(view, "material", { until: ".ai-draft}" });
    view.contentDOM.dispatchEvent(new KeyboardEvent("keydown", { key: "Process", keyCode: 229, bubbles: true }));
    const { from, to } = view.state.selection.main;
    expect(view.state.sliceDoc(from, to)).toBe("material.");
    view.destroy();
  });
});
