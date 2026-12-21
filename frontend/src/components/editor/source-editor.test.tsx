// 원문 편집 화면 이음 시험 — 진짜 React · CodeMirror(jsdom)에서 저장 · 읽기 전용 · 충돌, 미리보기 · 검사 칸 · 고침 · 번호 다시 매기기 · PDF 받기를 fetch 스텁으로 본다.
import { EditorView } from "@codemirror/view";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { SourceView } from "@/lib/api-documents";
import type { Issue, PreviewOut } from "@/lib/api-preview";
import { I18nProvider } from "@/lib/i18n";
import { MESSAGES } from "@/lib/i18n-messages";

import { SourceEditor } from "./source-editor";

const SOURCE: SourceView = {
  lang: "ko",
  source: "가\n",
  version: 1,
  author_login: "writer.one",
  author_name: "Writer One",
  updated_at: "2026-12-21T12:00:00+09:00",
  can_write: true,
};

const EMPTY_PREVIEW: PreviewOut = { html: "", checks: [], blocks: [] };
const SAVE = "PUT /api/revisions/7/sources/ko";
const PREVIEW = "POST /api/revisions/7/preview";
const RENUMBER = "POST /api/revisions/7/renumber";
const PDF = "GET /api/revisions/7/pdf?lang=ko";
const TABLE_PARSE = "POST /api/dialect/tables/parse";
const TABLE_FORMAT = "POST /api/dialect/tables/format";
const ICONS = "GET /api/icons";
const ASSETS = "POST /api/documents/3/assets";
const ICON_IMAGE_RE = /^GET \/api\/icons\/[^/]+\/image$/; // 원문의 :icon[키] 옆 작은 그림

type Route = (init: RequestInit | undefined) => Response | Promise<Response>;

let root: Root | null = null;
let host: HTMLDivElement;
const realUrl = { create: URL.createObjectURL, revoke: URL.revokeObjectURL }; // jsdom에는 없을 수 있다 — 시험 뒤 그대로 돌려놓는다

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status });
}

function picture(): Response {
  return new Response(new Blob(["png"], { type: "image/png" }), { status: 200 });
}

/** "METHOD /path" → 답. 미리보기는 따로 주지 않으면 빈 미리보기 */
function stubApi(routes: Record<string, Route>) {
  const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
    const key = `${init?.method ?? "GET"} ${String(input)}`;
    const route = routes[key] ?? (key === PREVIEW ? () => json(200, EMPTY_PREVIEW) : ICON_IMAGE_RE.test(key) ? () => picture() : undefined);
    if (!route) throw new Error(`no stub for ${key}`);
    return route(init);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function findCall(fetchMock: ReturnType<typeof stubApi>, key: string): RequestInit | undefined {
  const call = fetchMock.mock.calls.find(([input, init]) => `${init?.method ?? "GET"} ${String(input)}` === key);
  if (!call) throw new Error(`${key} was not called`);
  return call[1];
}

function makeIssue(code: string, severity: Issue["severity"], line: number, extra: Partial<Issue> = {}): Issue {
  return { code, severity, line, args: {}, block_id: null, fix: [], ...extra };
}

async function settle() {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

async function mount(source: SourceView = SOURCE, onReload: () => void = () => {}) {
  await act(async () => {
    root = createRoot(host);
    root.render(
      <I18nProvider>
        <SourceEditor documentId={3} revisionId={7} revisionState="draft" source={source} onReload={onReload} />
      </I18nProvider>,
    );
  });
  await settle();
  const content = host.querySelector(".cm-content");
  const view = content instanceof HTMLElement ? EditorView.findFromDOM(content) : null;
  if (!view) throw new Error("the editor was not mounted");
  return view;
}

async function typeAt(view: EditorView, from: number, insert: string) {
  await act(async () => {
    view.dispatch({ changes: { from, insert } });
  });
}

async function typeAndSave(view: EditorView) {
  await typeAt(view, 1, "!");
  await act(async () => {
    window.dispatchEvent(new KeyboardEvent("keydown", { key: "s", code: "KeyS", ctrlKey: true }));
  });
}

async function pressUndo(view: EditorView) {
  await act(async () => {
    view.contentDOM.dispatchEvent(new KeyboardEvent("keydown", { key: "z", code: "KeyZ", ctrlKey: true, bubbles: true, cancelable: true }));
  });
}

async function clickTestId(id: string) {
  const element = host.querySelector<HTMLElement>(`[data-testid="${id}"]`);
  if (!element) throw new Error(`${id} is not on the screen`);
  await act(async () => {
    element.click();
  });
  await settle();
}

function readTestId(id: string): string | null {
  return host.querySelector(`[data-testid="${id}"]`)?.textContent ?? null;
}

function findTestId<T extends HTMLElement>(id: string): T {
  const element = host.querySelector<T>(`[data-testid="${id}"]`);
  if (!element) throw new Error(`${id} is not on the screen`);
  return element;
}

/** React가 듣는 입력 사건으로 값을 바꾼다 — 값 setter를 거쳐야 React가 바뀜을 본다 */
async function changeValue(id: string, value: string) {
  const element = findTestId<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>(id);
  const proto = Object.getPrototypeOf(element) as object;
  Object.getOwnPropertyDescriptor(proto, "value")?.set?.call(element, value);
  await act(async () => {
    element.dispatchEvent(new Event(element instanceof HTMLSelectElement ? "change" : "input", { bubbles: true }));
  });
  await settle();
}

async function paste(view: EditorView, data: Record<string, string>, files: File[] = []) {
  const event = new Event("paste", { bubbles: true, cancelable: true });
  Object.defineProperty(event, "clipboardData", { value: { getData: (type: string) => data[type] ?? "", files } });
  await act(async () => {
    view.contentDOM.dispatchEvent(event);
  });
  await settle();
}

function readJsonBody(fetchMock: ReturnType<typeof stubApi>, key: string): unknown {
  return JSON.parse(String(findCall(fetchMock, key)?.body));
}

function makeGrid(rows: string[][]) {
  return {
    aligns: rows[0].map(() => ""),
    header_rows: 1,
    rows: rows.map((row) => row.map((text) => ({ text, colspan: 1, rowspan: 1, covered: false }))),
  };
}

beforeEach(() => {
  Reflect.set(globalThis, "IS_REACT_ACT_ENVIRONMENT", true); // React가 act 밖 갱신을 경고하게
  window.localStorage.clear();
  host = document.createElement("div");
  document.body.append(host);
  // jsdom에는 <dialog>.showModal이 없을 수 있다 — 모달은 열림만 표시한다
  HTMLDialogElement.prototype.showModal ??= function showModal(this: HTMLDialogElement) {
    this.setAttribute("open", "");
  };
  // jsdom에는 글 범위의 자리 재기가 없다 — CodeMirror가 커서 자리로 굴릴 때(scrollIntoView) 다음 틀에서 잰다
  Range.prototype.getClientRects ??= () => document.createElement("span").getClientRects();
  Range.prototype.getBoundingClientRect ??= () => document.createElement("span").getBoundingClientRect();
  URL.createObjectURL = vi.fn(() => "blob:test/picture");
  URL.revokeObjectURL = vi.fn();
});

afterEach(async () => {
  await act(async () => root?.unmount());
  root = null;
  URL.createObjectURL = realUrl.create;
  URL.revokeObjectURL = realUrl.revoke;
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  document.body.replaceChildren();
});

describe("SourceEditor — saving", () => {
  it("saves on Ctrl+S, puts the server marker in the text and shows the saved time", async () => {
    const fetchMock = stubApi({
      [SAVE]: () => json(200, { version: 2, id_edits: [{ start: 2, end: 2, text: " {#b-aaaa}" }], saved_at: "2026-12-21T13:05:00+09:00" }),
    });
    const view = await mount();
    await typeAt(view, 1, "!");
    expect(readTestId("editor-save-status")).toBe(MESSAGES.en["editor.status.unsaved"]);

    await act(async () => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "s", code: "KeyS", ctrlKey: true }));
    });
    expect(JSON.parse(String(findCall(fetchMock, SAVE)?.body))).toEqual({ source: "가!\n", base_version: 1 });
    expect(view.state.doc.toString()).toBe("가! {#b-aaaa}\n");
    expect(readTestId("editor-save-status")).toBe("Saved 13:05");
  });

  it("starts read-only for someone who is not the author and says why", async () => {
    stubApi({});
    const view = await mount({ ...SOURCE, can_write: false });
    expect(view.state.readOnly).toBe(true);
    expect(readTestId("editor-readonly-reason")).toBe("Only the author (Writer One) can edit this source.");
    expect(readTestId("editor-save-status")).toBe(MESSAGES.en["editor.status.readonly"]);
  });

  it("locks the editor when the server refuses the writer", async () => {
    stubApi({ [SAVE]: () => json(403, { detail: { code: "not_author" } }) });
    const view = await mount();
    expect(view.state.readOnly).toBe(false);
    await typeAndSave(view);
    expect(view.state.readOnly).toBe(true);
    expect(readTestId("editor-readonly-reason")).toBe(MESSAGES.en["rule.not_author"]);
  });

  it("shows why a refused save was not saved", async () => {
    stubApi({ [SAVE]: () => json(422, { detail: [{ type: "string_too_long", loc: ["body", "source"], msg: "too long" }] }) });
    const view = await mount();
    await typeAndSave(view);
    expect(readTestId("editor-save-status")).toBe(`Not saved — ${MESSAGES.en["status.422"]}`);
    expect(view.state.readOnly).toBe(false);
  });

  it("shows the conflict bar and reopens the saved text only after confirming", async () => {
    stubApi({ [SAVE]: () => json(409, { detail: { code: "version_conflict", current_version: 5 } }) });
    const onReload = vi.fn();
    const view = await mount(SOURCE, onReload);
    await typeAndSave(view);
    expect(readTestId("editor-conflict")).toContain("now version 5");
    expect(view.state.readOnly).toBe(false);

    await act(async () => {
      host.querySelector<HTMLButtonElement>('[data-testid="editor-conflict-reload"]')?.click();
    });
    expect(onReload).not.toHaveBeenCalled();
    await act(async () => {
      document.querySelector<HTMLButtonElement>('[data-testid="editor-conflict-confirm-ok"]')?.click();
    });
    expect(onReload).toHaveBeenCalledTimes(1);
  });
});

describe("SourceEditor — preview and checks", () => {
  it("asks for the preview of this source and shows the server HTML without what the sanitizer removes", async () => {
    const fetchMock = stubApi({
      [PREVIEW]: () => json(200, { ...EMPTY_PREVIEW, html: '<h2 data-line="0" data-block-id="b-aaaa">T</h2><p data-line="2">x<img src=x onerror=alert(1)></p>' }),
    });
    await mount();
    expect(JSON.parse(String(findCall(fetchMock, PREVIEW)?.body))).toEqual({ lang: "ko", source: "가\n" });
    const pane = host.querySelector('[data-testid="preview-pane"]');
    expect(pane?.querySelector("h2")?.dataset.blockId).toBe("b-aaaa");
    expect(pane?.innerHTML).not.toContain("onerror");
  });

  it("moves the cursor to the source line of a clicked preview block", async () => {
    stubApi({ [PREVIEW]: () => json(200, { ...EMPTY_PREVIEW, html: '<p data-line="0">a</p><p data-line="2">c</p>' }) });
    const view = await mount({ ...SOURCE, source: "a\n\nc\n" });
    await act(async () => {
      host.querySelector<HTMLElement>('[data-testid="preview-pane"] [data-line="2"]')?.click();
    });
    expect(view.state.selection.main.head).toBe(3);
  });

  it("counts blocking checks and warnings, lists blocking ones first and moves the cursor to a check's line", async () => {
    stubApi({
      [PREVIEW]: () =>
        json(200, { ...EMPTY_PREVIEW, checks: [makeIssue("why_outside_list", "warn", 0), makeIssue("code_fence", "block", 2, { args: { lang: "py" } })] }),
    });
    const view = await mount({ ...SOURCE, source: "a\nb\nc\n" });
    expect(readTestId("check-count-block")).toBe("Blocking 1");
    expect(readTestId("check-count-warn")).toBe("Warnings 1");
    expect(readTestId("check-item-0")).toContain("Line 3");
    expect(readTestId("check-item-0")).toContain(MESSAGES.en["check.code_fence"]);
    expect(readTestId("check-item-1")).toContain(MESSAGES.en["check.why_outside_list"]);

    await clickTestId("check-item-0");
    expect(view.state.selection.main.head).toBe(4);
  });

  it("says when there is nothing to fix", async () => {
    stubApi({});
    await mount();
    expect(readTestId("check-empty")).toBe(MESSAGES.en["check-panel.empty"]);
  });

  it("applies a check fix as the writer's own edit over text typed since the preview — unsaved and undoable", async () => {
    const merged = makeIssue("icon_merged", "warn", 0, { args: { key: "old", into: "new" }, fix: [{ start: 8, end: 11, text: "new" }] });
    stubApi({ [PREVIEW]: () => json(200, { ...EMPTY_PREVIEW, checks: [merged] }) });
    const view = await mount({ ...SOURCE, source: "x :icon[old] y\n" });
    await typeAt(view, 0, "AB");

    await clickTestId("check-fix-0");
    expect(view.state.doc.toString()).toBe("ABx :icon[new] y\n");
    expect(readTestId("editor-save-status")).toBe(MESSAGES.en["editor.status.unsaved"]);
    await pressUndo(view);
    expect(view.state.doc.toString()).toBe("ABx :icon[old] y\n");
  });

  it("offers no fixes and no renumbering on a read-only source", async () => {
    const merged = makeIssue("icon_merged", "warn", 0, { args: { key: "old", into: "new" }, fix: [{ start: 8, end: 11, text: "new" }] });
    stubApi({ [PREVIEW]: () => json(200, { ...EMPTY_PREVIEW, checks: [merged] }) });
    await mount({ ...SOURCE, source: "x :icon[old] y\n", can_write: false });
    expect(host.querySelector('[data-testid="check-item-0"]')).not.toBeNull();
    expect(host.querySelector('[data-testid="check-fix-0"]')).toBeNull();
    expect(host.querySelector<HTMLButtonElement>('[data-testid="renumber-run"]')?.disabled).toBe(true);
  });
});

describe("SourceEditor — renumbering", () => {
  it("sends the text, applies every renumbering edit at once and takes them all back with one undo", async () => {
    const fetchMock = stubApi({
      [RENUMBER]: () =>
        json(200, {
          edits: [
            { start: 3, end: 4, text: "1" },
            { start: 10, end: 11, text: "2" },
          ],
        }),
    });
    const view = await mount({ ...SOURCE, source: "## 4 A\n## 7 B\n" });
    await clickTestId("renumber-run");
    expect(JSON.parse(String(findCall(fetchMock, RENUMBER)?.body))).toEqual({ lang: "ko", source: "## 4 A\n## 7 B\n" });
    expect(view.state.doc.toString()).toBe("## 1 A\n## 2 B\n");
    await pressUndo(view);
    expect(view.state.doc.toString()).toBe("## 4 A\n## 7 B\n");
  });

  it("says so when the numbers are already in order, and why renumbering failed", async () => {
    let answer = json(200, { edits: [] });
    stubApi({ [RENUMBER]: () => answer });
    await mount({ ...SOURCE, source: "## 1 A\n" });
    await clickTestId("renumber-run");
    expect(readTestId("renumber-note")).toBe(MESSAGES.en["editor.renumber.none"]);

    answer = json(404, { detail: { code: "revision_not_found" } });
    await clickTestId("renumber-run");
    expect(readTestId("renumber-note")).toBe(`Could not renumber — ${MESSAGES.en["rule.revision_not_found"]}`);
  });
});

describe("SourceEditor — PDF", () => {
  it("downloads the draft PDF under the server's file name and blocks the button while it is made", async () => {
    let finish: (response: Response) => void = () => {};
    stubApi({ [PDF]: () => new Promise<Response>((resolve) => (finish = resolve)) });
    URL.createObjectURL = vi.fn(() => "blob:test/pdf");
    URL.revokeObjectURL = vi.fn();
    const saved: { download: string; href: string }[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      saved.push({ download: this.download, href: this.href });
    });
    await mount();
    expect(readTestId("pdf-download")).toBe(MESSAGES.en["editor.pdf.download-draft"]);

    await clickTestId("pdf-download");
    expect(host.querySelector<HTMLButtonElement>('[data-testid="pdf-download"]')?.disabled).toBe(true);
    expect(readTestId("pdf-download")).toBe(MESSAGES.en["editor.pdf.busy"]);
    finish(new Response(new Blob(["%PDF"]), { status: 200, headers: { "Content-Disposition": "attachment; filename*=UTF-8''SOP-001_Rev.1_DRAFT.pdf" } }));
    await settle();
    expect(saved).toEqual([{ download: "SOP-001_Rev.1_DRAFT.pdf", href: "blob:test/pdf" }]);
    expect(host.querySelector<HTMLButtonElement>('[data-testid="pdf-download"]')?.disabled).toBe(false);
  });

  it("says why the PDF could not be made", async () => {
    stubApi({ [PDF]: () => json(422, { detail: { code: "pdf_failed", reason: "no_print_form", kind: "SOP" } }) });
    await mount();
    await clickTestId("pdf-download");
    expect(readTestId("pdf-error")).toBe(`Could not download the PDF — ${MESSAGES.en["rule.pdf_failed"]}`);
  });
});

describe("SourceEditor — inserting", () => {
  it("inserts a heading of the chosen level under the cursor line", async () => {
    stubApi({});
    const view = await mount();
    await changeValue("insert-heading", "2");
    expect(view.state.doc.toString()).toBe("가\n\n## \n");
    expect(view.state.selection.main.head).toBe(6);
    expect(findTestId<HTMLSelectElement>("insert-heading").value).toBe("");
  });

  it("puts a why box inside the numbered step and can take it back with one undo", async () => {
    stubApi({});
    const view = await mount({ ...SOURCE, source: "1. 칭량한다" });
    await act(async () => {
      view.dispatch({ selection: { anchor: 7 } });
    });
    await clickTestId("insert-why");
    expect(view.state.doc.toString()).toBe("1. 칭량한다\n\n   ::: why\n   \n   :::");
    await pressUndo(view);
    expect(view.state.doc.toString()).toBe("1. 칭량한다");
  });

  it("gives someone who is not the author no picture button and no working insert buttons", async () => {
    stubApi({});
    await mount({ ...SOURCE, can_write: false });
    expect(host.querySelector('[data-testid="insert-image"]')).toBeNull();
    expect(findTestId<HTMLButtonElement>("insert-why").disabled).toBe(true);
  });

  it("converts pasted formatted text and says how many pictures were left out", async () => {
    stubApi({});
    const view = await mount({ ...SOURCE, source: "" });
    await paste(view, { "text/html": '<h2>Scope</h2><p>a<img src="data:x">b</p>', "text/plain": "Scope ab" });
    expect(view.state.doc.toString()).toBe("## Scope\n\nab");
    expect(readTestId("paste-dropped-images")).toBe("Pictures left out of the pasted text: 1. Add them with Picture.");
  });

  it("leaves a plain-text paste to the editor as it is", async () => {
    stubApi({});
    const view = await mount({ ...SOURCE, source: "" });
    await paste(view, { "text/plain": "*x* | y" });
    expect(view.state.doc.toString()).toBe("*x* | y");
    expect(host.querySelector('[data-testid="paste-dropped-images"]')).toBeNull();
  });

  it("uploads a pasted picture to the document and puts it under the line", async () => {
    const fetchMock = stubApi({ [ASSETS]: () => json(201, { id: "a-abcd1234", media_type: "image/png", filename: "p.png", size: 3 }) });
    const view = await mount({ ...SOURCE, source: "x" });
    await paste(view, {}, [new File(["png"], "p.png", { type: "image/png" })]);
    expect(findCall(fetchMock, ASSETS)?.body).toBeInstanceOf(FormData);
    expect(view.state.doc.toString()).toBe("x\n\n![](asset:a-abcd1234)");
  });

  it("edits the table under the cursor in the grid window and writes it back in one change", async () => {
    const fetchMock = stubApi({
      [PREVIEW]: () => json(200, { ...EMPTY_PREVIEW, blocks: [{ id: null, kind: "table", line_start: 0, line_end: 3 }] }),
      [TABLE_PARSE]: () => json(200, { grid: makeGrid([["a", "b"], ["1", "2"]]), issues: [] }),
      [TABLE_FORMAT]: () => json(200, { markdown: ["| a | b |\n| --- | --- |\n| 1 | 9 |"] }),
    });
    const view = await mount({ ...SOURCE, source: "| a | b |\n| --- | --- |\n| 1 | 2 |\ntail\n" });
    await clickTestId("insert-table");
    expect(readJsonBody(fetchMock, TABLE_PARSE)).toEqual({ markdown: "| a | b |\n| --- | --- |\n| 1 | 2 |" });

    await changeValue("table-grid-cell-1-1", "9");
    await clickTestId("table-grid-apply");
    expect(readJsonBody(fetchMock, TABLE_FORMAT)).toEqual({ grids: [makeGrid([["a", "b"], ["1", "9"]])] });
    expect(view.state.doc.toString()).toBe("| a | b |\n| --- | --- |\n| 1 | 9 |\ntail\n");
    expect(host.querySelector('[data-testid="table-grid"]')).toBeNull();
  });

  it("says to edit a table as text when the grid window cannot take it", async () => {
    stubApi({
      [PREVIEW]: () => json(200, { ...EMPTY_PREVIEW, blocks: [{ id: null, kind: "table", line_start: 0, line_end: 2 }] }),
      [TABLE_PARSE]: () => json(422, { detail: { code: "not_a_table" } }),
    });
    await mount({ ...SOURCE, source: "> | a |\n> | --- |\n" });
    await clickTestId("insert-table");
    expect(readTestId("table-grid-not-table")).toBe(MESSAGES.en["table-grid.not-table"]);
  });

  it("makes a new table of the chosen size under the line", async () => {
    const fetchMock = stubApi({ [TABLE_FORMAT]: () => json(200, { markdown: ["| h |  |\n| --- | --- |"] }) });
    const view = await mount({ ...SOURCE, source: "x" });
    await clickTestId("insert-table");
    await changeValue("table-grid-rows", "1");
    await changeValue("table-grid-cols", "2");
    await clickTestId("table-grid-create");
    await changeValue("table-grid-cell-0-0", "h");
    await clickTestId("table-grid-apply");
    expect(readJsonBody(fetchMock, TABLE_FORMAT)).toEqual({ grids: [makeGrid([["h", ""]])] });
    expect(view.state.doc.toString()).toBe("x\n\n| h |  |\n| --- | --- |");
  });

  it("lists dictionary icons without merged ones and inserts the chosen key", async () => {
    stubApi({
      [ICONS]: () =>
        json(200, [
          { key: "goggles", name_ko: "보안경", name_en: "Goggles", status: "official", merged_into: null, created_by: "x" },
          { key: "old-goggles", name_ko: "옛 보안경", name_en: "Old goggles", status: "merged", merged_into: "goggles", created_by: "x" },
        ]),
    });
    const view = await mount({ ...SOURCE, source: "Wear " });
    await act(async () => {
      view.dispatch({ selection: { anchor: 5 } });
    });
    await clickTestId("insert-icon");
    expect(host.querySelector('[data-testid="icon-picker-item-old-goggles"]')).toBeNull();
    await clickTestId("icon-picker-item-goggles");
    expect(view.state.doc.toString()).toBe("Wear :icon[goggles]");
  });

  it("registers a missing icon as provisional and inserts it right away", async () => {
    const fetchMock = stubApi({
      [ICONS]: () => json(200, []),
      "POST /api/icons": () => json(201, { key: "mask", name_ko: "마스크", name_en: "Mask", status: "provisional", merged_into: null, created_by: "writer.one" }),
    });
    const view = await mount({ ...SOURCE, source: "" });
    await clickTestId("insert-icon");
    await clickTestId("icon-register-open");
    await changeValue("icon-register-key", "mask");
    await changeValue("icon-register-name-ko", "마스크");
    await changeValue("icon-register-name-en", "Mask");
    const input = findTestId<HTMLInputElement>("icon-register-file");
    Object.defineProperty(input, "files", { value: [new File(["<svg/>"], "mask.svg", { type: "image/svg+xml" })] });
    await act(async () => {
      input.dispatchEvent(new Event("change", { bubbles: true }));
    });
    await clickTestId("icon-register-submit");
    const body = findCall(fetchMock, "POST /api/icons")?.body;
    expect(body instanceof FormData ? [body.get("key"), body.get("name_ko"), body.get("name_en")] : null).toEqual(["mask", "마스크", "Mask"]);
    expect(view.state.doc.toString()).toBe(":icon[mask]");
  });
});
