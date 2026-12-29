// 원본 칸과 그 탭 시험 — 출력물이 있으면 그것부터, 두 보기를 오가도 다시 받지 않기, 없으면 꺼진 PDF 탭과 올리기(고르기 · 끌어 놓기) · 교체 · 삭제, 바꿀 수 없는 사람의 화면. 종이는 진짜 pdf.js가 열고 그리는 것만 흉내다.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { act, useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { PrintFile, RevisionImport } from "@/lib/api-documents";
import { MESSAGES } from "@/lib/i18n-messages";
import { forgetOriginal } from "@/lib/use-original-view";
import { useOriginalPrint } from "@/lib/use-original-print";
import { forgetPrint } from "@/lib/use-print-view";
import type { OriginalKind } from "@/lib/use-side-work";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";

import { OriginalSide } from "./original-side";
import { OriginalActions, OriginalTabs } from "./original-tabs";

vi.mock("@/lib/print-render", async (load) => {
  const real = await load<typeof import("@/lib/print-render")>();
  return { ...real, openPrint: async (file: Blob) => ({ ...(await real.openPrint(file)), drawPage: async () => document.createElement("canvas") }) };
});

installDomHarness();
beforeEach(forgetOriginal);
beforeEach(forgetPrint);

const VIEW = "GET /api/imports/5/view";
const PRINT = "GET /api/imports/5/print";
const PUT = "PUT /api/imports/5/print";
const sample = JSON.parse(readFileSync(resolve(import.meta.dirname, "../../../../backend/tests/imports/print_sample.json"), "utf8")) as { view: string; pdf: string };
const unpack = (packed: string) => Uint8Array.from(atob(packed), (char) => char.charCodeAt(0));
const OLD: PrintFile = { name: "옛 종이.pdf", size: 2_048 };
const NEW: PrintFile = { name: "새 종이.pdf", size: 4_096 };
const IMPORTED: RevisionImport = { import_id: 5, is_confirmed: false, confirmed_by: null, confirmed_at: null, must_count: 0, has_file: true, print: null, actions: ["change_print"] };

async function mountSide(imported: Partial<RevisionImport> = {}, routes: Parameters<typeof stubApi>[0] = {}) {
  const fetchMock = stubApi({
    [VIEW]: () => new Response(unpack(sample.view)),
    [PRINT]: () => new Response(unpack(sample.pdf)),
    "GET /api/imports/5/marks?lang=ko": () => json(200, { marks: {} }),
    "GET /api/imports/5/marks?lang=en": () => json(200, { marks: {} }),
    ...routes,
  });
  const onChanged = vi.fn();
  function Host() {
    const [kind, setKind] = useState<OriginalKind | null>(null);
    const full = { ...IMPORTED, ...imported };
    const original = useOriginalPrint(full, kind, setKind, onChanged);
    return (
      <>
        <OriginalTabs hasFile original={original} isActive onPick={setKind} />
        <OriginalActions imported={full} original={original} />
        <OriginalSide importId={full.import_id} original={original} lang="ko" isActive cursorBlockId={null} readBlocks={() => []} onSelectLine={() => {}} beside={null} />
      </>
    );
  }
  await renderUi(<Host />);
  await waitForPanes();
  return { fetchMock, onChanged };
}

async function waitForPanes(): Promise<void> {
  for (let turn = 0; turn < 300 && (hasTestId("print-loading") || hasTestId("original-loading")); turn += 1) await settle();
  await settle();
}

const isShown = (id: string) => hasTestId(id) && findTestId(id).closest(".invisible") === null;
const makePdf = (name: string) => new File([unpack(sample.pdf)], name, { type: "application/pdf" });

async function pickPdf(input: string, file: File): Promise<void> {
  const element = findTestId<HTMLInputElement>(input);
  Object.defineProperty(element, "files", { value: [file], configurable: true });
  await act(async () => void element.dispatchEvent(new Event("change", { bubbles: true })));
  await waitForPanes();
}

describe("OriginalSide — choosing how to look", () => {
  it("opens on the paper when there is one, and draws the Word file only when it is asked for", async () => {
    const { fetchMock } = await mountSide({ print: OLD });
    expect([findTestId("editor-side-print").getAttribute("aria-pressed"), readTestId("print-page-count")]).toEqual(["true", "Page 1 / 6"]);
    expect(hasTestId("original-pane")).toBe(false);
    await clickTestId("editor-side-word");
    await waitForPanes();
    expect([isShown("original-frame"), isShown("print-scroller")]).toEqual([true, false]);
    await clickTestId("editor-side-print");
    expect([isShown("original-frame"), isShown("print-scroller")]).toEqual([false, true]);
    expect(listCalls(fetchMock).filter((call) => call === PRINT)).toHaveLength(1);
  });

  it("says that edits are not shown here", async () => {
    await mountSide();
    expect([readTestId("original-strip"), findTestId("original-tabs").getAttribute("aria-label")]).toEqual([MESSAGES.en["original.fixed"], MESSAGES.en["original.fixed"]]);
  });

  it("opens on the Word view without a PDF", async () => {
    await mountSide();
    expect([findTestId("editor-side-word").getAttribute("aria-pressed"), isShown("original-frame")]).toEqual(["true", true]);
    expect([findTestId<HTMLButtonElement>("editor-side-print").disabled, hasTestId("print-choose")]).toEqual([true, true]); // 없는 것은 끄고, 올리는 길을 곁에
  });

  it("tells a person who may not add a PDF that there is none", async () => {
    await mountSide({ actions: [] });
    expect([findTestId<HTMLButtonElement>("editor-side-print").disabled, findTestId("editor-side-print").title, hasTestId("print-choose")]).toEqual([true, MESSAGES.en["print.none"], false]);
  });
});

describe("OriginalSide — the PDF", () => {
  it("is uploaded with its name in a header, not in the address, and shown at once", async () => {
    const { fetchMock, onChanged } = await mountSide({}, { [PUT]: () => json(200, NEW) });
    await pickPdf("print-file-input", makePdf(NEW.name));
    expect(readTestId("print-page-count")).toBe("Page 1 / 6");
    const sent = fetchMock.mock.calls.find(([, init]) => init?.method === "PUT");
    expect(String(sent?.[0])).toBe("/api/imports/5/print");
    expect(new Headers(sent?.[1]?.headers).get("X-File-Name")).toBe(encodeURIComponent(NEW.name));
    expect((sent?.[1]?.body as ArrayBuffer).byteLength).toBe(unpack(sample.pdf).byteLength);
    expect(onChanged).toHaveBeenCalledOnce();
  });

  it("can be dropped on the original too", async () => {
    await mountSide({}, { [PUT]: () => json(200, NEW) });
    const drop = Object.assign(new Event("drop", { bubbles: true, cancelable: true }), { dataTransfer: { files: [makePdf(NEW.name)] } });
    await act(async () => void findTestId("original-side").dispatchEvent(drop));
    await waitForPanes();
    expect([drop.defaultPrevented, readTestId("print-page-count")]).toEqual([true, "Page 1 / 6"]);
  });

  it("is refused before it is sent when it is no PDF, and in the server's words when the server says so", async () => {
    const { fetchMock, onChanged } = await mountSide({}, { [PUT]: () => json(422, { detail: { code: "print_not_pdf" } }) });
    await pickPdf("print-file-input", new File(["x"], "sop.docx"));
    expect(readTestId("print-upload-error")).toBe(MESSAGES.en["rule.print_not_pdf"]);
    expect(listCalls(fetchMock)).not.toContain(PUT);
    await pickPdf("print-file-input", makePdf("wrapped.pdf"));
    expect(readTestId("print-upload-error")).toContain(MESSAGES.en["rule.print_not_pdf"]);
    expect([hasTestId("print-choose"), onChanged.mock.calls.length]).toEqual([true, 0]);
  });

  it("is replaced from the menu, and the new one is read", async () => {
    const { fetchMock } = await mountSide({ print: OLD }, { [PUT]: () => json(200, NEW) });
    await clickTestId("print-more");
    expect(readTestId("print-name")).toBe("옛 종이.pdf (2 KB)");
    await clickTestId("print-replace");
    await pickPdf("print-replace-input", makePdf(NEW.name));
    expect(listCalls(fetchMock).filter((call) => call === PRINT)).toHaveLength(2);
    await clickTestId("print-more");
    expect(readTestId("print-name")).toBe("새 종이.pdf (4 KB)");
  });

  it("is deleted after a question, and leaves the button to add another", async () => {
    let isRefused = true;
    const { fetchMock, onChanged } = await mountSide({ print: OLD }, { "DELETE /api/imports/5/print": () => (isRefused ? json(403, { detail: { code: "not_allowed" } }) : new Response(null, { status: 204 })) });
    await clickTestId("print-more");
    await clickTestId("print-delete");
    expect(listCalls(fetchMock).some((call) => call.startsWith("DELETE"))).toBe(false);
    await clickTestId("print-delete-confirm");
    expect(readTestId("print-delete-error")).toBe(MESSAGES.en["rule.not_allowed"]);
    isRefused = false;
    await clickTestId("print-delete-confirm");
    expect([hasTestId("print-delete-dialog"), hasTestId("print-choose"), hasTestId("print-more")]).toEqual([false, true, false]);
    expect(onChanged).toHaveBeenCalledOnce();
  });

  it("has no menu for a person who may not change it", async () => {
    await mountSide({ print: OLD, actions: [] });
    expect([hasTestId("print-more"), readTestId("print-page-count")]).toEqual([false, "Page 1 / 6"]);
  });
});
