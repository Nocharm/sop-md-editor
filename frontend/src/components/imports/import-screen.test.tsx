// 들여오기 미리보기 화면 시험 — 배치 바꾸기 · 보고 누르기 · 아이콘 네 갈래 · 바꿀 그림(그리개는 가짜) · 만들기 · 답이 끊긴 때 · 버리기 · 수만 복사. 서버는 가짜 API 표다.
import { act, useState } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api";
import type { ImportView } from "@/lib/api-imports";
import { AuthLayer, changeSelect, changeValue, clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, isAskedOnClose, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";
import { makeImportView, PREVIEW_HTML } from "@/test-utils/import-fixtures";

import { ImportScreen } from "./import-screen";

const router = vi.hoisted(() => ({ push: vi.fn() }));
const convert = vi.hoisted(() => vi.fn());
const copy = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useRouter: () => router }));
vi.mock("@/lib/metafile", () => ({ convertImageToPng: convert }));
vi.mock("@/lib/clipboard", () => ({ copyText: copy }));

installDomHarness();

beforeEach(() => {
  router.push.mockReset();
  convert.mockReset();
  copy.mockReset();
  Element.prototype.scrollIntoView = vi.fn();
});

const KINDS = [{ kind: "sop", version: 1 }];
const DEPARTMENTS = [{ dept_code: "QA", name: "Quality Assurance", name_ko: "품질보증" }];
const ICONS = [
  { key: "goggles", name_ko: "보안경", name_en: "Goggles", status: "official", merged_into: null, created_by: "" },
  { key: "gloves", name_ko: "장갑", name_en: "Gloves", status: "official", merged_into: null, created_by: "" },
];

// 서버의 지금 모습 — 시험이 바꾸면 다음 읽기가 그것을 준다
function makeServer(initial: ImportView) {
  const server = { view: initial, previewCalls: [] as string[] };
  const routes = {
    "GET /api/imports/1": () => json(200, server.view),
    "GET /api/imports/1/preview?lang=ko": () => {
      server.previewCalls.push("ko");
      return json(200, { html: PREVIEW_HTML });
    },
    "GET /api/imports/1/preview?lang=en": () => {
      server.previewCalls.push("en");
      return json(200, { html: PREVIEW_HTML });
    },
    "GET /api/doc-kinds": () => json(200, KINDS),
    "GET /api/directory/departments": () => json(200, DEPARTMENTS),
    "GET /api/icons": () => json(200, ICONS),
  };
  return { server, routes };
}

const ICON = (n: number) => ({ sha256: `sha-${n}`, count: n + 1, url: `/api/imports/1/images/icon-${n}`, choice: null, from_alias: false });

describe("ImportScreen — reading", () => {
  it("shows the file, the layout, the checks, the report with must-check first, and the preview", async () => {
    const { routes } = makeServer(makeImportView());
    stubApi(routes);
    await renderUi(<ImportScreen importId={1} />);
    expect(readTestId("import-file-name")).toContain("SECRET-customer-name.docx");
    expect((findTestId("import-layout-select") as HTMLSelectElement).value).toBe("sets_ko_en");
    expect(readTestId("import-layout-origin")).toContain("Guessed automatically");
    expect(readTestId("import-checks-ko")).toContain("Blocking 0 · Warnings 2");
    expect(readTestId("import-checks-en")).toContain("Blocking 1");
    expect(findTestId("import-report-item-0").dataset.code).toBe("text_lost");
    expect(findTestId("import-report-item-1").dataset.code).toBe("symbol_unknown");
    expect(findTestId("import-report-item-2").dataset.level).toBe("note");
    expect(readTestId("import-report-must-count")).toContain("(2)");
    expect(readTestId("import-report-item-0")).toContain("synthetic lost sentence");
    expect(readTestId("import-report-item-2")).toContain("×2"); // 문구에 {count}가 없는 항목은 수를 따로
    expect(readTestId("import-preview")).toContain("First paragraph");
    expect(hasTestId("import-return-note")).toBe(true);
  });

  it("shows the refusal when the import is gone", async () => {
    stubApi({ "GET /api/imports/1": () => json(404, { detail: { code: "import_not_found" } }), "GET /api/doc-kinds": () => json(200, KINDS), "GET /api/directory/departments": () => json(200, []) });
    await renderUi(<ImportScreen importId={1} />);
    expect(readTestId("import-error")).toContain("removed after 7 days");
  });

  it("points to the made document when the import is already used", async () => {
    const { routes } = makeServer(makeImportView({ state: "created", document_id: 5, revision_id: 6 }));
    stubApi(routes);
    await renderUi(<ImportScreen importId={1} />);
    expect(findTestId("import-open-document").getAttribute("href")).toBe("/documents/5/revisions/6");
    expect(hasTestId("import-create")).toBe(false);
  });

  it("tells about a document made from the same file, without blocking", async () => {
    const same = [{ document_id: 9, doc_no: "SOP-QA-0001", title: "Older", created_at: "2026-12-01T01:00:00+09:00" }];
    const { routes } = makeServer(makeImportView({ same_file: same }));
    stubApi(routes);
    await renderUi(<ImportScreen importId={1} />);
    expect(readTestId("import-same")).toContain("imported before");
    expect(findTestId("import-same-9").getAttribute("href")).toBe("/documents/9");
    expect((findTestId("import-create") as HTMLButtonElement).disabled).toBe(false);
  });
});

describe("ImportScreen — layout and language tabs", () => {
  it("reads again with the chosen layout and shows what the server answered", async () => {
    const { server, routes } = makeServer(makeImportView());
    const fetchMock = stubApi({
      ...routes,
      "PUT /api/imports/1/layout": () => {
        server.view = makeImportView({ layout: "ko_only", is_layout_pinned: true, langs: ["ko"] });
        return json(200, server.view);
      },
    });
    await renderUi(<ImportScreen importId={1} />);
    await changeSelect("import-layout-select", "ko_only");
    const put = fetchMock.mock.calls.find(([input]) => String(input) === "/api/imports/1/layout")?.[1];
    expect(put?.body).toBe(JSON.stringify({ layout: "ko_only" }));
    expect(hasTestId("import-lang-en")).toBe(false);
    expect(readTestId("import-layout-origin")).toContain("Chosen by you");
    expect(readTestId("import-preview")).toContain("First paragraph");
  });

  it("keeps the old layout and says why when the server refuses the new one", async () => {
    const { routes } = makeServer(makeImportView());
    stubApi({ ...routes, "PUT /api/imports/1/layout": () => json(422, { detail: { code: "import_timeout" } }) });
    await renderUi(<ImportScreen importId={1} />);
    await changeSelect("import-layout-select", "columns");
    expect(readTestId("import-action-error")).toContain("took too long");
    expect((findTestId("import-layout-select") as HTMLSelectElement).value).toBe("sets_ko_en");
  });

  it("switches the preview to the other language from the tab", async () => {
    const { server, routes } = makeServer(makeImportView());
    stubApi(routes);
    await renderUi(<ImportScreen importId={1} />);
    expect(findTestId("import-lang-ko").getAttribute("aria-current")).toBe("page");
    await clickTestId("import-lang-en");
    expect(findTestId("import-lang-en").getAttribute("aria-current")).toBe("page");
    expect(server.previewCalls).toEqual(["ko", "en"]);
  });

  it("scrolls the preview to the block of a report item, in the language of that item", async () => {
    const { routes } = makeServer(makeImportView());
    stubApi(routes);
    await renderUi(<ImportScreen importId={1} />);
    await clickTestId("import-report-go-0"); // text_lost, en, line 8
    expect(findTestId("import-lang-en").getAttribute("aria-current")).toBe("page");
    const marked = document.querySelector("[data-import-focus]");
    expect(marked?.getAttribute("data-line")).toBe("8");
    expect(Element.prototype.scrollIntoView).toHaveBeenCalled();
    await clickTestId("import-report-go-1"); // symbol_unknown, ko, line 4
    expect(findTestId("import-lang-ko").getAttribute("aria-current")).toBe("page");
    expect(document.querySelector("[data-import-focus]")?.getAttribute("data-line")).toBe("4");
  });
});

describe("ImportScreen — unknown icons", () => {
  async function renderWithIcons() {
    const { server, routes } = makeServer(makeImportView({ icons: [ICON(0)] }));
    const fetchMock = stubApi({
      ...routes,
      "GET /api/imports/1/images/icon-0": () => new Response(new Blob(["x"], { type: "image/png" }), { status: 200 }),
      "PUT /api/imports/1/icons": (init) => {
        const body = JSON.parse(String(init?.body)) as { choices: Record<string, import("@/lib/api-imports").IconChoice> };
        server.view = { ...server.view, icons: [{ ...ICON(0), choice: body.choices["sha-0"] }] };
        return json(200, server.view);
      },
    });
    await renderUi(<ImportScreen importId={1} />);
    return fetchMock;
  }

  function lastIconBody(fetchMock: ReturnType<typeof stubApi>): unknown {
    const calls = fetchMock.mock.calls.filter(([input, init]) => String(input) === "/api/imports/1/icons" && init?.method === "PUT");
    return JSON.parse(String(calls.at(-1)?.[1]?.body));
  }

  it("shows the picture, how many times it is used, and four ways", async () => {
    await renderWithIcons();
    expect(readTestId("import-icon-0-count")).toContain("Uses: 1");
    for (const action of ["link", "new", "image", "drop"]) expect(hasTestId(`import-icon-0-${action}`)).toBe(true);
    expect((findTestId("import-icon-0-apply") as HTMLButtonElement).disabled).toBe(true); // 잇기에 아이콘을 아직 안 골랐다
  });

  it("links to an existing icon", async () => {
    const fetchMock = await renderWithIcons();
    await changeSelect("import-icon-0-pick", "goggles");
    await clickTestId("import-icon-0-apply");
    expect(lastIconBody(fetchMock)).toEqual({ choices: { "sha-0": { action: "link", key: "goggles" } } });
    expect(hasTestId("import-icon-0-saved")).toBe(true);
  });

  it("makes a new temporary icon with a key", async () => {
    const fetchMock = await renderWithIcons();
    await clickTestId("import-icon-0-new");
    expect((findTestId("import-icon-0-apply") as HTMLButtonElement).disabled).toBe(true);
    await changeValue("import-icon-0-key", "lab-coat");
    await clickTestId("import-icon-0-apply");
    expect(lastIconBody(fetchMock)).toEqual({ choices: { "sha-0": { action: "new", key: "lab-coat" } } });
  });

  it("keeps it as a normal picture", async () => {
    const fetchMock = await renderWithIcons();
    await clickTestId("import-icon-0-image");
    await clickTestId("import-icon-0-apply");
    expect(lastIconBody(fetchMock)).toEqual({ choices: { "sha-0": { action: "image" } } });
  });

  it("leaves it out", async () => {
    const fetchMock = await renderWithIcons();
    await clickTestId("import-icon-0-drop");
    await clickTestId("import-icon-0-apply");
    expect(lastIconBody(fetchMock)).toEqual({ choices: { "sha-0": { action: "drop" } } });
  });

  it("reads the preview again after a choice, since the picture may become an icon", async () => {
    const { server, routes } = makeServer(makeImportView({ icons: [ICON(0)] }));
    stubApi({
      ...routes,
      "GET /api/imports/1/images/icon-0": () => new Response(new Blob(["x"], { type: "image/png" })),
      "PUT /api/imports/1/icons": () => {
        server.view = { ...server.view, icons: [{ ...ICON(0), choice: { action: "image" } }] };
        return json(200, server.view);
      },
    });
    await renderUi(<ImportScreen importId={1} />);
    await clickTestId("import-icon-0-image");
    await clickTestId("import-icon-0-apply");
    expect(server.previewCalls).toEqual(["ko", "ko"]);
  });

  it("shows the server's reason under that icon when the key is taken", async () => {
    const { routes } = makeServer(makeImportView({ icons: [ICON(0)] }));
    stubApi({
      ...routes,
      "GET /api/imports/1/images/icon-0": () => new Response(new Blob(["x"], { type: "image/png" })),
      "PUT /api/imports/1/icons": () => json(409, { detail: { code: "icon_exists" } }),
    });
    await renderUi(<ImportScreen importId={1} />);
    await clickTestId("import-icon-0-new");
    await changeValue("import-icon-0-key", "goggles");
    await clickTestId("import-icon-0-apply");
    expect(readTestId("import-icon-0-error")).toContain("already exists");
  });
});

describe("ImportScreen — pictures the browser converts", () => {
  const EMF = { asset_id: "a-emf", kind: "emf" as const, needs_png: true, width_mm: 30, url: "/api/imports/1/images/a-emf" };
  const WMF = { asset_id: "a-wmf", kind: "wmf" as const, needs_png: true, width_mm: 0, url: "/api/imports/1/images/a-wmf" };

  function imageRoutes(server: { view: ImportView }) {
    return {
      "GET /api/imports/1/images/a-emf": () => new Response(new Uint8Array([1, 2, 3])),
      "GET /api/imports/1/images/a-wmf": () => new Response(new Uint8Array([4, 5, 6])),
      "PUT /api/imports/1/images/a-emf": () => {
        server.view = { ...server.view, images: server.view.images.filter((image) => image.asset_id !== "a-emf"), images_pending: server.view.images_pending - 1 };
        return json(200, server.view);
      },
      "PUT /api/imports/1/images/a-wmf": () => {
        server.view = { ...server.view, images: [], images_pending: 0 };
        return json(200, server.view);
      },
    };
  }

  it("converts each picture in turn, uploads the PNG, and opens Create when none is left", async () => {
    const { server, routes } = makeServer(makeImportView({ images: [EMF, WMF], images_pending: 2 }));
    const fetchMock = stubApi({ ...routes, ...imageRoutes(server) });
    convert.mockResolvedValue({ png: new Blob(["png"], { type: "image/png" }) });
    await renderUi(<ImportScreen importId={1} />);
    await settle();
    await settle();
    expect(convert.mock.calls.map(([, kind]) => kind)).toEqual(["emf", "wmf"]);
    const puts = listCalls(fetchMock).filter((call) => call.startsWith("PUT /api/imports/1/images"));
    expect(puts).toEqual(["PUT /api/imports/1/images/a-emf", "PUT /api/imports/1/images/a-wmf"]);
    expect(hasTestId("import-images")).toBe(false);
    expect((findTestId("import-create") as HTMLButtonElement).disabled).toBe(false);
  });

  it("blocks Create while pictures are pending", async () => {
    const { server, routes } = makeServer(makeImportView({ images: [EMF], images_pending: 1 }));
    stubApi({ ...routes, ...imageRoutes(server) });
    convert.mockReturnValue(new Promise(() => undefined)); // 끝나지 않는 바꾸기
    await renderUi(<ImportScreen importId={1} />);
    expect((findTestId("import-create") as HTMLButtonElement).disabled).toBe(true);
    expect(readTestId("import-create-waiting")).toContain("Pictures must be converted or left out first");
    expect(findTestId("import-image-0").dataset.status).toBe("converting");
  });

  it("says what goes in the place of a picture it cannot convert, and lets the person continue without it", async () => {
    const { server, routes } = makeServer(makeImportView({ images: [EMF], images_pending: 1 }));
    stubApi({
      ...routes,
      ...imageRoutes(server),
      "DELETE /api/imports/1/images/a-emf": () => {
        server.view = { ...server.view, images: [], images_pending: 0 };
        return json(200, server.view);
      },
    });
    convert.mockResolvedValue({ failure: "failed" });
    await renderUi(<ImportScreen importId={1} />);
    expect(findTestId("import-image-0").dataset.status).toBe("failed");
    expect(readTestId("import-image-0")).toContain("Insert the picture here");
    expect((findTestId("import-create") as HTMLButtonElement).disabled).toBe(true);
    await clickTestId("import-image-0-skip");
    expect(hasTestId("import-images")).toBe(false);
    expect((findTestId("import-create") as HTMLButtonElement).disabled).toBe(false);
  });

  it("tries a failed picture again when asked", async () => {
    const { server, routes } = makeServer(makeImportView({ images: [EMF], images_pending: 1 }));
    stubApi({ ...routes, ...imageRoutes(server) });
    convert.mockResolvedValueOnce({ failure: "failed" }).mockResolvedValue({ png: new Blob(["png"], { type: "image/png" }) });
    await renderUi(<ImportScreen importId={1} />);
    expect(findTestId("import-image-0").dataset.status).toBe("failed");
    await clickTestId("import-image-0-retry");
    await settle();
    expect(convert).toHaveBeenCalledTimes(2);
    expect(hasTestId("import-images")).toBe(false);
  });

  it("treats a refused upload as a failed picture too", async () => {
    const { server, routes } = makeServer(makeImportView({ images: [EMF], images_pending: 1 }));
    stubApi({ ...routes, ...imageRoutes(server), "PUT /api/imports/1/images/a-emf": () => json(422, { detail: { code: "image_invalid" } }) });
    convert.mockResolvedValue({ png: new Blob(["png"], { type: "image/png" }) });
    await renderUi(<ImportScreen importId={1} />);
    expect(findTestId("import-image-0").dataset.status).toBe("upload_failed");
  });
});

describe("ImportScreen — create and discard", () => {
  function fill(view: ImportView) {
    const { server, routes } = makeServer(view);
    return { server, routes };
  }

  it("asks for a type first, then sends the head values of every language and opens the new revision", async () => {
    const { routes } = fill(makeImportView({ head: { ko: { ...makeImportView().head.ko!, type: { value: "", origin: "" } }, en: { ...makeImportView().head.en!, type: { value: "", origin: "" } } } }));
    const fetchMock = stubApi({ ...routes, "POST /api/imports/1/document": () => json(201, { document_id: 5, revision_id: 6 }) });
    await renderUi(<ImportScreen importId={1} />);
    await clickTestId("import-create");
    expect(readTestId("import-meta-error")).toContain("Document type required");
    await changeSelect("import-meta-kind", "sop");
    await changeValue("import-meta-ko-title", "고친 제목");
    await changeSelect("import-meta-dept-code", "QA");
    await clickTestId("import-meta-created-lang-en");
    await clickTestId("import-create");
    const body = JSON.parse(String(fetchMock.mock.calls.find(([input]) => String(input) === "/api/imports/1/document")?.[1]?.body));
    expect(body.kind).toBe("sop");
    expect(body.dept_code).toBe("QA");
    expect(body.created_lang).toBe("en");
    expect(body.head.ko).toEqual({ doc_no: "SOP-QA-0001", title: "고친 제목", rev: "3", dept: "Quality Assurance" });
    expect(Object.keys(body.head).sort()).toEqual(["en", "ko"]);
    expect(router.push).toHaveBeenCalledWith("/documents/5/revisions/6");
  });

  it("does not make a second document with the number, and says where the first one is", async () => {
    const owner = { id: 9, doc_no: "SOP-QA-0001", title: "Older", kind: "SOP", dept_code: null, revision: { id: 9, seq: 1, state: "published", rev: "2", authors: [], updated_at: "2026-12-01T01:00:00+09:00" } };
    const { routes } = fill(makeImportView());
    stubApi({ ...routes, "GET /api/documents/by-number?doc_no=SOP-QA-0001": () => json(200, owner), "GET /api/documents/by-number?doc_no=SOP-QA-0002": () => json(200, null) });
    await renderUi(<ImportScreen importId={1} />);
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 320));
    });
    await settle();
    expect(readTestId("number-taken")).toContain("OlderPublished");
    expect((findTestId("import-create") as HTMLButtonElement).disabled).toBe(true);

    await changeValue("import-meta-ko-doc_no", "SOP-QA-0002");
    expect(hasTestId("number-taken")).toBe(false);
    expect((findTestId("import-create") as HTMLButtonElement).disabled).toBe(false);
  });

  it("guesses the type from what was read and shows where each value was read from", async () => {
    const { routes } = fill(makeImportView());
    stubApi(routes);
    await renderUi(<ImportScreen importId={1} />);
    expect((findTestId("import-meta-kind") as HTMLSelectElement).value).toBe("sop");
    expect((findTestId("import-meta-dept-code") as HTMLSelectElement).value).toBe("QA");
    expect(readTestId("import-meta-ko-doc_no-origin")).toContain("cover table");
    expect(readTestId("import-meta-ko-rev-origin")).toContain("page header");
  });

  it("shows a refusal of the server and stays on the page", async () => {
    const { routes } = fill(makeImportView({ images_pending: 0 }));
    stubApi({ ...routes, "POST /api/imports/1/document": () => json(409, { detail: { code: "import_images_pending", count: 2 } }) });
    await renderUi(<ImportScreen importId={1} />);
    await clickTestId("import-create");
    expect(readTestId("import-action-error")).toContain("Pictures still being converted: 2");
    expect(router.push).not.toHaveBeenCalled();
    expect((findTestId("import-create") as HTMLButtonElement).disabled).toBe(false);
  });

  it("opens the made document when the answer was lost but the import now says it is created", async () => {
    const { server, routes } = fill(makeImportView());
    stubApi({
      ...routes,
      "POST /api/imports/1/document": () => {
        server.view = makeImportView({ state: "created", document_id: 5, revision_id: 6 });
        throw new ApiError(0, null, {}, "network"); // 답이 오다 끊김
      },
    });
    await renderUi(<ImportScreen importId={1} />);
    await clickTestId("import-create");
    expect(router.push).toHaveBeenCalledWith("/documents/5/revisions/6");
  });

  it("says no answer came, and re-reads, when the document may or may not exist", async () => {
    const { routes } = fill(makeImportView());
    stubApi({ ...routes, "POST /api/imports/1/document": () => json(502, { detail: "bad gateway" }) });
    await renderUi(<ImportScreen importId={1} />);
    await clickTestId("import-create");
    expect(readTestId("import-answer-lost")).toContain("No answer from the server");
    expect(router.push).not.toHaveBeenCalled();
    expect((findTestId("import-create") as HTMLButtonElement).disabled).toBe(false);
  });

  it("asks twice before discarding, then removes the import and returns to the list", async () => {
    const { routes } = fill(makeImportView());
    const fetchMock = stubApi({ ...routes, "DELETE /api/imports/1": () => new Response(null, { status: 204 }) });
    await renderUi(<ImportScreen importId={1} />);
    await clickTestId("import-discard");
    expect(listCalls(fetchMock)).not.toContain("DELETE /api/imports/1");
    await clickTestId("import-discard-keep");
    expect(hasTestId("import-discard")).toBe(true);
    await clickTestId("import-discard");
    await clickTestId("import-discard-confirm");
    expect(listCalls(fetchMock)).toContain("DELETE /api/imports/1");
    expect(router.push).toHaveBeenCalledWith("/");
  });
});

describe("ImportScreen — copy counts only", () => {
  it("copies numbers only: no file name, no document text, no block id", async () => {
    const { routes } = makeServer(makeImportView());
    stubApi(routes);
    copy.mockResolvedValue(true);
    await renderUi(<ImportScreen importId={1} />);
    await clickTestId("import-copy-counts");
    expect(readTestId("import-copy-done")).toContain("Copied");
    const text = String(copy.mock.calls[0][0]);
    expect(text).toContain("layout: sets_ko_en");
    expect(text).toContain("counts.table.band: 2");
    expect(text).toContain("report.must.text_lost: items=1 count=1");
    for (const secret of ["SECRET-customer-name", ".docx", "synthetic lost sentence", "b-0001", "합성 절차서", "Synthetic procedure"]) {
      expect(text, secret).not.toContain(secret);
    }
  });

  it("shows the text to select when copying is not possible", async () => {
    const { routes } = makeServer(makeImportView());
    stubApi(routes);
    copy.mockResolvedValue(false);
    await renderUi(<ImportScreen importId={1} />);
    await clickTestId("import-copy-counts");
    expect(hasTestId("import-copy-failed")).toBe(true);
    expect((findTestId("import-copy-text") as HTMLTextAreaElement).value).toContain("layout: sets_ko_en");
  });
});


describe("ImportScreen — icons chosen but not applied", () => {
  function iconRoutes(server: { view: ImportView }, onPut: (body: unknown) => Response) {
    return {
      "GET /api/imports/1/images/icon-0": () => new Response(new Blob(["x"], { type: "image/png" })),
      "PUT /api/imports/1/icons": (init: RequestInit | undefined) => onPut(JSON.parse(String(init?.body))),
      "POST /api/imports/1/document": () => json(201, { document_id: 5, revision_id: 6 }),
      "GET /api/icons": () => json(200, ICONS),
    };
  }

  it("sends a chosen icon before it makes the document, so the choice is not lost", async () => {
    const { server, routes } = makeServer(makeImportView({ icons: [ICON(0)] }));
    const fetchMock = stubApi({ ...routes, ...iconRoutes(server, () => json(200, { ...server.view, icons: [{ ...ICON(0), choice: { action: "drop" } }] })) });
    await renderUi(<ImportScreen importId={1} />);
    await clickTestId("import-icon-0-drop"); // 적용을 누르지 않았다
    await clickTestId("import-create");
    const calls = listCalls(fetchMock);
    expect(calls.indexOf("PUT /api/imports/1/icons")).toBeGreaterThan(-1);
    expect(calls.indexOf("PUT /api/imports/1/icons")).toBeLessThan(calls.indexOf("POST /api/imports/1/document"));
    expect(router.push).toHaveBeenCalledWith("/documents/5/revisions/6");
  });

  it("does not make the document when the choice is refused, and says why under that icon", async () => {
    const { server, routes } = makeServer(makeImportView({ icons: [ICON(0)] }));
    const fetchMock = stubApi({ ...routes, ...iconRoutes(server, () => json(409, { detail: { code: "icon_exists" } })) });
    await renderUi(<ImportScreen importId={1} />);
    await clickTestId("import-icon-0-new");
    await changeValue("import-icon-0-key", "goggles");
    await clickTestId("import-create");
    expect(listCalls(fetchMock)).not.toContain("POST /api/imports/1/document");
    expect(readTestId("import-icon-0-error")).toContain("already exists");
    expect(router.push).not.toHaveBeenCalled();
  });

  it("keeps the choice when the person leaves and comes back", async () => {
    const { routes } = makeServer(makeImportView({ icons: [ICON(0)] }));
    stubApi({ ...routes, "GET /api/imports/1/images/icon-0": () => new Response(new Blob(["x"], { type: "image/png" })) });
    function Host() {
      const [isShown, setIsShown] = useState(true);
      return (
        <>
          <button data-testid="away" onClick={() => setIsShown((shown) => !shown)} />
          {isShown ? <ImportScreen importId={1} /> : null}
        </>
      );
    }
    await renderUi(<Host />);
    await clickTestId("import-icon-0-image");
    await clickTestId("away");
    await clickTestId("away");
    expect((findTestId("import-icon-0-image") as HTMLInputElement).checked).toBe(true);
  });

  it("shows an icon linked before below the unknown ones, with its pair of pictures, and does not block Create", async () => {
    const linked = { ...ICON(1), choice: { action: "link" as const, key: "goggles" }, from_alias: true };
    const { routes } = makeServer(makeImportView({ icons: [ICON(0), linked] }));
    stubApi({
      ...routes,
      "GET /api/imports/1/images/icon-0": () => new Response(new Blob(["x"], { type: "image/png" })),
      "GET /api/imports/1/images/icon-1": () => new Response(new Blob(["x"], { type: "image/png" })),
      "GET /api/icons/goggles/image": () => new Response(new Blob(["x"], { type: "image/png" })),
    });
    await renderUi(<ImportScreen importId={1} />);
    expect(readTestId("import-icons")).toContain("Unregistered icons (1)");
    expect(findTestId("import-icons-linked").textContent).toContain("Icons linked before (1)");
    const order = findTestId("import-icons").compareDocumentPosition(findTestId("import-icons-linked"));
    expect(order & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(readTestId("import-icon-1-alias-note")).toContain("check the picture");
    expect(readTestId("import-icon-1-linked-key")).toBe("goggles");
    expect((findTestId("import-icon-1-link") as HTMLInputElement).checked).toBe(true);
    expect((findTestId("import-create") as HTMLButtonElement).disabled).toBe(false);
  });
});

describe("ImportScreen — what the person typed", () => {
  it("stays when the person leaves and comes back, and the browser asks before the window is closed", async () => {
    const { routes } = makeServer(makeImportView());
    stubApi(routes);
    function Host() {
      const [isShown, setIsShown] = useState(true);
      return (
        <AuthLayer>
          <button data-testid="away" onClick={() => setIsShown((shown) => !shown)} />
          {isShown ? <ImportScreen importId={1} /> : null}
        </AuthLayer>
      );
    }
    await renderUi(<Host />);
    expect(isAskedOnClose()).toBe(false);
    await changeValue("import-meta-ko-title", "친 제목");
    expect(isAskedOnClose()).toBe(true);
    await clickTestId("away");
    await clickTestId("away");
    expect((findTestId("import-meta-ko-title") as HTMLInputElement).value).toBe("친 제목");
  });

  it("is kept in this tab and removed again once the document is made", async () => {
    const { routes } = makeServer(makeImportView());
    stubApi({ ...routes, "POST /api/imports/1/document": () => json(201, { document_id: 5, revision_id: 6 }) });
    await renderUi(<ImportScreen importId={1} />);
    await changeValue("import-meta-ko-title", "친 제목");
    expect(Object.keys(window.sessionStorage).some((key) => key.startsWith("smde.importDraft."))).toBe(true);
    await clickTestId("import-create");
    expect(Object.keys(window.sessionStorage).some((key) => key.startsWith("smde.importDraft."))).toBe(false);
  });

  it("changes the number and Rev. of both languages together, until the person unlinks them", async () => {
    const { routes } = makeServer(makeImportView());
    stubApi(routes);
    await renderUi(<ImportScreen importId={1} />);
    expect((findTestId("import-meta-linked") as HTMLInputElement).checked).toBe(true);
    await changeValue("import-meta-ko-rev", "5");
    expect((findTestId("import-meta-en-rev") as HTMLInputElement).value).toBe("5");
    await changeValue("import-meta-en-doc_no", "SOP-QA-0002");
    expect((findTestId("import-meta-ko-doc_no") as HTMLInputElement).value).toBe("SOP-QA-0002");
    await changeValue("import-meta-ko-title", "다른 제목");
    expect((findTestId("import-meta-en-title") as HTMLInputElement).value).toBe("Synthetic procedure"); // 제목은 언어마다
    await clickTestId("import-meta-linked");
    await changeValue("import-meta-ko-rev", "6");
    expect((findTestId("import-meta-en-rev") as HTMLInputElement).value).toBe("5");
  });
});

describe("ImportScreen — smaller things", () => {
  it("shows why Create is off when the types or departments could not be read", async () => {
    const { routes } = makeServer(makeImportView());
    stubApi({ ...routes, "GET /api/doc-kinds": () => json(500, {}), "GET /api/directory/departments": () => json(500, {}) });
    await renderUi(<ImportScreen importId={1} />);
    expect(readTestId("import-meta-list-error")).toContain("Types or departments not loaded");
    expect((findTestId("import-create") as HTMLButtonElement).disabled).toBe(true);
  });

  it("sends the layout the person saw, and reads again when another tab changed it", async () => {
    const { server, routes } = makeServer(makeImportView());
    const fetchMock = stubApi({ ...routes, "POST /api/imports/1/document": () => json(409, { detail: { code: "import_changed" } }) });
    await renderUi(<ImportScreen importId={1} />);
    server.view = makeImportView({ layout: "columns", is_layout_pinned: true });
    await clickTestId("import-create");
    const body = JSON.parse(String(fetchMock.mock.calls.find(([input]) => String(input).endsWith("/document"))?.[1]?.body));
    expect(body.layout).toBe("sets_ko_en");
    expect(readTestId("import-action-error")).toBeTruthy();
    expect((findTestId("import-layout-select") as HTMLSelectElement).value).toBe("columns");
  });

  it("clears the mark of an old report line when the layout changes", async () => {
    const { server, routes } = makeServer(makeImportView());
    stubApi({ ...routes, "PUT /api/imports/1/layout": () => ((server.view = makeImportView({ layout: "columns", is_layout_pinned: true })), json(200, server.view)) });
    await renderUi(<ImportScreen importId={1} />);
    await clickTestId("import-report-go-0");
    expect(document.querySelector("[data-import-focus]")).not.toBeNull();
    await changeSelect("import-layout-select", "columns");
    expect(document.querySelector("[data-import-focus]")).toBeNull();
  });

  it("reads again when the answer to Discard is lost", async () => {
    const { routes } = makeServer(makeImportView());
    const fetchMock = stubApi({ ...routes, "DELETE /api/imports/1": () => json(502, { detail: "bad gateway" }) });
    await renderUi(<ImportScreen importId={1} />);
    await clickTestId("import-discard");
    await clickTestId("import-discard-confirm");
    expect(readTestId("import-answer-lost")).toContain("No answer from the server");
    expect(listCalls(fetchMock).filter((call) => call === "GET /api/imports/1").length).toBeGreaterThan(1);
    expect(router.push).not.toHaveBeenCalled();
  });

  it("converts the picture of a linked icon too, even though Create is not blocked by it", async () => {
    const EMF = { asset_id: "a-emf", kind: "emf" as const, needs_png: true, width_mm: 3, url: "/api/imports/1/images/a-emf" };
    const { server, routes } = makeServer(makeImportView({ images: [EMF], images_pending: 0 }));
    stubApi({
      ...routes,
      "GET /api/imports/1/images/a-emf": () => new Response(new Uint8Array([1])),
      "PUT /api/imports/1/images/a-emf": () => ((server.view = makeImportView({ images: [] })), json(200, server.view)),
    });
    convert.mockResolvedValue({ png: new Blob(["png"], { type: "image/png" }) });
    await renderUi(<ImportScreen importId={1} />);
    await settle();
    expect(convert).toHaveBeenCalledOnce();
    expect((findTestId("import-create") as HTMLButtonElement).disabled).toBe(false);
  });

  it("lets the person give a picture up while it waits for its turn", async () => {
    const A = { asset_id: "a-1", kind: "emf" as const, needs_png: true, width_mm: 3, url: "/x" };
    const B = { asset_id: "a-2", kind: "emf" as const, needs_png: true, width_mm: 3, url: "/y" };
    const { server, routes } = makeServer(makeImportView({ images: [A, B], images_pending: 2 }));
    const fetchMock = stubApi({
      ...routes,
      "GET /api/imports/1/images/a-1": () => new Response(new Uint8Array([1])),
      "DELETE /api/imports/1/images/a-2": () => ((server.view = { ...server.view, images: [A], images_pending: 1 }), json(200, server.view)),
    });
    convert.mockReturnValue(new Promise(() => undefined));
    await renderUi(<ImportScreen importId={1} />);
    expect(findTestId("import-image-1").dataset.status).toBe("queued");
    await clickTestId("import-image-1-skip");
    expect(listCalls(fetchMock)).toContain("DELETE /api/imports/1/images/a-2");
  });
});

describe("ImportScreen — one picture that cannot be converted does not break the others", () => {
  const EMF = (n: number) => ({ asset_id: `a-${n}`, kind: "emf" as const, needs_png: true, width_mm: 30, url: `/api/imports/1/images/a-${n}` });
  const HTML = '<p data-line="0"><img class="md-img" data-asset-id="a-1" alt="1"><img class="md-img" data-asset-id="a-2" alt="2"><img class="md-img" data-asset-id="a-3" alt="3"></p>';

  function setup(extra: Record<string, () => Response> = {}) {
    const views = makeServer(makeImportView({ images: [EMF(1), EMF(2), EMF(3)], images_pending: 3 }));
    const converted = new Set<string>();
    let urlCount = 0;
    URL.createObjectURL = vi.fn(() => `blob:n/${++urlCount}`);
    URL.revokeObjectURL = vi.fn();
    const bytesOf = (id: string) => () => new Response(converted.has(id) ? "new" : "old", { status: 200, headers: { "Content-Type": "image/png" } });
    const done = (id: string) => () => {
      converted.add(id);
      views.server.view = { ...views.server.view, images: views.server.view.images.filter((image) => image.asset_id !== id), images_pending: views.server.view.images_pending - 1 };
      return json(200, views.server.view);
    };
    const fetchMock = stubApi({
      ...views.routes,
      "GET /api/imports/1/preview?lang=ko": () => ((views.server.previewCalls.push("ko")), json(200, { html: HTML })),
      "GET /api/imports/1/images/a-1": bytesOf("a-1"),
      "GET /api/imports/1/images/a-2": bytesOf("a-2"),
      "GET /api/imports/1/images/a-3": bytesOf("a-3"),
      "PUT /api/imports/1/images/a-1": done("a-1"),
      "PUT /api/imports/1/images/a-2": done("a-2"),
      "PUT /api/imports/1/images/a-3": done("a-3"),
      ...extra,
    });
    return { ...views, fetchMock, converted };
  }
  const sources = () => [...document.querySelectorAll<HTMLImageElement>('[data-testid="import-preview"] img')].map((img) => img.getAttribute("src"));

  it("shows the two converted pictures with their new bytes while the third stays as it was", async () => {
    const { server, fetchMock } = setup();
    convert.mockImplementation(async () => (convert.mock.calls.length === 3 ? { failure: "failed" } : { png: new Blob(["png"], { type: "image/png" }) }));
    await renderUi(<ImportScreen importId={1} />);
    await settle();
    await settle();
    expect(findTestId("import-image-0").dataset.status).toBe("failed"); // a-3
    const shown = sources();
    expect(shown).toHaveLength(3);
    expect(shown.every((src) => src !== null)).toBe(true);
    // 바꾼 둘은 바꾼 뒤에 한 번 더 받았고(새 바이트), 못 바꾼 셋째는 처음 받은 것 그대로다
    const gets = (id: string) => listCalls(fetchMock).filter((call) => call === `GET /api/imports/1/images/${id}`).length;
    expect([gets("a-1"), gets("a-2"), gets("a-3")]).toEqual([3, 3, 2]); // 처음 받기 · 바꾸기 앞 일꾼이 읽은 바이트 · 새로 받기(셋째는 새로 받기 없음)
    expect(new Set(shown).size).toBe(3);
    expect(server.previewCalls).toEqual(["ko"]); // 미리보기를 통째로 다시 읽지 않았다
  });

  it("re-reads the preview when a picture is given up, since the server puts a paragraph in its place", async () => {
    const { server } = setup({ "DELETE /api/imports/1/images/a-3": () => json(200, { ...makeImportView({ images: [EMF(1), EMF(2)], images_pending: 2 }) }) });
    convert.mockReturnValue(new Promise(() => undefined));
    await renderUi(<ImportScreen importId={1} />);
    expect(server.previewCalls).toEqual(["ko"]);
    await clickTestId("import-image-2-skip");
    expect(server.previewCalls).toEqual(["ko", "ko"]);
  });

  it("gives the small picture of an unknown icon its new bytes too", async () => {
    const icon = { ...ICON(0), url: "/api/imports/1/images/a-1" };
    const { server } = setup();
    server.view = { ...server.view, icons: [icon] };
    convert.mockResolvedValue({ png: new Blob(["png"], { type: "image/png" }) });
    await renderUi(<ImportScreen importId={1} />);
    await settle();
    await settle();
    const card = findTestId("import-icon-0").querySelector("img");
    expect(card).not.toBeNull();
    expect(Number(card?.getAttribute("src")?.split("/")[1])).toBeGreaterThan(3); // 바꾸기 전 바이트의 주소(처음 받은 것)가 아니다
  });
});
