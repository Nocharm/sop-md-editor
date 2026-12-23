// Word 올리기에 함께 고르는 출력물 PDF 시험 — 제자리로 나누기, 고르는 순간 읽기, Word를 읽은 뒤에 올리기, 못 올려도 이어지고 까닭은 다음 화면이 한 번. Word 쪽은 new-document-modal.test가 본다.
import { act } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { MESSAGES } from "@/lib/i18n-messages";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";
import { makeImportView, PREVIEW_HTML } from "@/test-utils/import-fixtures";

import { ImportScreen } from "./import-screen";
import { UploadStep } from "./upload-step";

const router = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));

installDomHarness();
beforeEach(() => router.push.mockReset());

const READ = "POST /api/imports";
const PUT = "PUT /api/imports/1/print";
const word = () => new File(["word"], "sop.docx");
const pdf = (name = "종이.pdf") => new File(["%PDF-paper"], name);

async function pick(input: string, files: File[]): Promise<void> {
  const element = findTestId<HTMLInputElement>(input);
  Object.defineProperty(element, "files", { value: files, configurable: true });
  await act(async () => void element.dispatchEvent(new Event("change", { bubbles: true })));
  await settle();
}

async function drop(files: File[]): Promise<void> {
  const event = Object.assign(new Event("drop", { bubbles: true, cancelable: true }), { dataTransfer: { files } });
  await act(async () => void findTestId("import-dropzone").dispatchEvent(event));
  await settle();
}

describe("UploadStep — the PDF of the printed original", () => {
  it("goes up after the Word file was read, from the bytes read when it was chosen, its name in a header", async () => {
    const fetchMock = stubApi({ [READ]: () => json(201, makeImportView()), [PUT]: () => json(200, { name: "종이.pdf", size: 10 }) });
    await renderUi(<UploadStep />);
    expect(readTestId("import-print")).toContain(MESSAGES.en["print.hint"]);
    await pick("import-file-input", [word()]);
    const paper = pdf();
    const read = vi.spyOn(paper, "arrayBuffer");
    await pick("import-print-input", [paper]);
    expect([read.mock.calls.length, readTestId("import-print-file")]).toEqual([1, "종이.pdf (10 B)"]);
    await clickTestId("import-read");
    expect(listCalls(fetchMock)).toEqual([READ, PUT]);
    const sent = fetchMock.mock.calls[1][1];
    expect([new Headers(sent?.headers).get("X-File-Name"), new TextDecoder().decode(sent?.body as ArrayBuffer)]).toEqual([encodeURIComponent("종이.pdf"), "%PDF-paper"]);
    expect(router.push).toHaveBeenCalledWith("/import/1");
  });

  it("is sorted out when it is dropped together with the Word file, or after it", async () => {
    stubApi({});
    await renderUi(<UploadStep />);
    await drop([pdf("a.pdf"), word()]);
    expect([readTestId("import-file"), readTestId("import-print-file"), hasTestId("import-one-file")]).toEqual(["sop.docx (4 B)", "a.pdf (10 B)", false]);
    await drop([pdf("b.pdf")]);
    expect([readTestId("import-file"), readTestId("import-print-file")]).toEqual(["sop.docx (4 B)", "b.pdf (10 B)"]);
    await clickTestId("import-print-remove");
    expect(hasTestId("import-print-file")).toBe(false);
  });

  it("cannot stand for the Word file — a PDF alone is told why", async () => {
    stubApi({});
    await renderUi(<UploadStep />);
    await drop([pdf()]);
    expect(readTestId("import-file-problem")).toBe(MESSAGES.en["rule.import_not_docx.pdf"]);
    expect([hasTestId("import-print-file"), findTestId<HTMLButtonElement>("import-read").disabled]).toEqual([false, true]);
  });

  it("is not taken when it is something else, and the Word file can still be read", async () => {
    const fetchMock = stubApi({ [READ]: () => json(201, makeImportView()) });
    await renderUi(<UploadStep />);
    await pick("import-file-input", [word()]);
    await pick("import-print-input", [new File(["x"], "scan.png")]);
    expect(readTestId("import-print-problem")).toBe(MESSAGES.en["rule.print_not_pdf"]);
    await clickTestId("import-read");
    expect(listCalls(fetchMock)).toEqual([READ]);
    expect(router.push).toHaveBeenCalledWith("/import/1");
  });

  it("goes with a Word file that is imported again into a revision", async () => {
    const fetchMock = stubApi({ "POST /api/imports/for-revision/7": () => json(201, makeImportView()), [PUT]: () => json(200, { name: "종이.pdf", size: 10 }) });
    await renderUi(<UploadStep revisionId={7} />);
    await drop([word(), pdf()]);
    await clickTestId("import-read");
    expect(listCalls(fetchMock)).toEqual(["POST /api/imports/for-revision/7", PUT]);
  });
});

describe("a PDF that could not be uploaded", () => {
  const SCREEN = {
    "GET /api/imports/1": () => json(200, makeImportView()),
    "GET /api/imports/1/preview?lang=ko": () => json(200, { html: PREVIEW_HTML }),
    "GET /api/doc-kinds": () => json(200, []),
    "GET /api/directory/departments": () => json(200, []),
    "GET /api/icons": () => json(200, []),
  };

  it("does not stop the import — the next screen says so once", async () => {
    stubApi({ ...SCREEN, [READ]: () => json(201, makeImportView()), [PUT]: () => json(422, { detail: { code: "print_not_pdf" } }) });
    await renderUi(<UploadStep />);
    await drop([word(), pdf()]);
    await clickTestId("import-read");
    expect(router.push).toHaveBeenCalledWith("/import/1");
    await renderUi(<ImportScreen importId={1} />);
    expect(readTestId("import-print-failed")).toContain(MESSAGES.en["rule.print_not_pdf"]);
  });

  it("is not told to another import, and a PDF that did arrive is shown by name", async () => {
    stubApi({ ...SCREEN, "GET /api/imports/1": () => json(200, makeImportView({ print: { name: "종이.pdf", size: 2_048 } })) });
    await renderUi(<ImportScreen importId={1} />);
    expect(hasTestId("import-print-failed")).toBe(false);
    expect(readTestId("import-print-name")).toBe("PDF: 종이.pdf · 2 KB");
  });
});
