// 새 문서 화면 시험 — 미리 골라 둔 것, 만들면 보일 모습, EQUIS로 채우기와 처음 Rev., 이미 있는 번호, 만들기와 거절, Word 카드에 놓은 파일.
import { act } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { changeSelect, changeValue, clickTestId, findTestId, hasTestId, installDomHarness, json, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";

import { NewDocumentScreen } from "./new-document-screen";

const router = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));

installDomHarness();

beforeEach(() => router.push.mockReset());

const TEMPLATE = {
  kind: "SOP",
  version: 1,
  rules: { sections: { items: [{ key: "purpose", names: { en: "Purpose", ko: "목적" }, required: true, guide: { en: "Say what it defines." } }] } },
  skeleton: { en: "---\ntype: SOP\n---\n\n# Purpose\n\n# Scope\n", ko: "# 목적\n" },
};
const EQUIS = {
  number: "SOP-QA-0044", state: "found", title: "Calibration", department: "QA Team 1", current: { version: "3.0", status: "Effective", approved_on: null, effective_on: null },
  next: { version: "4.0", status: "In Review" }, retired: null, url: null, checked_at: null, next_rev: "4.0",
};
const ROUTES = {
  "GET /api/me": () => json(200, { login_id: "qa.member", name: "", korean_name: "", department: "Production Team 1", is_sysadmin: false, auth_mode: "dev" }),
  "GET /api/doc-kinds": () => json(200, [{ kind: "SOP", version: 1 }, { kind: "WI", version: 1 }]),
  "GET /api/directory/departments": () => json(200, [{ dept_code: "QA1", name: "QA Team 1", name_ko: "품질보증1팀" }, { dept_code: "PR1", name: "Production Team 1", name_ko: "생산1팀" }]),
  "GET /api/templates/SOP": () => json(200, TEMPLATE),
  "GET /api/templates/WI": () => json(200, { kind: "WI", version: 1, rules: {}, skeleton: { en: "# 1 Instruction\n", ko: "" } }),
};

/** 번호를 치고 멈춘 뒤(500 ms) 답까지 */
async function typeNumber(number: string) {
  await changeValue("new-doc-no", number);
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 520));
  });
  await settle();
}

function readBody(fetchMock: ReturnType<typeof stubApi>): unknown {
  const call = fetchMock.mock.calls.find(([input, init]) => init?.method === "POST" && String(input) === "/api/documents");
  return call ? JSON.parse(String(call[1]?.body)) : null;
}

describe("NewDocumentScreen", () => {
  it("has the usual choices made already, and shows the chapters with their guides", async () => {
    stubApi(ROUTES);
    await renderUi(<NewDocumentScreen />);
    expect(["new-doc-kind-SOP", "new-doc-lang-en", "new-doc-mode-blank"].map((id) => findTestId(id).getAttribute("aria-pressed"))).toEqual(["true", "true", "true"]);
    expect(findTestId<HTMLSelectElement>("new-doc-dept").value).toBe("PR1"); // 내 부서
    expect(readTestId("new-doc-preview")).toContain("1PurposeSay what it defines.2Scope");

    await clickTestId("new-doc-kind-WI");
    expect(readTestId("new-doc-preview")).toContain("1InstructionWrite the steps"); // 적힌 번호는 떼고, 안내가 없는 WI는 앱의 안내
  });

  it("fills in what EQUIS knows and starts with the Rev. after the one in use", async () => {
    const fetchMock = stubApi({
      ...ROUTES,
      "GET /api/equis/lookup?number=SOP-QA-0044": () => json(200, EQUIS),
      "GET /api/documents?q=SOP-QA-0044": () => json(200, []),
      "POST /api/documents": () => json(201, { document_id: 3, revision_id: 9 }),
    });
    await renderUi(<NewDocumentScreen />);
    await typeNumber("SOP-QA-0044");
    expect(readTestId("new-doc-equis")).toContain("4.0 In Review is on its way");
    await clickTestId("new-doc-equis-use");
    expect(findTestId<HTMLInputElement>("new-doc-title").value).toBe("Calibration");
    expect(findTestId<HTMLSelectElement>("new-doc-dept").value).toBe("QA1");
    expect(readTestId("new-doc-equis-rev")).toContain("Rev. 4.0");

    await clickTestId("new-doc-submit");
    expect(readBody(fetchMock)).toEqual({ kind: "SOP", lang: "en", title: "Calibration", dept_code: "QA1", doc_no: "SOP-QA-0044", rev: "4.0" });
    expect(router.push).toHaveBeenCalledWith("/documents/3/revisions/9");
  });

  it("forgets the Rev. from EQUIS when the number changes, and points to the document that has the number", async () => {
    const taken = { id: 5, doc_no: "sop-qa-0045", title: "Cleaning", kind: "SOP", dept_code: null, revision: { id: 5, seq: 1, state: "draft", rev: null, authors: [], updated_at: "2026-12-22T12:00:00+09:00" } };
    const fetchMock = stubApi({
      ...ROUTES,
      "GET /api/equis/lookup?number=SOP-QA-0044": () => json(200, EQUIS),
      "GET /api/documents?q=SOP-QA-0044": () => json(200, []),
      "GET /api/equis/lookup?number=SOP-QA-0045": () => json(503, { detail: { code: "equis_not_configured" } }),
      "GET /api/documents?q=SOP-QA-0045": () => json(200, [{ ...taken, id: 4, doc_no: "SOP-QA-00451" }, taken]),
      "POST /api/documents": () => json(201, { document_id: 3, revision_id: 9 }),
    });
    await renderUi(<NewDocumentScreen />);
    await typeNumber("SOP-QA-0044");
    await clickTestId("new-doc-equis-use");
    await typeNumber("SOP-QA-0045");
    expect(hasTestId("new-doc-equis")).toBe(false); // 조회가 꺼진 서버 — 말없이 없다
    expect(findTestId("new-doc-taken").querySelector("a")?.getAttribute("href")).toBe("/documents/5");
    await clickTestId("new-doc-submit");
    expect(readBody(fetchMock)).not.toHaveProperty("rev");
  });

  it("asks for a title under the title field, and says why the server refused", async () => {
    const fetchMock = stubApi({ ...ROUTES, "POST /api/documents": () => json(422, { detail: { code: "kind_unknown", kind: "SOP" } }) });
    await renderUi(<NewDocumentScreen />);
    await clickTestId("new-doc-submit");
    expect(readTestId("new-doc-field-error")).toContain("Enter a title");
    expect(readBody(fetchMock)).toBeNull();

    await changeValue("new-doc-title", "Weighing");
    await changeSelect("new-doc-dept", "");
    await clickTestId("new-doc-submit");
    expect(readBody(fetchMock)).toEqual({ kind: "SOP", lang: "en", title: "Weighing", dept_code: null });
    expect(hasTestId("new-doc-error")).toBe(true);
    expect(router.push).not.toHaveBeenCalled();
  });

  it("takes a Word file dropped on its card", async () => {
    stubApi(ROUTES);
    await renderUi(<NewDocumentScreen />);
    const event = new Event("drop", { bubbles: true, cancelable: true });
    Object.defineProperty(event, "dataTransfer", { value: { files: [new File(["x"], "old-sop.docx")] } });
    await act(async () => {
      findTestId("new-doc-word-drop").dispatchEvent(event);
    });
    await settle();
    expect(findTestId("new-doc-mode-word").getAttribute("aria-pressed")).toBe("true");
    expect(readTestId("import-file")).toContain("old-sop.docx");
    expect(hasTestId("new-doc-submit")).toBe(false);
  });
});
