// 새 문서 창 시험 — [빈 문서 | Word에서], 올리기 앞 거름(.doc · 25 MB), 읽는 동안 안내와 멈춤, 서버 거절 문구, 읽기가 끝나면 미리보기 화면으로.
import { act } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { changeValue, clickTestId, findTestId, hasTestId, installDomHarness, json, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";
import { makeImportView } from "@/test-utils/import-fixtures";

import { NewDocumentModal } from "./new-document-modal";

const router = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));

installDomHarness();

beforeEach(() => router.push.mockReset());

const BASE_ROUTES = {
  "GET /api/doc-kinds": () => json(200, [{ kind: "sop", version: 1 }]),
  "GET /api/directory/departments": () => json(200, []),
};

async function chooseFile(file: File): Promise<void> {
  const input = findTestId<HTMLInputElement>("import-file-input");
  Object.defineProperty(input, "files", { value: [file], configurable: true });
  await act(async () => {
    input.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await settle();
}

async function dropFiles(files: File[]): Promise<void> {
  const event = new Event("drop", { bubbles: true, cancelable: true });
  Object.defineProperty(event, "dataTransfer", { value: { files } });
  await act(async () => {
    findTestId("import-dropzone").dispatchEvent(event);
  });
  await settle();
}

function bigFile(name: string, size: number): File {
  const file = new File(["x"], name);
  Object.defineProperty(file, "size", { value: size });
  return file;
}

describe("NewDocumentModal — From Word", () => {
  it("starts on the blank form and switches to the Word upload with the .doc note and the limit", async () => {
    stubApi(BASE_ROUTES);
    await renderUi(<NewDocumentModal onClose={vi.fn()} />);
    expect(hasTestId("new-doc-kind")).toBe(true);
    expect(findTestId("new-doc-mode-blank").getAttribute("aria-current")).toBe("page");
    await clickTestId("new-doc-mode-word");
    expect(hasTestId("new-doc-kind")).toBe(false);
    expect(hasTestId("new-doc-submit")).toBe(false);
    expect(readTestId("import-dropzone")).toContain("25 MB");
    expect(readTestId("import-doc-note")).toContain(".docx");
    expect((findTestId("import-read") as HTMLButtonElement).disabled).toBe(true);
  });

  it("explains an old .doc file before anything is sent, and keeps Read off", async () => {
    const fetchMock = stubApi(BASE_ROUTES);
    await renderUi(<NewDocumentModal onClose={vi.fn()} />);
    await clickTestId("new-doc-mode-word");
    await chooseFile(new File(["x"], "old.doc"));
    expect(readTestId("import-file-problem")).toContain("save it as .docx");
    expect((findTestId("import-read") as HTMLButtonElement).disabled).toBe(true);
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
  });

  it("stops a file over 25 MB on the screen with the same words as the server", async () => {
    stubApi(BASE_ROUTES);
    await renderUi(<NewDocumentModal onClose={vi.fn()} />);
    await clickTestId("new-doc-mode-word");
    await dropFiles([bigFile("huge.docx", 26 * 1024 * 1024)]);
    expect(readTestId("import-file-problem")).toContain("larger than 25 MB");
    expect((findTestId("import-read") as HTMLButtonElement).disabled).toBe(true);
  });

  it("takes the first of several dropped files and says one at a time", async () => {
    stubApi(BASE_ROUTES);
    await renderUi(<NewDocumentModal onClose={vi.fn()} />);
    await clickTestId("new-doc-mode-word");
    await dropFiles([new File(["x"], "a.docx"), new File(["x"], "b.docx")]);
    expect(readTestId("import-file")).toContain("a.docx");
    expect(hasTestId("import-one-file")).toBe(true);
  });

  it("sends the file, shows the wait, and opens the preview screen of the new import", async () => {
    let finish: (response: Response) => void = () => undefined;
    const fetchMock = stubApi({
      ...BASE_ROUTES,
      "POST /api/imports": () => new Promise<Response>((resolve) => (finish = resolve)),
    });
    await renderUi(<NewDocumentModal onClose={vi.fn()} />);
    await clickTestId("new-doc-mode-word");
    await chooseFile(new File(["x"], "sop.docx"));
    expect(readTestId("import-file")).toContain("sop.docx");
    await clickTestId("import-read");
    expect(readTestId("import-reading")).toContain("up to 60 seconds");
    expect(hasTestId("import-read-stop")).toBe(true);
    const form = fetchMock.mock.calls.find(([, init]) => init?.method === "POST")?.[1]?.body as FormData;
    expect((form.get("file") as File).name).toBe("sop.docx");
    await act(async () => finish(json(201, makeImportView({ id: 7 }))));
    await settle();
    expect(router.push).toHaveBeenCalledWith("/import/7");
  });

  it("shows the server's refusal in words and lets the person choose again", async () => {
    stubApi({ ...BASE_ROUTES, "POST /api/imports": () => json(422, { detail: { code: "import_not_docx", reason: "pdf" } }) });
    await renderUi(<NewDocumentModal onClose={vi.fn()} />);
    await clickTestId("new-doc-mode-word");
    await chooseFile(new File(["x"], "sop.docx"));
    await clickTestId("import-read");
    expect(readTestId("import-read-error")).toContain("A PDF cannot be imported");
    expect(hasTestId("import-reading")).toBe(false);
    expect((findTestId("import-read") as HTMLButtonElement).disabled).toBe(false);
    expect(router.push).not.toHaveBeenCalled();
  });

  it("says so when no answer came, since the file may have been read already", async () => {
    stubApi({ ...BASE_ROUTES, "POST /api/imports": () => json(502, { detail: "bad gateway" }) });
    await renderUi(<NewDocumentModal onClose={vi.fn()} />);
    await clickTestId("new-doc-mode-word");
    await chooseFile(new File(["x"], "sop.docx"));
    await clickTestId("import-read");
    expect(readTestId("import-read-error")).toContain("No answer came from the server");
  });

  it("stops waiting on request, and nothing opens even if the server answers later", async () => {
    stubApi({
      ...BASE_ROUTES,
      "POST /api/imports": (init) =>
        new Promise<Response>((_resolve, reject) => init?.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")))),
    });
    await renderUi(<NewDocumentModal onClose={vi.fn()} />);
    await clickTestId("new-doc-mode-word");
    await chooseFile(new File(["x"], "sop.docx"));
    await clickTestId("import-read");
    await clickTestId("import-read-stop");
    expect(hasTestId("import-read-stopped")).toBe(true);
    expect(hasTestId("import-reading")).toBe(false);
    expect(router.push).not.toHaveBeenCalled();
  });

  it("cuts the wait when the window is closed while reading", async () => {
    const signals: (AbortSignal | null | undefined)[] = [];
    stubApi({
      ...BASE_ROUTES,
      "POST /api/imports": (init) => {
        signals.push(init?.signal);
        return new Promise<Response>(() => undefined);
      },
    });
    const onClose = vi.fn();
    await renderUi(<NewDocumentModal onClose={onClose} />);
    await clickTestId("new-doc-mode-word");
    await chooseFile(new File(["x"], "sop.docx"));
    await clickTestId("import-read");
    await clickTestId("new-doc-cancel");
    expect(onClose).toHaveBeenCalled();
    expect(signals[0]?.aborted).toBe(true);
  });

  it("opens on Word with the file that was dropped on the editor, and says this document stays as it is", async () => {
    stubApi(BASE_ROUTES);
    await renderUi(<NewDocumentModal initialFile={new File(["x"], "dropped.docx")} onClose={vi.fn()} />);
    expect(hasTestId("import-dropzone")).toBe(true);
    expect(readTestId("import-file")).toContain("dropped.docx");
    expect(readTestId("import-from-editor")).toContain("not changed");
    expect((findTestId("import-read") as HTMLButtonElement).disabled).toBe(false);
  });

  it("keeps the blank form checks working in the first mode", async () => {
    stubApi(BASE_ROUTES);
    await renderUi(<NewDocumentModal onClose={vi.fn()} />);
    await changeValue("new-doc-title", "Plain");
    await clickTestId("new-doc-submit"); // 종류 · 언어가 비었으니 막힌다
    expect(readTestId("new-doc-field-error")).toContain("document type");
  });
});
