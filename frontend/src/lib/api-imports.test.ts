// 들여오기 API 호출 시험 — 길 · 본문 · 거절 꼴이 계약대로 나간다.
import { afterEach, describe, expect, it, vi } from "vitest";

import { json, listCalls, stubApi } from "@/test-utils/dom-harness";
import { makeImportView } from "@/test-utils/import-fixtures";

import { ApiError } from "./api";
import { changeImportLayout, createImportDocument, deleteImport, getImportPreview, putImportIcons, putImportImage, skipImportImage, uploadImport } from "./api-imports";

afterEach(() => vi.unstubAllGlobals());

describe("import API", () => {
  it("uploads the file as multipart under the name file, with no JSON content type", async () => {
    const fetchMock = stubApi({ "POST /api/imports": () => json(201, makeImportView()) });
    const file = new File(["x"], "a.docx");
    await uploadImport(file);
    const init = fetchMock.mock.calls[0][1];
    expect(init?.body).toBeInstanceOf(FormData);
    expect((init?.body as FormData).get("file")).toBeInstanceOf(File);
    expect(new Headers(init?.headers).has("Content-Type")).toBe(false);
  });

  it("sends the layout, icon choices, document body, picture bytes and the give-up on the contract's paths", async () => {
    const fetchMock = stubApi({
      "PUT /api/imports/1/layout": () => json(200, makeImportView()),
      "PUT /api/imports/1/icons": () => json(200, makeImportView()),
      "POST /api/imports/1/document": () => json(201, { document_id: 5, revision_id: 6 }),
      "PUT /api/imports/1/images/a-1": () => json(200, makeImportView()),
      "DELETE /api/imports/1/images/a-1": () => json(200, makeImportView()),
      "DELETE /api/imports/1": () => new Response(null, { status: 204 }),
      "GET /api/imports/1/preview?lang=ko": () => json(200, { html: "<p></p>" }),
    });
    await changeImportLayout(1, "columns");
    await putImportIcons(1, { abc: { action: "link", key: "goggles" } });
    expect(await createImportDocument(1, { kind: "SOP", dept_code: null, created_lang: "ko", layout: "sets_ko_en", head: {} })).toEqual({ document_id: 5, revision_id: 6 });
    const png = new Blob(["png"], { type: "image/png" });
    await putImportImage(1, "a-1", png);
    await skipImportImage(1, "a-1");
    await deleteImport(1);
    await getImportPreview(1, "ko");
    expect(listCalls(fetchMock)).toEqual([
      "PUT /api/imports/1/layout",
      "PUT /api/imports/1/icons",
      "POST /api/imports/1/document",
      "PUT /api/imports/1/images/a-1",
      "DELETE /api/imports/1/images/a-1",
      "DELETE /api/imports/1",
      "GET /api/imports/1/preview?lang=ko",
    ]);
    expect(fetchMock.mock.calls[0][1]?.body).toBe(JSON.stringify({ layout: "columns" }));
    expect(fetchMock.mock.calls[1][1]?.body).toBe(JSON.stringify({ choices: { abc: { action: "link", key: "goggles" } } }));
    const putInit = fetchMock.mock.calls[3][1];
    expect(putInit?.body).toBe(png);
    expect(new Headers(putInit?.headers).get("Content-Type")).toBe("image/png");
  });

  it("turns a refusal into an ApiError with its code and reason", async () => {
    stubApi({ "POST /api/imports": () => json(422, { detail: { code: "import_not_docx", reason: "pdf" } }) });
    const error = await uploadImport(new File(["x"], "a.docx")).catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).code).toBe("import_not_docx");
    expect((error as ApiError).context).toEqual({ reason: "pdf" });
  });
});
