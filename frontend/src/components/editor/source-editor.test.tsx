// 원문 편집 화면 이음 시험 — 진짜 React · CodeMirror(jsdom)에서 저장 · 읽기 전용 · 충돌, 미리보기 · 검사 칸 · 고침 · PDF 받기 · 언어 바꾸기 · 더하기를 fetch 스텁으로 본다.
import type { EditorState } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { installDialogPolyfill, isAskedOnClose } from "@/test-utils/dom-harness";
import { makeAiState } from "@/test-utils/pair-fixtures";
import { makeQuietReview } from "@/test-utils/review-fixtures";

import type { DocLang, RevisionAction, RevisionDetail, SourceMeta, SourceView } from "@/lib/api-documents";
import type { RevisionView } from "@/lib/lang-switch-model";
import type { Issue, LinkTarget, PreviewOut } from "@/lib/api-preview";
import { I18nProvider } from "@/lib/i18n";
import { MESSAGES } from "@/lib/i18n-messages";
import { forgetKeptTexts } from "@/lib/kept-text";

import { SourceEditor } from "./source-editor";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) })); // 놓은 Word 파일이 여는 새 문서 창이 쓴다

const SOURCE: SourceView = {
  lang: "ko",
  source: "가\n",
  version: 1,
  author_login: "writer.one",
  author_name: "Writer One",
  updated_at: "2026-12-21T12:00:00+09:00",
  can_write: true,
};

const EMPTY_PREVIEW: PreviewOut = { html: "", checks: [], numbers: [], targets: [], guides: [], tables: [], blocks: [] };
const HEADER = { crumbs: [], title: "Gloves", meta: null }; // 판 화면이 지어 넘기는 머리
const SAVE = "PUT /api/revisions/7/sources/ko";
const PREVIEW = "POST /api/revisions/7/preview";
const PDF = "GET /api/revisions/7/pdf"; // 판의 PDF 한 파일 — 언어 질의 없음
const TABLE_PARSE = "POST /api/dialect/tables/parse";
const TABLE_FORMAT = "POST /api/dialect/tables/format";
const DELIMITER = "POST /api/dialect/tables/delimiter";
const ICONS = "GET /api/icons";
const ASSETS = "POST /api/documents/3/assets";
const ICON_IMAGE_RE = /^GET \/api\/icons\/[^/]+\/image$/; // 원문의 :icon[키] 옆 작은 그림
const QUIET_REVIEW = makeQuietReview(7); // 검토를 연 적 없는 판 — 의견 칸은 source-editor-review.test.tsx가 본다
const BACKGROUND_READS: ReadonlySet<string> = new Set([PREVIEW, ...Object.keys(QUIET_REVIEW)]); // 화면이 스스로 읽는 것 — 사람이 한 일의 요청 차례를 볼 때는 뺀다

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

/** "METHOD /path" → 답. 미리보기 · 검토는 따로 주지 않으면 빈 것 */
function stubApi(routes: Record<string, Route>) {
  const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
    const key = `${init?.method ?? "GET"} ${String(input)}`;
    const route = routes[key] ?? (key === PREVIEW ? () => json(200, EMPTY_PREVIEW) : ICON_IMAGE_RE.test(key) ? () => picture() : QUIET_REVIEW[key]);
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

function makeRevision(actions: RevisionAction[] = [], extra: Partial<RevisionDetail> = {}): RevisionDetail {
  return {
    id: 7,
    document: { id: 3, doc_no: null, title: "Gloves", kind: "SOP" },
    seq: 1,
    state: "draft",
    rev: null,
    rule_set: { id: 1, version: 1 },
    frozen_at: null,
    published_at: null,
    approved_on: null,
    effective_on: null,
    sources: [],
    actions,
    steps: [],
    addable_langs: [],
    review: { round: null, open_counts: {}, closed_no: null },
    imported: null,
    previous: null,
    next_rev: null,
    reimport: null,
    ...extra,
  };
}

function makeMeta(lang: DocLang): SourceMeta {
  return { lang, version: 1, author_login: "writer.one", author_name: "Writer One", updated_at: "2026-12-21T12:00:00+09:00", updated_by: "writer.one" };
}

interface MountOptions {
  actions?: RevisionAction[];
  revision?: Partial<RevisionDetail>; // 원문 목록 · 더할 언어 같은 판 값
  initialLine?: number;
  initialTop?: number;
  onOpenSource?: (lang: DocLang, line: number, top?: number) => void;
  onOpenView?: (view: RevisionView, blockId?: string) => void;
  onLanguageAdded?: (lang: DocLang, line: number, top?: number) => Promise<void>;
  onRevisionChanged?: () => void;
}

async function mount(source: SourceView = SOURCE, onReload: () => void = () => {}, options: MountOptions = {}) {
  await act(async () => {
    root = createRoot(host);
    root.render(
      <I18nProvider>
        <SourceEditor
          revision={makeRevision(options.actions, options.revision)}
          source={source}
          header={HEADER}
          initialLine={options.initialLine}
          initialTop={options.initialTop}
          onReload={onReload}
          onRevisionChanged={options.onRevisionChanged ?? (() => {})}
          onOpenedNext={() => {}}
          onOpenSource={options.onOpenSource ?? (() => {})}
          onOpenView={options.onOpenView ?? (() => {})}
          onOpenThread={() => {}}
          onLanguageAdded={options.onLanguageAdded ?? (async () => {})}
        />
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

function makeGrid(rows: string[][], weights: number[] | null = null) {
  return {
    aligns: rows[0].map(() => ""),
    header_rows: 1,
    rows: rows.map((row) => row.map((text) => ({ text, colspan: 1, rowspan: 1, covered: false }))),
    weights,
  };
}

beforeEach(() => {
  Reflect.set(globalThis, "IS_REACT_ACT_ENVIRONMENT", true); // React가 act 밖 갱신을 경고하게
  window.localStorage.clear();
  window.sessionStorage.clear(); // 저장 안 된 채 내려간 편집기가 남긴 글이 다음 시험에 보이지 않게
  forgetKeptTexts();
  host = document.createElement("div");
  document.body.append(host);
  installDialogPolyfill(); // 모달을 닫으면 열었던 곳으로 포커스 — 브라우저처럼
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
    expect(readTestId("editor-save-status")).toBe("Saved 2026-12-21 13:05");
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
    await clickTestId("check-pill");
    expect(readTestId("check-item-0")).toContain("Line 3");
    expect(readTestId("check-item-0")).toContain(MESSAGES.en["check.code_fence"]);
    expect(readTestId("check-item-1")).toContain(MESSAGES.en["check.why_outside_list"]);

    await clickTestId("check-item-0");
    expect(view.state.selection.main.head).toBe(4);
  });

  it("says when there is nothing to fix", async () => {
    stubApi({});
    await mount();
    await clickTestId("check-pill");
    expect(readTestId("check-empty")).toBe(MESSAGES.en["check-panel.empty"]);
  });

  it("applies a check fix as the writer's own edit over text typed since the preview — unsaved and undoable", async () => {
    const merged = makeIssue("icon_merged", "warn", 0, { args: { key: "old", into: "new" }, fix: [{ start: 8, end: 11, text: "new" }] });
    stubApi({ [PREVIEW]: () => json(200, { ...EMPTY_PREVIEW, checks: [merged] }) });
    const view = await mount({ ...SOURCE, source: "x :icon[old] y\n" });
    await typeAt(view, 0, "AB");

    await clickTestId("check-pill");
    await clickTestId("check-fix-0");
    expect(view.state.doc.toString()).toBe("ABx :icon[new] y\n");
    expect(readTestId("editor-save-status")).toBe(MESSAGES.en["editor.status.unsaved"]);
    await pressUndo(view);
    expect(view.state.doc.toString()).toBe("ABx :icon[old] y\n");
  });

  it("takes every typed clause number away with one fix and one undo", async () => {
    const typed = makeIssue("typed_numbers", "block", 0, { args: { count: 2, first: "1.1" }, fix: [{ start: 3, end: 7, text: "" }, { start: 12, end: 16, text: "" }] });
    stubApi({ [PREVIEW]: () => json(200, { ...EMPTY_PREVIEW, checks: [typed] }) });
    const view = await mount({ ...SOURCE, source: "## 1.1 A\n## 1.2 B\n" });

    await clickTestId("check-pill");
    expect(readTestId("check-item-0")).toContain("Numbers are added for you. Remove the 2 you typed (for example 1.1).");
    await clickTestId("check-fix-0");
    expect(view.state.doc.toString()).toBe("## A\n## B\n");
    await pressUndo(view);
    expect(view.state.doc.toString()).toBe("## 1.1 A\n## 1.2 B\n");
  });

  it("offers no fixes on a read-only source", async () => {
    const merged = makeIssue("icon_merged", "warn", 0, { args: { key: "old", into: "new" }, fix: [{ start: 8, end: 11, text: "new" }] });
    stubApi({ [PREVIEW]: () => json(200, { ...EMPTY_PREVIEW, checks: [merged] }) });
    await mount({ ...SOURCE, source: "x :icon[old] y\n", can_write: false });
    await clickTestId("check-pill");
    expect(host.querySelector('[data-testid="check-item-0"]')).not.toBeNull();
    expect(host.querySelector('[data-testid="check-fix-0"]')).toBeNull();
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

  it("names the file revision-<id>.pdf when the server sends no name", async () => {
    stubApi({ [PDF]: () => new Response(new Blob(["%PDF"]), { status: 200 }) });
    URL.createObjectURL = vi.fn(() => "blob:test/pdf");
    URL.revokeObjectURL = vi.fn();
    const saved: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      saved.push(this.download);
    });
    await mount();

    await clickTestId("pdf-download");
    await settle();

    expect(saved).toEqual(["revision-7.pdf"]);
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

  it("takes the number off the heading under the cursor, and starts a new heading without one elsewhere", async () => {
    stubApi({});
    const view = await mount({ ...SOURCE, source: "# 부록 {#b-aaaa}\n\n본문 {#b-bbbb}" });
    await changeValue("insert-heading", "unnumbered");
    expect(view.state.doc.line(1).text).toBe("# 부록 {#b-aaaa .no-number}");
    expect(findTestId("editor-source").querySelector(".cm-no-number-tag")?.textContent).toBe("No number");
    await changeValue("insert-heading", "unnumbered");
    expect(view.state.doc.line(1).text).toBe("# 부록 {#b-aaaa}");
    await act(async () => view.dispatch({ selection: { anchor: view.state.doc.length } }));
    await changeValue("insert-heading", "unnumbered");
    expect(view.state.doc.toString()).toMatch(/\n\n# \{#b-[a-z0-9]+ \.no-number\}$/);
  });

  it("shows someone who is not the author the reason in place of the insert toolbar", async () => {
    stubApi({});
    await mount({ ...SOURCE, can_write: false });
    expect(host.querySelector('[data-testid="insert-toolbar"]')).toBeNull();
    expect(findTestId("editor-readonly-reason").textContent).not.toBe("");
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
      [TABLE_PARSE]: () => json(200, { grid: makeGrid([["a", "b"], ["1", "2"]], [3, 12]), issues: [] }),
      [TABLE_FORMAT]: () => json(200, { markdown: ["| a | b |\n| --- | --- |\n| 1 | 9 |"] }),
    });
    const view = await mount({ ...SOURCE, source: "| a | b |\n| --- | --- |\n| 1 | 2 |\ntail\n" });
    await clickTestId("insert-table");
    expect(readJsonBody(fetchMock, TABLE_PARSE)).toEqual({ markdown: "| a | b |\n| --- | --- |\n| 1 | 2 |" });

    await changeValue("table-grid-cell-1-1", "9");
    await clickTestId("table-grid-apply");
    expect(readJsonBody(fetchMock, TABLE_FORMAT)).toEqual({ grids: [makeGrid([["a", "b"], ["1", "9"]], [3, 12])] }); // 폭도 그대로 돌려보낸다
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

  it.each([["en", "auto"], ["ko", "자동"]])("says the widths of a table beside its delimiter row (%s)", async (lang, automatic) => {
    window.localStorage.setItem("smde.lang", lang);
    const tables = [
      { line: 1, shares: [20, 80], is_auto: false, min_share: 6 },
      { line: 5, shares: [39, 61], is_auto: true, min_share: 6 },
    ];
    stubApi({ [PREVIEW]: () => json(200, { ...EMPTY_PREVIEW, tables }) });
    await mount({ ...SOURCE, source: "| a | b |\n| --- | ------------ |\n| 1 | 2 |\n\n| c | d |\n|---|---|\n| 3 | 4 |\n" });
    expect([...host.querySelectorAll(".cm-table-widths")].map((tag) => tag.textContent)).toEqual(["20 · 80%", automatic]);
  });

  describe("the widths of a table moved in the preview", () => {
    const LINE = "   | --- | --- |"; // 목록 안의 표 — 줄 머리째 보낸다
    const STEP = `1. 준비\n\n   | a | b |\n${LINE}\n   | 1 | 2 |\n`;
    const WRITTEN = "   | ------ | ---- |";
    const HTML = '<table class="md-table" data-line="2"><colgroup><col style="width:50%"><col style="width:50%"></colgroup><tbody><tr><td>1</td><td>2</td></tr></tbody></table>';
    const TABLES = [{ line: 3, shares: [50, 50], is_auto: true, min_share: 6 }];

    function stubTable(answerDelimiter: Route, extra: Record<string, Route> = {}) {
      return stubApi({ [PREVIEW]: () => json(200, { ...EMPTY_PREVIEW, html: HTML, tables: TABLES }), [DELIMITER]: answerDelimiter, ...extra });
    }

    function listSent(fetchMock: ReturnType<typeof stubApi>): unknown[] {
      return fetchMock.mock.calls.filter(([input]) => String(input) === DELIMITER.split(" ")[1]).map(([, init]) => JSON.parse(String(init?.body)));
    }

    /** 표의 경계를 %만큼 끌어 놓는다 — 표의 폭은 500 px로 갈음해 1%가 5 px */
    async function dragBorder(percent: number) {
      const border = findTestId("table-border-3-1");
      for (const [type, clientX] of [["pointerdown", 0], ["pointermove", percent * 5], ["pointerup", percent * 5]] as const) {
        await act(async () => border.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, clientX })));
      }
      await settle();
    }

    beforeEach(() => {
      HTMLElement.prototype.setPointerCapture = vi.fn(); // jsdom에 없다
      vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 500, 90));
    });

    it("rewrites the one delimiter line as a step of its own to undo, and leaves the cursor where it was", async () => {
      const fetchMock = stubTable(() => json(200, { line: WRITTEN }));
      const view = await mount({ ...SOURCE, source: STEP });
      await typeAt(view, 5, "물");
      await act(async () => view.dispatch({ selection: { anchor: 6 } }));
      const typed = view.state.doc.toString();
      await dragBorder(10);
      expect(listSent(fetchMock)).toEqual([{ line: LINE, shares: [60, 40] }]);
      expect(view.state.doc.toString()).toBe(typed.replace(LINE, WRITTEN));
      expect(view.state.selection.main.head).toBe(6);
      expect(document.activeElement).toBe(view.contentDOM); // 바로 되돌릴 수 있게
      await pressUndo(view);
      expect(view.state.doc.toString()).toBe(typed);
    });

    it("follows the line when text is typed above it meanwhile, and writes nothing when the line itself changed", async () => {
      const answers: ((response: Response) => void)[] = [];
      stubTable(() => new Promise<Response>((resolve) => answers.push(resolve)));
      const view = await mount({ ...SOURCE, source: STEP });
      await dragBorder(10);
      await typeAt(view, 0, "앞\n\n");
      answers[0](json(200, { line: WRITTEN }));
      await settle();
      expect(view.state.doc.toString()).toBe(`앞\n\n${STEP.replace(LINE, WRITTEN)}`);

      await dragBorder(20);
      const end = view.state.doc.toString().indexOf(WRITTEN) + WRITTEN.length;
      await typeAt(view, end, " ");
      const typed = view.state.doc.toString();
      answers[1](json(200, { line: LINE }));
      await settle();
      expect(view.state.doc.toString()).toBe(typed);
    });

    it("does not ask for a line that was changed after the preview", async () => {
      const fetchMock = stubTable(() => json(200, { line: WRITTEN }));
      const view = await mount({ ...SOURCE, source: STEP });
      await typeAt(view, STEP.indexOf(LINE) + LINE.length - 2, "-");
      await dragBorder(10);
      expect(listSent(fetchMock)).toEqual([]);
    });

    it("takes the next move before the new preview, and sends it when the one before it is in", async () => {
      const answers: ((response: Response) => void)[] = [];
      const fetchMock = stubTable(() => new Promise<Response>((resolve) => answers.push(resolve)));
      const view = await mount({ ...SOURCE, source: STEP });
      await dragBorder(10);
      await dragBorder(-3);
      expect(listSent(fetchMock)).toEqual([{ line: LINE, shares: [60, 40] }]);
      answers[0](json(200, { line: WRITTEN }));
      await settle();
      expect(listSent(fetchMock)[1]).toEqual({ line: WRITTEN, shares: [57, 43] });
      answers[1](json(200, { line: "   | ---- | --- |" }));
      await settle();
      expect(view.state.doc.toString()).toBe(STEP.replace(LINE, "   | ---- | --- |"));
    });

    it("says why when the server did not write it, until the next move", async () => {
      let status = 503;
      stubTable(() => json(status, status === 200 ? { line: WRITTEN } : {}));
      const view = await mount({ ...SOURCE, source: STEP });
      await dragBorder(10);
      expect(readTestId("table-widths-failed")).toContain("Could not change the column widths");
      expect(view.state.doc.toString()).toBe(STEP);
      status = 200;
      await dragBorder(10);
      expect(readTestId("table-widths-failed")).toBeNull();
      expect(view.state.doc.toString()).toBe(STEP.replace(LINE, WRITTEN));
    });

    it("has no border to move in a source that cannot be written", async () => {
      stubTable(() => json(200, { line: WRITTEN }));
      await mount({ ...SOURCE, source: STEP, can_write: false });
      expect(host.querySelector(".md-table")).not.toBeNull();
      expect(host.querySelector('[role="separator"]')).toBeNull();
    });
  });

  it("puts the focus back in the source after a dialog inserts", async () => {
    stubApi({ [TABLE_FORMAT]: () => json(200, { markdown: ["| h |  |\n| --- | --- |"] }) });
    await mount({ ...SOURCE, source: "x" });
    findTestId("insert-table").focus(); // 브라우저(Chrome)는 누른 단추에 포커스를 둔다 — 창이 닫히며 그리로 돌려준다
    await clickTestId("insert-table");
    await changeValue("table-grid-rows", "1");
    await changeValue("table-grid-cols", "2");
    await clickTestId("table-grid-create");
    await clickTestId("table-grid-apply");
    expect(document.activeElement?.closest(".cm-editor")).not.toBeNull();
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

describe("SourceEditor — links inside the document", () => {
  const SOURCE_WITH_STEP = "# 절차 {#b-head}\n\n1. 순환한다\n\n앞의 단계를 본다 {#b-para}\n";
  const SAVED = "# 절차 {#b-head}\n\n1. 순환한다 {#b-step}\n\n앞의 단계를 본다 {#b-para}\n";
  const AT = SAVED.indexOf("를 본다");

  /** 서버처럼 — 표지가 있는 것만 목록에 싣는다 */
  function answerPreview(init: RequestInit | undefined): Response {
    const { source } = JSON.parse(String(init?.body)) as { source: string };
    const lines = source.split("\n");
    const found = lines.flatMap((text, line) => {
      const id = /\{#(b-\w+)\}/.exec(text)?.[1];
      return id ? [{ id, line }] : [];
    });
    const targets = found.flatMap(({ id, line }): LinkTarget[] => (id === "b-head" ? [{ id, kind: "heading", label: "1", text: "절차", line }] : id === "b-step" ? [{ id, kind: "step", label: "1.1", text: "순환한다", line }] : []));
    return json(200, { ...EMPTY_PREVIEW, targets, blocks: found.map(({ id, line }) => ({ id, kind: "paragraph", line_start: line, line_end: line + 1 })), html: found.map(({ id, line }) => `<p data-line="${line}" data-block-id="${id}"><a class="md-ref" href="#b-head" data-ref="b-head">1</a></p>`).join("") });
  }

  it("saves first, so that a step written just now can be chosen, and puts the link at the cursor", async () => {
    const stepEnd = SAVED.indexOf(" {#b-step}");
    const fetchMock = stubApi({ [PREVIEW]: answerPreview, [SAVE]: () => json(200, { version: 2, id_edits: [{ start: stepEnd, end: stepEnd, text: " {#b-step}" }], saved_at: "2026-12-23T13:05:00+09:00" }) });
    const view = await mount({ ...SOURCE, source: SOURCE_WITH_STEP.replace("순환한다", "순환") });
    await typeAt(view, stepEnd - 2, "한다");
    await act(async () => view.dispatch({ selection: { anchor: view.state.doc.toString().indexOf("를 본다") } }));
    await clickTestId("insert-more");
    await clickTestId("insert-link");
    expect(findCall(fetchMock, SAVE)).toBeDefined();
    expect(host.querySelector('[data-testid="doc-link-option-b-step"]')).toBeNull(); // 창은 기다리지 않고 열리고, 새 미리보기가 오면 목록이 따라온다
    await vi.waitFor(
      async () => {
        await settle();
        expect(host.querySelector('[data-testid="doc-link-option-b-step"]')).not.toBeNull();
      },
      { timeout: 2000 },
    );
    await changeValue("doc-link-search", "1.1");
    await act(async () => {
      findTestId("doc-link-search").dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
    });
    await settle();
    expect(view.state.doc.toString()).toBe(SAVED.replace("를 본다", "[1.1](#b-step)를 본다"));
    expect(host.querySelector('[data-testid="doc-link-picker"]')).toBeNull();
    expect(document.activeElement?.closest(".cm-editor")).not.toBeNull();
    await pressUndo(view);
    expect(view.state.doc.toString()).toBe(SAVED);
  });

  it("makes the picked text the label", async () => {
    stubApi({ [PREVIEW]: answerPreview });
    const view = await mount({ ...SOURCE, source: SAVED });
    await act(async () => view.dispatch({ selection: { anchor: AT - 2, head: AT } }));
    await clickTestId("insert-more");
    await clickTestId("insert-link");
    await clickTestId("doc-link-option-b-step");
    expect(view.state.doc.toString()).toBe(SAVED.replace("단계", "[단계](#b-step)"));
  });

  it("opens with /link at the start of a line too, and takes those words away", async () => {
    type Complete = (context: { state: EditorState; pos: number }) => { from: number; to: number; options: { detail: string; apply: (view: EditorView, option: unknown, from: number, to: number) => void }[] } | null;
    const typed = "/링크";
    stubApi({ [PREVIEW]: answerPreview, [SAVE]: () => json(200, { version: 2, id_edits: [], saved_at: "2026-12-23T13:05:00+09:00" }) });
    const view = await mount({ ...SOURCE, source: `${SAVED}\n` });
    await typeAt(view, view.state.doc.length, typed);
    const pos = view.state.doc.length;
    await act(async () => view.dispatch({ selection: { anchor: pos } }));
    const found = view.state.languageDataAt<Complete>("autocomplete", pos).flatMap((complete) => complete({ state: view.state, pos }) ?? [])[0];
    expect(found.options.map(({ detail }) => detail)).toEqual(["/link"]);
    await act(async () => found.options[0].apply(view, found.options[0], found.from, found.to));
    await clickTestId("doc-link-option-b-head");
    expect(view.state.doc.toString()).toBe(`${SAVED}\n[1](#b-head)`);
  });

  it("goes to the place of a link with Ctrl held down, and of a link pressed in the preview", async () => {
    stubApi({ [PREVIEW]: answerPreview });
    const view = await mount({ ...SOURCE, source: SAVED.replace("앞의", "[1.1](#b-step) 앞의") });
    await act(async () => {
      view.contentDOM.querySelector(".cm-doc-link")?.dispatchEvent(new MouseEvent("mousedown", { bubbles: true, cancelable: true, button: 0, ctrlKey: true }));
    });
    expect(view.state.doc.lineAt(view.state.selection.main.head).text).toBe("1. 순환한다 {#b-step}");
    const link = host.querySelector<HTMLElement>('[data-testid="preview-pane"] p:last-child a');
    const event = new MouseEvent("click", { bubbles: true, cancelable: true });
    await act(async () => link?.dispatchEvent(event));
    expect(event.defaultPrevented).toBe(true);
    expect(view.state.doc.lineAt(view.state.selection.main.head).number).toBe(1);
  });

  it("says where a link goes when the mouse is over it, and paints one that goes nowhere", async () => {
    stubApi({ [PREVIEW]: answerPreview });
    const view = await mount({ ...SOURCE, source: SAVED.replace("앞의", "[1.1](#b-step) [5](#b-gone) 앞의") });
    const links = [...view.contentDOM.querySelectorAll<HTMLElement>(".cm-doc-link")];
    expect(links.map(({ title }) => title)).toEqual([MESSAGES.en["editor.link-hint"].replace("{place}", "1.1 순환한다"), MESSAGES.en["doc-link.missing"]]);
    expect(links.map(({ className }) => className.includes("cm-doc-link-missing"))).toEqual([false, true]);
  });
});

describe("SourceEditor — flushing before freeze and PDF", () => {
  const FREEZE = "POST /api/revisions/7/freeze";
  const OPEN_THREADS = "GET /api/revisions/7/review/threads"; // 얼리기 앞에서 두 언어의 의견을 새로 읽는다
  const AI_STATE = "GET /api/ai/revisions/7"; // 그리고 AI 번역 확인의 수
  const SAVED = { version: 2, id_edits: [], saved_at: "2026-12-21T13:05:00+09:00" };

  function listCallKeys(fetchMock: ReturnType<typeof stubApi>): string[] {
    return fetchMock.mock.calls.map(([input, init]) => `${init?.method ?? "GET"} ${String(input)}`).filter((key) => !BACKGROUND_READS.has(key));
  }

  it("saves the unsaved typing before it asks the server to freeze", async () => {
    const fetchMock = stubApi({ [SAVE]: () => json(200, SAVED), [OPEN_THREADS]: () => json(200, { versions: { ko: 2 }, threads: [] }), [AI_STATE]: () => json(200, makeAiState()), [FREEZE]: () => json(200, makeRevision()) });
    const view = await mount(SOURCE, () => {}, { actions: ["freeze"] });
    await typeAt(view, 1, "!");
    await clickTestId("revision-action-freeze");
    expect(listCallKeys(fetchMock)).toEqual([SAVE, OPEN_THREADS, AI_STATE, FREEZE]); // 얼리기 앞에서 AI 번역 확인의 수도 읽는다
    expect(JSON.parse(String(findCall(fetchMock, SAVE)?.body))).toEqual({ source: "가!\n", base_version: 1 });
  });

  it("does not freeze when the typing could not be saved and shows why", async () => {
    const fetchMock = stubApi({ [SAVE]: () => json(409, { detail: { code: "version_conflict", current_version: 5 } }) });
    const view = await mount(SOURCE, () => {}, { actions: ["freeze"] });
    await typeAt(view, 1, "!");
    await clickTestId("revision-action-freeze");
    expect(listCallKeys(fetchMock)).toEqual([SAVE]);
    expect(readTestId("revision-action-note")).toContain("(5)");
  });

  it("saves the unsaved typing before it makes the PDF", async () => {
    const fetchMock = stubApi({ [SAVE]: () => json(200, SAVED), [PDF]: () => new Response(new Blob(["%PDF"]), { status: 200 }) });
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const view = await mount();
    await typeAt(view, 1, "!");
    await clickTestId("pdf-download");
    expect(listCallKeys(fetchMock)).toEqual([SAVE, PDF]);
  });

  it("does not make the PDF of older saved text when the typing could not be saved", async () => {
    const fetchMock = stubApi({ [SAVE]: () => json(422, { detail: [{ type: "string_too_long", loc: ["body", "source"], msg: "too long" }] }) });
    const view = await mount();
    await typeAt(view, 1, "!");
    await clickTestId("pdf-download");
    expect(listCallKeys(fetchMock)).toEqual([SAVE]);
    expect(readTestId("pdf-error")).toContain(MESSAGES.en["status.422"]);
  });
});

describe("SourceEditor — freeze blockers", () => {
  const FREEZE = "POST /api/revisions/7/freeze";
  const THREE_LINES: SourceView = { ...SOURCE, source: "가\n나\n다\n" };

  function stubBlocked(lang: "ko" | "en", line: number) {
    stubApi({ "GET /api/ai/revisions/7": () => json(200, makeAiState()), "GET /api/revisions/7/review/threads": () => json(200, { versions: { ko: 1 }, threads: [] }), [FREEZE]: () => json(409, { detail: { code: "checks_blocking", issues: [{ lang, code: "freeze_rev", line, args: {} }] } }) });
  }

  it("moves the cursor to the line of a blocker in this language", async () => {
    stubBlocked("ko", 2);
    const view = await mount(THREE_LINES, () => {}, { actions: ["freeze"] });
    await clickTestId("revision-action-freeze");
    await clickTestId("freeze-blocked-item-0");
    expect(view.state.selection.main.head).toBe(4);
  });

  it("leaves the focus in the source at the blocker line, not on Freeze", async () => {
    stubBlocked("ko", 2);
    await mount(THREE_LINES, () => {}, { actions: ["freeze"] });
    findTestId("revision-action-freeze").focus();
    await clickTestId("revision-action-freeze");
    await clickTestId("freeze-blocked-item-0");
    expect(document.activeElement?.closest(".cm-editor")).not.toBeNull();
  });

  it("asks the page to open the other language at that line", async () => {
    stubBlocked("en", 1);
    const onOpenSource = vi.fn();
    await mount(THREE_LINES, () => {}, { actions: ["freeze"], onOpenSource });
    await clickTestId("revision-action-freeze");
    await clickTestId("freeze-blocked-item-0");
    expect(onOpenSource).toHaveBeenCalledWith("en", 1);
  });

  it("starts with the cursor on the line the page asked for", async () => {
    stubApi({});
    const view = await mount(THREE_LINES, () => {}, { initialLine: 1 });
    expect(view.state.selection.main.head).toBe(2);
  });
});

describe("SourceEditor — read-only in the middle of a session", () => {
  function stubClipboard() {
    const copied: string[] = [];
    const execCommand = vi.fn(() => {
      copied.push(document.querySelector("textarea")?.value ?? "");
      return true;
    });
    Object.defineProperty(document, "execCommand", { value: execCommand, configurable: true });
    return copied;
  }

  it("offers to copy the typed text when the server refused it and the editor locked", async () => {
    const copied = stubClipboard();
    stubApi({ [SAVE]: () => json(403, { detail: { code: "not_author" } }) });
    const view = await mount();
    await typeAndSave(view);
    expect(view.state.readOnly).toBe(true);
    await clickTestId("editor-readonly-copy");
    expect(copied).toEqual(["가!\n"]);
    expect(readTestId("editor-readonly-copy-result")).toBe(MESSAGES.en["editor.conflict.copied"]);
  });

  it("asks before the window closes over that text, and not when there was nothing to lose", async () => {
    stubApi({ [SAVE]: () => json(403, { detail: { code: "not_author" } }) });
    const view = await mount();
    expect(isAskedOnClose()).toBe(false);
    await typeAndSave(view);
    expect(view.state.readOnly).toBe(true);
    expect(isAskedOnClose()).toBe(true);
  });

  it("asks for the revision again when the save was refused for it is no longer a draft — not when only the writer was refused", async () => {
    for (const [status, code, times] of [[409, "revision_not_draft", 1], [403, "not_author", 0]] as const) {
      stubApi({ [SAVE]: () => json(status, { detail: { code } }) });
      const onRevisionChanged = vi.fn();
      const view = await mount(SOURCE, () => {}, { onRevisionChanged });
      await typeAndSave(view);
      await typeAndSave(view);
      expect(view.state.readOnly).toBe(true);
      expect(onRevisionChanged, code).toHaveBeenCalledTimes(times);
      await act(async () => root?.unmount());
    }
  });

  it("says that a picture still uploading has nowhere to go", async () => {
    stubApi({ [SAVE]: () => json(403, { detail: { code: "not_author" } }), [ASSETS]: () => new Promise<Response>(() => {}) });
    const view = await mount();
    await paste(view, {}, [new File(["png"], "p.png", { type: "image/png" })]);
    expect(readTestId("paste-uploading")).toBe(MESSAGES.en["paste.uploading"]);
    await typeAndSave(view);
    expect(readTestId("paste-uploading")).toBeNull();
    expect(readTestId("insert-readonly")).toBe(MESSAGES.en["insert.readonly"]);
  });

  it("offers no copy when the source was read-only from the start", async () => {
    stubApi({});
    await mount({ ...SOURCE, can_write: false });
    expect(host.querySelector('[data-testid="editor-readonly-copy"]')).toBeNull();
  });
});

describe("SourceEditor — history", () => {
  const SNAPSHOTS = "GET /api/revisions/7/sources/ko/snapshots";
  const EVENTS = "GET /api/revisions/7/events";
  const RESTORE = "POST /api/revisions/7/sources/ko/restore";

  it("restores a saved record after saving the typing, on the version that save made, then reloads the text", async () => {
    const fetchMock = stubApi({
      [SNAPSHOTS]: () => json(200, [{ id: 12, version: 1, reason: "created", saved_by: "writer.one", saved_at: "2026-12-21T12:00:00+09:00" }]),
      [EVENTS]: () => json(200, []),
      [SAVE]: () => json(200, { version: 2, id_edits: [], saved_at: "2026-12-21T13:05:00+09:00" }),
      [RESTORE]: () => json(200, { version: 3, id_edits: [], saved_at: "2026-12-21T13:06:00+09:00" }),
    });
    const onReload = vi.fn();
    const view = await mount(SOURCE, onReload);
    await clickTestId("history-toggle");
    await typeAt(view, 1, "!");
    await clickTestId("history-restore-12");
    await clickTestId("history-restore-confirm");

    const keys = fetchMock.mock.calls.map(([input, init]) => `${init?.method ?? "GET"} ${String(input)}`);
    expect(keys.indexOf(SAVE)).toBeGreaterThan(-1);
    expect(keys.indexOf(RESTORE)).toBeGreaterThan(keys.indexOf(SAVE));
    expect(readJsonBody(fetchMock, RESTORE)).toEqual({ snapshot_id: 12, base_version: 2 });
    expect(onReload).toHaveBeenCalledTimes(1);
  });

  it("keeps the source read-only from the restore until the page reloads it, so no typing is lost", async () => {
    stubApi({
      [SNAPSHOTS]: () => json(200, [{ id: 12, version: 1, reason: "created", saved_by: "writer.one", saved_at: "2026-12-21T12:00:00+09:00" }]),
      [EVENTS]: () => json(200, []),
      [RESTORE]: () => json(200, { version: 3, id_edits: [], saved_at: "2026-12-21T13:06:00+09:00" }),
    });
    const view = await mount(SOURCE, () => {}); // 다시 읽기가 아직 오지 않은 때
    await clickTestId("history-toggle");
    await clickTestId("history-restore-12");
    await clickTestId("history-restore-confirm");
    expect(view.state.readOnly).toBe(true);
    expect(findTestId<HTMLButtonElement>("insert-heading").disabled).toBe(true); // 고치는 단추도 같이 꺼진다 — 눌러도 아무 일이 없게 두지 않는다
  });

  it("gives no restore button when the source is not writable", async () => {
    stubApi({ [SNAPSHOTS]: () => json(200, [{ id: 12, version: 1, reason: "created", saved_by: "writer.one", saved_at: "2026-12-21T12:00:00+09:00" }]), [EVENTS]: () => json(200, []) });
    await mount({ ...SOURCE, can_write: false });
    await clickTestId("history-toggle");
    expect(host.querySelector('[data-testid="history-snapshot-12"]')).not.toBeNull();
    expect(host.querySelector('[data-testid="history-restore-12"]')).toBeNull();
  });
});

describe("SourceEditor — frame", () => {
  it("draws the page header with the save status, history, PDF and the revision button", async () => {
    stubApi({});
    await mount(SOURCE, () => {}, { actions: ["freeze"] });
    const header = findTestId("editor-header");
    expect(header.textContent).toContain("Gloves");
    for (const id of ["editor-save-status", "history-toggle", "pdf-download", "revision-action-freeze"]) {
      expect(header.querySelector(`[data-testid="${id}"]`), id).not.toBeNull();
    }
  });

  it("hides the preview with the preview toggle and keeps counting the checks", async () => {
    stubApi({ [PREVIEW]: () => json(200, { ...EMPTY_PREVIEW, checks: [makeIssue("code_fence", "block", 0)] }) });
    await mount();
    expect(findTestId("preview-toggle").getAttribute("aria-pressed")).toBe("true");
    await clickTestId("preview-toggle");
    expect(findTestId("preview-toggle").getAttribute("aria-pressed")).toBe("false");
    expect(findTestId("preview-pane").hidden).toBe(true);
    expect(readTestId("check-count-block")).toBe("Blocking 1");
  });
});

describe("SourceEditor — language switch", () => {
  const EIGHT_LINES: SourceView = { ...SOURCE, source: "a\nb\nc\nd\ne\nf\ng\nh\n" };
  const TWO_LANGS: Partial<RevisionDetail> = { sources: [makeMeta("ko"), makeMeta("en")] };
  const ONE_LANG: Partial<RevisionDetail> = { sources: [makeMeta("ko")], addable_langs: ["en"] };
  const SAVED = { version: 2, id_edits: [], saved_at: "2026-12-21T13:05:00+09:00" };
  const REFUSED = () => json(422, { detail: [{ type: "string_too_long", loc: ["body", "source"], msg: "too long" }] });
  const ADD_SOURCE = "POST /api/revisions/7/sources";

  function buildPairLineKey(from: DocLang, to: DocLang, line: number): string {
    return `GET /api/revisions/7/pair-line?from=${from}&to=${to}&line=${line}`;
  }

  function listCallKeys(fetchMock: ReturnType<typeof stubApi>): string[] {
    return fetchMock.mock.calls.map(([input, init]) => `${init?.method ?? "GET"} ${String(input)}`).filter((key) => !BACKGROUND_READS.has(key));
  }

  async function putCursorOnLine(view: EditorView, line: number) {
    await act(async () => {
      view.dispatch({ selection: { anchor: view.state.doc.line(line + 1).from } });
    });
  }

  /** Alt+L을 원문 칸에서 — 창의 캡처 듣기가 CodeMirror보다 먼저 받는다. macOS Option+L은 ¬를 친다 */
  async function pressAltL(view: EditorView): Promise<KeyboardEvent> {
    const event = new KeyboardEvent("keydown", { key: "¬", code: "KeyL", altKey: true, bubbles: true, cancelable: true });
    await act(async () => {
      view.contentDOM.dispatchEvent(event);
    });
    await settle();
    return event;
  }

  it("switches to the pair of the cursor block at the same height", async () => {
    const pairLine = buildPairLineKey("ko", "en", 5);
    const fetchMock = stubApi({ [SAVE]: () => json(200, SAVED), [pairLine]: () => json(200, { line: 7, found: true }) });
    const onOpenSource = vi.fn();
    const view = await mount(EIGHT_LINES, () => {}, { revision: TWO_LANGS, onOpenSource });
    await typeAt(view, 0, "!");
    await putCursorOnLine(view, 5);

    await clickTestId("lang-tab-en");

    expect(listCallKeys(fetchMock)).toEqual([SAVE, pairLine]); // 친 글이 서버에 간 뒤에 짝 줄을 묻는다 — 서버는 저장된 글로 짝을 찾는다
    expect(onOpenSource).toHaveBeenCalledWith("en", 7, expect.any(Number));
  });

  it("does not start to freeze while it is on its way to the other language", async () => {
    let answer: (response: Response) => void = () => {};
    stubApi({ [buildPairLineKey("ko", "en", 0)]: () => new Promise<Response>((resolve) => (answer = resolve)) });
    await mount(EIGHT_LINES, () => {}, { revision: TWO_LANGS, actions: ["freeze"] });
    await clickTestId("lang-tab-en");
    expect(findTestId<HTMLButtonElement>("revision-action-freeze").disabled).toBe(true);
    await act(async () => answer(json(500, {})));
    await settle();
    expect(findTestId<HTMLButtonElement>("revision-action-freeze").disabled).toBe(false);
  });

  it("stays when the flush fails", async () => {
    const fetchMock = stubApi({ [SAVE]: REFUSED });
    const onOpenSource = vi.fn();
    const view = await mount(EIGHT_LINES, () => {}, { revision: TWO_LANGS, onOpenSource });
    await typeAt(view, 0, "!");

    await clickTestId("lang-tab-en");

    expect(listCallKeys(fetchMock)).toEqual([SAVE]);
    expect(onOpenSource).not.toHaveBeenCalled();
    expect(readTestId("lang-switch-error")).toBe(`Could not switch the language: ${MESSAGES.en["status.422"]}`);
    expect(findTestId<HTMLButtonElement>("lang-tab-en").disabled).toBe(false); // 고친 뒤 다시 누를 수 있다
  });

  it("Alt+L toggles between the two languages", async () => {
    const pairLine = buildPairLineKey("ko", "en", 5);
    const fetchMock = stubApi({ [pairLine]: () => json(200, { line: 7, found: true }) });
    const onOpenSource = vi.fn();
    const view = await mount(EIGHT_LINES, () => {}, { revision: TWO_LANGS, onOpenSource });
    await putCursorOnLine(view, 5);

    const event = await pressAltL(view);

    expect(event.defaultPrevented).toBe(true); // 원문에 ¬가 들어가지 않는다
    expect(view.state.doc.toString()).toBe(EIGHT_LINES.source);
    expect(listCallKeys(fetchMock)).toEqual([pairLine]);
    expect(onOpenSource).toHaveBeenCalledWith("en", 7, expect.any(Number));

    // 한 언어 판이면 아무것도 하지 않는다 — 글쇠도 그대로 둔다
    await act(async () => root?.unmount());
    const lonelyFetch = stubApi({});
    const onLonelyOpen = vi.fn();
    const lonelyView = await mount(EIGHT_LINES, () => {}, { revision: ONE_LANG, onOpenSource: onLonelyOpen });
    const lonelyEvent = await pressAltL(lonelyView);
    expect(lonelyEvent.defaultPrevented).toBe(false);
    expect(listCallKeys(lonelyFetch)).toEqual([]);
    expect(onLonelyOpen).not.toHaveBeenCalled();
  });

  it("leaves Alt+L to an open dialog", async () => {
    const fetchMock = stubApi({});
    const onOpenSource = vi.fn();
    await mount(EIGHT_LINES, () => {}, { revision: TWO_LANGS, onOpenSource });
    await clickTestId("insert-table"); // 표 격자 창 — 옮기면 창에 쓰던 것을 잃는다
    const event = new KeyboardEvent("keydown", { key: "¬", code: "KeyL", altKey: true, bubbles: true, cancelable: true });

    await act(async () => {
      findTestId("table-grid-rows").dispatchEvent(event);
    });
    await settle();

    expect(event.defaultPrevented).toBe(false);
    expect(listCallKeys(fetchMock)).toEqual([]);
    expect(onOpenSource).not.toHaveBeenCalled();
  });

  it("adds a language and opens it at the same place", async () => {
    const pairLine = buildPairLineKey("ko", "en", 3);
    const fetchMock = stubApi({
      [SAVE]: () => json(200, SAVED),
      [ADD_SOURCE]: () => json(201, makeMeta("en")),
      [pairLine]: () => json(200, { line: 4, found: true }),
    });
    const onLanguageAdded = vi.fn<(lang: DocLang, line: number, top?: number) => Promise<void>>(async () => {});
    const view = await mount(EIGHT_LINES, () => {}, { revision: ONE_LANG, onLanguageAdded });
    await typeAt(view, 0, "!");
    await putCursorOnLine(view, 3);

    await clickTestId("lang-add-en");

    expect(listCallKeys(fetchMock)).toEqual([SAVE, ADD_SOURCE, pairLine]);
    expect(readJsonBody(fetchMock, ADD_SOURCE)).toEqual({ lang: "en" });
    expect(onLanguageAdded).toHaveBeenCalledWith("en", 4, expect.any(Number));
  });

  it("says why the language could not be added, stays and reads the revision again", async () => {
    stubApi({ [ADD_SOURCE]: () => json(409, { detail: { code: "lang_exists" } }) });
    const onLanguageAdded = vi.fn<(lang: DocLang, line: number, top?: number) => Promise<void>>(async () => {});
    const onRevisionChanged = vi.fn();
    await mount(EIGHT_LINES, () => {}, { revision: ONE_LANG, onLanguageAdded, onRevisionChanged });

    await clickTestId("lang-add-en");

    expect(onLanguageAdded).not.toHaveBeenCalled();
    expect(readTestId("lang-switch-error")).toBe(`Could not switch the language: ${MESSAGES.en["rule.lang_exists"]}`);
    expect(onRevisionChanged).toHaveBeenCalledTimes(1); // 남이 먼저 더했거나 판이 얼었다 — 탭이 서버와 맞게
    expect(findTestId<HTMLButtonElement>("lang-add-en").disabled).toBe(false);
  });

  it("reads the revision again when no answer came, for the language may be there already", async () => {
    stubApi({
      [ADD_SOURCE]: () => {
        throw new TypeError("Failed to fetch");
      },
    });
    const onRevisionChanged = vi.fn();
    await mount(EIGHT_LINES, () => {}, { revision: ONE_LANG, onRevisionChanged });

    await clickTestId("lang-add-en");

    expect(readTestId("lang-switch-error")).toBe(`Could not switch the language: ${MESSAGES.en["error.network"]}`);
    expect(onRevisionChanged).toHaveBeenCalledTimes(1);
  });

  it("opens the side-by-side view after the typing is saved", async () => {
    const fetchMock = stubApi({ [SAVE]: () => json(200, SAVED) });
    const onOpenView = vi.fn();
    const view = await mount(EIGHT_LINES, () => {}, { revision: TWO_LANGS, onOpenView });
    await typeAt(view, 0, "!");

    await clickTestId("lang-tab-pairs");

    expect(listCallKeys(fetchMock)).toEqual([SAVE]);
    expect(onOpenView).toHaveBeenCalledTimes(1);
  });

  it("goes from the checks to an AI draft in the side-by-side view after the typing is saved — not when the revision has one language", async () => {
    const draft = makeIssue("ai_draft", "block", 0, { block_id: "b-x7k2" });
    const fetchMock = stubApi({ [SAVE]: () => json(200, SAVED), [PREVIEW]: () => json(200, { ...EMPTY_PREVIEW, checks: [draft] }) });
    const onOpenView = vi.fn();
    const view = await mount(EIGHT_LINES, () => {}, { revision: TWO_LANGS, onOpenView });
    await typeAt(view, 0, "!");
    await clickTestId("check-pill");
    await clickTestId("check-open-drafts");
    expect(listCallKeys(fetchMock)).toEqual([SAVE]);
    expect(onOpenView).toHaveBeenCalledExactlyOnceWith("drafts", "b-x7k2");

    await act(async () => root?.unmount());
    await mount(EIGHT_LINES, () => {}, { revision: ONE_LANG });
    await clickTestId("check-pill");
    expect(host.querySelector('[data-testid="check-open-drafts"]')).toBeNull();
  });

  it("opens at the given top", async () => {
    stubApi({});
    const scrollIntoView = vi.spyOn(EditorView, "scrollIntoView");
    const view = await mount(EIGHT_LINES, () => {}, { initialLine: 3, initialTop: 120 });
    expect(view.state.selection.main.head).toBe(6);
    expect(scrollIntoView).toHaveBeenCalledWith(6, { y: "start", yMargin: 120 });
  });

  it("puts the line in the middle when no top is given", async () => {
    stubApi({});
    const scrollIntoView = vi.spyOn(EditorView, "scrollIntoView");
    await mount(EIGHT_LINES, () => {}, { initialLine: 3 });
    expect(scrollIntoView).toHaveBeenCalledWith(6, { y: "center" });
  });
});

describe("SourceEditor — a Word file dropped on the editor", () => {
  async function drop(view: EditorView, files: File[]) {
    const event = new Event("drop", { bubbles: true, cancelable: true });
    Object.defineProperty(event, "dataTransfer", { value: { files, types: ["Files"] } });
    await act(async () => {
      view.contentDOM.dispatchEvent(event);
    });
    await settle();
    return event;
  }

  it("recommends the new-document window on its Word tab with that file, and leaves this source as it is", async () => {
    stubApi({ "GET /api/doc-kinds": () => json(200, []), "GET /api/directory/departments": () => json(200, []) });
    const view = await mount();
    const event = await drop(view, [new File(["x"], "old-sop.docx")]);
    expect(event.defaultPrevented).toBe(true);
    expect(readTestId("import-file")).toContain("old-sop.docx");
    expect(readTestId("import-from-editor")).toContain("not changed");
    expect(view.state.doc.toString()).toBe("가\n");
  });
});
