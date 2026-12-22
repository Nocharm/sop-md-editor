// 새 문서 창 시험 — [빈 문서 | Word에서], 올리기 앞 거름(.doc · 25 MB), 읽는 동안 안내와 멈춤, 서버 거절 문구, 읽기가 끝나면 미리보기 화면으로.
import { act, useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { changeValue, clickTestId, findTestId, hasTestId, installDomHarness, json, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";
import { makeImportView } from "@/test-utils/import-fixtures";

import { pickFile } from "@/lib/picked-file";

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
    expect(readTestId("import-reading")).toContain("up to 90 seconds");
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

  it("cuts the wait when the window is closed while reading, and a late answer opens nothing", async () => {
    const signals: (AbortSignal | null | undefined)[] = [];
    let finish: (response: Response) => void = () => undefined;
    stubApi({
      ...BASE_ROUTES,
      "POST /api/imports": (init) => {
        signals.push(init?.signal);
        return new Promise<Response>((resolve) => (finish = resolve));
      },
    });
    function Host() {
      const [isOpen, setIsOpen] = useState(true);
      return isOpen ? <NewDocumentModal onClose={() => setIsOpen(false)} /> : <p data-testid="closed" />;
    }
    await renderUi(<Host />);
    await clickTestId("new-doc-mode-word");
    await chooseFile(new File(["x"], "sop.docx"));
    await clickTestId("import-read");
    await clickTestId("new-doc-cancel");
    expect(hasTestId("closed")).toBe(true);
    expect(signals[0]?.aborted).toBe(true);
    await act(async () => finish(json(201, makeImportView({ id: 9 }))));
    await settle();
    expect(router.push).not.toHaveBeenCalled(); // 닫은 사람의 화면을 옮기지 않는다
  });

  it("cuts the wait when the person goes to the blank form, so coming back never makes two reads", async () => {
    const signals: (AbortSignal | null | undefined)[] = [];
    const finishes: ((response: Response) => void)[] = [];
    stubApi({
      ...BASE_ROUTES,
      "POST /api/imports": (init) => {
        signals.push(init?.signal);
        return new Promise<Response>((resolve) => finishes.push(resolve));
      },
    });
    await renderUi(<NewDocumentModal onClose={vi.fn()} initialFile={pickFile(new File(["x"], "dropped.docx"))} />);
    await clickTestId("import-read");
    await clickTestId("new-doc-mode-blank");
    expect(signals[0]?.aborted).toBe(true);
    await changeValue("new-doc-title", "My blank document");
    await act(async () => finishes[0](json(201, makeImportView({ id: 7 }))));
    await settle();
    expect(router.push).not.toHaveBeenCalled(); // 빈 문서를 쓰는 사람을 미리보기로 끌고 가지 않는다
    expect((findTestId("new-doc-title") as HTMLInputElement).value).toBe("My blank document");
    await clickTestId("new-doc-mode-word");
    expect(hasTestId("import-reading")).toBe(false); // 돌아오면 처음부터 — 읽는 중인 척하지 않는다
    expect(signals).toHaveLength(1);
  });

  it("does not start a second read when Read is pressed twice, and the second press never lands on Stop", async () => {
    const fetchMock = stubApi({ ...BASE_ROUTES, "POST /api/imports": () => new Promise<Response>(() => undefined) });
    await renderUi(<NewDocumentModal onClose={vi.fn()} initialFile={pickFile(new File(["x"], "a.docx"))} />);
    const button = findTestId<HTMLButtonElement>("import-read");
    await act(async () => button.click());
    await act(async () => button.click());
    await settle();
    expect(fetchMock.mock.calls.filter(([, init]) => init?.method === "POST")).toHaveLength(1);
    expect(hasTestId("import-read-stopped")).toBe(false);
    expect(findTestId<HTMLButtonElement>("import-read").disabled).toBe(true); // 읽는 동안 자리를 지키고 꺼져 있다
  });

  it("keeps the changing seconds out of the live announcement", async () => {
    stubApi({ ...BASE_ROUTES, "POST /api/imports": () => new Promise<Response>(() => undefined) });
    await renderUi(<NewDocumentModal onClose={vi.fn()} initialFile={pickFile(new File(["x"], "a.docx"))} />);
    await clickTestId("import-read");
    expect(findTestId("import-reading").getAttribute("role")).toBe("status");
    expect(findTestId("import-reading").textContent).not.toMatch(/\b\d+ s\b/);
    expect(findTestId("import-reading-seconds").closest('[role="status"]')).toBeNull();
  });

  it("starts reading the file's bytes the moment it is chosen and uploads those bytes", async () => {
    const fetchMock = stubApi({ ...BASE_ROUTES, "POST /api/imports": () => json(201, makeImportView({ id: 4 })) });
    await renderUi(<NewDocumentModal onClose={vi.fn()} />);
    await clickTestId("new-doc-mode-word");
    const file = new File(["first read"], "sop.docx");
    const read = vi.spyOn(file, "arrayBuffer");
    await chooseFile(file);
    expect(read).toHaveBeenCalledOnce(); // 올리기를 누르기 전에 이미 읽었다 — 문서 보안은 늦게 읽으면 거절한다
    read.mockRejectedValue(new Error("closed by the protection"));
    await clickTestId("import-read");
    const form = fetchMock.mock.calls.find(([, init]) => init?.method === "POST")?.[1]?.body as FormData;
    expect(await (form.get("file") as File).text()).toBe("first read");
    expect(read).toHaveBeenCalledOnce();
  });

  it("says the file could not be read from the computer, and sends nothing", async () => {
    const fetchMock = stubApi(BASE_ROUTES);
    await renderUi(<NewDocumentModal onClose={vi.fn()} />);
    await clickTestId("new-doc-mode-word");
    const file = new File(["x"], "sop.docx");
    vi.spyOn(file, "arrayBuffer").mockRejectedValue(new Error("locked"));
    await chooseFile(file);
    await clickTestId("import-read");
    expect(readTestId("import-read-error")).toContain("could not be read from your computer");
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
    expect(hasTestId("import-reading")).toBe(false);
  });

  it("says another file is being read when the server is busy, not that no answer came", async () => {
    stubApi({ ...BASE_ROUTES, "POST /api/imports": () => json(503, { detail: { code: "import_busy" } }) });
    await renderUi(<NewDocumentModal onClose={vi.fn()} />);
    await clickTestId("new-doc-mode-word");
    await chooseFile(new File(["x"], "sop.docx"));
    await clickTestId("import-read");
    expect(readTestId("import-read-error")).toContain("Another file is being read");
  });

  it("opens on Word with the file that was dropped on the editor, and says this document stays as it is", async () => {
    stubApi(BASE_ROUTES);
    await renderUi(<NewDocumentModal initialFile={pickFile(new File(["x"], "dropped.docx"))} onClose={vi.fn()} />);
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
