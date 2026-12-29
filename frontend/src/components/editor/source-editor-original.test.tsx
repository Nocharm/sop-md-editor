// 편집 화면의 원래 Word 칸 이음 시험 — 들여온 판에만 뜨는 칸, 열 때만 받기, 커서와 문단 오가기, 다른 칸에 다녀와도 그대로, 지운 파일, 받기 단추, 크게 대조(원문 칸을 가리고 원본 옆에 미리보기).
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { EditorView } from "@codemirror/view";
import { act } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { RevisionDetail, RevisionImport } from "@/lib/api-documents";
import { MESSAGES } from "@/lib/i18n-messages";
import { forgetOriginal } from "@/lib/use-original-view";
import { PREVIEW_DELAY_MS } from "@/lib/use-preview";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";
import { makeOverview } from "@/test-utils/review-fixtures";
import { installRangeBoxes } from "@/test-utils/review-page";

import { SourceEditor } from "./source-editor";

installDomHarness();
beforeEach(installRangeBoxes); // CodeMirror의 굴리기가 쓴다
beforeEach(forgetOriginal);

const VIEW = "GET /api/imports/5/view";
const FILE = "GET /api/imports/5/file";
const samples = JSON.parse(readFileSync(resolve(import.meta.dirname, "../../../../backend/tests/word/view_samples.json"), "utf8")) as { name: string; docx: string; paragraphs: { mark: number; text: string }[] }[];
const sample = samples.find(({ name }) => name === "SHAPE_6_page_frame") as (typeof samples)[number];
const docx = Uint8Array.from(atob(sample.docx), (char) => char.charCodeAt(0));
const findMark = (text: string) => sample.paragraphs.find((paragraph) => paragraph.text === text)?.mark ?? 0;

const TEXT = "# 목적 {#b-aaaa}\n\n## 실행 {#b-bbbb}\n";
const IMPORTED: RevisionImport = { import_id: 5, is_confirmed: false, confirmed_by: null, confirmed_at: null, must_count: 0, has_file: true, print: null, actions: [] };

async function mountEditor(imported: RevisionImport | null, routes: Parameters<typeof stubApi>[0] = {}) {
  const revision: RevisionDetail = {
    id: 7,
    document: { id: 3, doc_no: null, title: "틀 표", kind: "SOP" },
    seq: 1,
    state: "draft",
    rev: null,
    rule_set: { id: 1, version: 1 },
    frozen_at: null,
    published_at: null,
    approved_on: null,
    effective_on: null,
    sources: [],
    actions: [],
    steps: [],
    addable_langs: [],
    review: { round: null, open_counts: {}, closed_no: null },
    imported,
    previous: null,
    next_rev: null,
    reimport: null,
  };
  const fetchMock = stubApi({
    "POST /api/revisions/7/preview": () =>
      json(200, {
        html: '<h1 data-line="0" data-block-id="b-aaaa">1 목적</h1><h2 data-line="2" data-block-id="b-bbbb">2.2 실행</h2>',
        checks: [],
        numbers: [],
        targets: [],
        blocks: [
          { id: "b-aaaa", kind: "heading", line_start: 0, line_end: 1 },
          { id: "b-bbbb", kind: "heading", line_start: 2, line_end: 3 },
        ],
      }),
    "GET /api/revisions/7/review": () => json(200, makeOverview()),
    "GET /api/revisions/7/review/threads?lang=ko": () => json(200, { versions: { ko: 1 }, threads: [] }),
    [VIEW]: () => new Response(docx),
    "GET /api/imports/5/marks?lang=ko": () => json(200, { marks: { "b-aaaa": findMark("1.목적"), "b-bbbb": findMark("2.2실행") } }),
    "GET /api/imports/5/marks?lang=en": () => json(200, { marks: {} }),
    ...routes,
  });
  await renderUi(
    <SourceEditor
      revision={revision}
      header={{ crumbs: [], title: "틀 표", meta: null }}
      source={{ lang: "ko", source: TEXT, version: 1, author_login: "qa.jung", author_name: "Minseo Jung", updated_at: "2026-12-23T12:00:00+09:00", can_write: true }}
      onReload={() => {}}
      onRevisionChanged={() => {}}
      onOpenedNext={() => {}}
      onOpenSource={() => {}}
      onOpenView={() => {}}
      onOpenThread={() => {}}
      onLanguageAdded={async () => {}}
    />,
  );
  const view = EditorView.findFromDOM(document.querySelector<HTMLElement>(".cm-content") as HTMLElement);
  if (!view) throw new Error("the editor was not mounted");
  return { view, fetchMock };
}

async function openOriginal(): Promise<void> {
  await clickTestId("editor-side-word");
  for (let turn = 0; turn < 200 && hasTestId("original-loading"); turn += 1) await settle();
  await settle();
}

const getFrameDoc = () => findTestId<HTMLIFrameElement>("original-frame").contentDocument as Document;
const readPicked = () => Array.from(getFrameDoc().querySelectorAll(".original-picked"), (element) => element.textContent?.trim());
const countViews = (fetchMock: ReturnType<typeof stubApi>) => listCalls(fetchMock).filter((call) => call === VIEW).length;

describe("SourceEditor — the original Word document", () => {
  it("has no such pane for a revision that did not come from Word itself — written here, or the next one after it", async () => {
    await mountEditor(null);
    expect(hasTestId("editor-side-word")).toBe(false);
  });

  it("reads nothing until the pane is opened, then covers the preview without taking it down", async () => {
    const { fetchMock } = await mountEditor(IMPORTED);
    expect([readTestId("editor-side-word"), readTestId("editor-side-print")]).toEqual(["Word", "PDF"]);
    expect(listCalls(fetchMock).some((call) => call.includes("/api/imports/"))).toBe(false);
    await openOriginal();
    expect(findTestId("editor-side-word").getAttribute("aria-pressed")).toBe("true");
    expect(findTestId("editor-side-preview").getAttribute("aria-pressed")).toBe("false");
    expect(findTestId("preview-pane").className).toContain("invisible");
    expect(hasTestId("original-download")).toBe(true);
    expect(getFrameDoc().body.textContent).toContain("밸브를 연다.");
  });

  it("says what was edited while the original is in front, and opens the preview from there", async () => {
    let title = "목적";
    const { view } = await mountEditor(IMPORTED, {
      "POST /api/revisions/7/preview": () => json(200, { html: `<h1 data-line="0" data-block-id="b-aaaa">${title}</h1>`, checks: [], numbers: [], guides: [], tables: [], texts: [], targets: [], blocks: [] }),
    });
    await openOriginal();
    expect([hasTestId("editor-side-changes"), hasTestId("change-peek")]).toEqual([false, false]);
    title = "목적과 범위";
    await act(async () => {
      view.dispatch({ changes: { from: 4, insert: "과 범위" } });
      await new Promise((resolve) => setTimeout(resolve, PREVIEW_DELAY_MS + 50));
    });
    expect([readTestId("editor-side-changes"), readTestId("change-peek")]).toEqual(["1", `${MESSAGES.en["editor.changes.peek"]}목적목적과 범위`]);
    await clickTestId("change-peek");
    expect([findTestId("editor-side-preview").getAttribute("aria-pressed"), hasTestId("editor-side-changes"), hasTestId("change-peek")]).toEqual(["true", false, false]);
  });

  it("follows the cursor of the source text, and moves it to a pressed paragraph", async () => {
    const { view } = await mountEditor(IMPORTED);
    await openOriginal();
    expect(readPicked()).toEqual(["1. 목적"]);
    await act(async () => view.dispatch({ selection: { anchor: TEXT.indexOf("실행") } }));
    expect(readPicked()).toEqual(["2.2 실행"]);

    await act(async () => {
      const paragraph = getFrameDoc().getElementById(`p${findMark("1.목적")}`)?.parentElement;
      paragraph?.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
    });
    expect(view.state.selection.main.head).toBe(0);
    expect(document.activeElement).toBe(view.contentDOM);
    expect(readPicked()).toEqual(["1. 목적"]);
  });

  it("is still there after a look at another pane", async () => {
    const { fetchMock } = await mountEditor(IMPORTED);
    await openOriginal();
    const drawn = getFrameDoc();
    await clickTestId("editor-side-threads");
    expect(findTestId("original-frame").closest(".invisible")).not.toBeNull();
    expect(hasTestId("original-download")).toBe(false); // 받기 단추는 원본을 보는 동안만 탭 줄에 있다
    await clickTestId("preview-toggle");
    await clickTestId("preview-toggle");
    await openOriginal();
    expect(getFrameDoc()).toBe(drawn);
    expect(countViews(fetchMock)).toBe(1);
  });

  it("says the file is no longer kept, and offers no download and nothing to compare", async () => {
    const { fetchMock } = await mountEditor({ ...IMPORTED, has_file: false });
    const tabs = ["editor-side-word", "editor-side-print"].map((id) => findTestId<HTMLButtonElement>(id));
    expect(tabs.map(({ disabled, title }) => [disabled, title])).toEqual([[true, MESSAGES.en["rule.import_file_gone"]], [true, MESSAGES.en["rule.import_file_gone"]]]);
    expect([hasTestId("original-download"), hasTestId("original-compare")]).toEqual([false, false]);
    expect(countViews(fetchMock)).toBe(0);
  });

  it("leaves only the reason and the download when the document cannot be drawn", async () => {
    const saved: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function save(this: HTMLAnchorElement) {
      saved.push(this.download);
    });
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => {} }));
    let isRefused = true;
    await mountEditor(IMPORTED, {
      [VIEW]: () => new Response("not a zip"),
      [`${VIEW}?plain=true`]: () => new Response("not a zip"),
      [FILE]: () => (isRefused ? json(404, { detail: { code: "import_file_gone" } }) : new Response(docx, { headers: { "Content-Disposition": "attachment; filename*=UTF-8''%ED%8B%80.docx" } })),
    });
    await openOriginal();
    expect(readTestId("original-error")).toBe(MESSAGES.en["original.draw-failed"]);
    expect(hasTestId("original-frame")).toBe(false);
    await clickTestId("original-download");
    expect(readTestId("original-download-error")).toContain(MESSAGES.en["rule.import_file_gone"]);
    isRefused = false;
    await clickTestId("original-download");
    expect(hasTestId("original-download-error")).toBe(false);
    expect(saved).toEqual(["틀.docx"]);
  });
});

describe("SourceEditor — the original beside the preview", () => {
  const isCovered = (id: string) => findTestId(id).closest(".invisible") !== null;
  const isOff = (id: string) => findTestId<HTMLButtonElement>(id).disabled;
  const readCompared = () => Array.from(findTestId("preview-pane").querySelectorAll("[data-compared]"), (block) => block.textContent);

  async function openCompare() {
    const mounted = await mountEditor(IMPORTED);
    await openOriginal();
    await clickTestId("original-compare");
    return mounted;
  }

  it("takes the place of the source text, with the preview at its side, and gives it back", async () => {
    const { fetchMock } = await openCompare();
    const drawn = getFrameDoc();
    expect(["editor-source", "original-frame", "preview-pane"].map(isCovered)).toEqual([true, false, false]);
    expect(["insert-heading", "insert-table", "preview-toggle"].map(isOff)).toEqual([true, true, true]); // 보이지 않는 글에 넣지 않는다
    expect(readTestId("original-compare")).toBe(MESSAGES.en["original.compare-end"]);
    await clickTestId("original-compare");
    expect(["editor-source", "original-frame", "preview-pane"].map(isCovered)).toEqual([false, false, true]);
    expect(["insert-heading", "insert-table", "preview-toggle"].map(isOff)).toEqual([false, false, false]);
    expect(readTestId("original-compare")).toBe(MESSAGES.en["original.compare"]);
    expect([getFrameDoc() === drawn, countViews(fetchMock), readCompared()]).toEqual([true, 1, []]);
  });

  it("marks the same paragraph on both sides, whichever is pressed", async () => {
    const { view } = await openCompare();
    expect([readPicked(), readCompared()]).toEqual([["1. 목적"], ["1 목적"]]);
    await act(async () => findTestId("preview-pane").querySelector<HTMLElement>('[data-block-id="b-bbbb"]')?.click());
    expect([readPicked(), readCompared()]).toEqual([["2.2 실행"], ["2.2 실행"]]);
    await act(async () => {
      const paragraph = getFrameDoc().getElementById(`p${findMark("1.목적")}`)?.parentElement;
      paragraph?.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
    });
    expect([readPicked(), readCompared()]).toEqual([["1. 목적"], ["1 목적"]]);
    expect(view.state.selection.main.head).toBe(0); // 가려진 원문의 커서가 축이다
  });

  it("ends when another pane is opened, and does not come back by itself", async () => {
    await openCompare();
    await clickTestId("editor-side-preview");
    expect(["editor-source", "preview-pane"].map(isCovered)).toEqual([false, false]);
    await clickTestId("editor-side-word");
    expect([isCovered("editor-source"), readTestId("original-compare")]).toEqual([false, MESSAGES.en["original.compare"]]);
  });
});
