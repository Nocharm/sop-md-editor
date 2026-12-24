// 새 문서 화면 시험 — 미리 골라 둔 것(설정에서 고른 것이 먼저), 만들면 보일 모습, 눌러서 EQUIS 조회(있음 · 없음 · 답 없음 · 꺼진 서버)와 처음 Rev., 이미 있는 번호, 만들기와 거절, Word 카드에 놓은 파일.
import { act } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { MESSAGES } from "@/lib/i18n-messages";
import { changeSelect, changeValue, clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";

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
  default_guide: { en: "Write here.", ko: "여기에 작성하세요." },
};
const EQUIS = {
  number: "SOP-QA-0044", state: "found", title: "Calibration", department: "QA Team 1", current: { version: "3.0", status: "Effective", approved_on: null, effective_on: null },
  next: { version: "4.0", status: "In Review" }, retired: null, url: null, checked_at: null, next_rev: "4.0",
};
const ROUTES = {
  "GET /api/me": () => json(200, { login_id: "qa.member", name: "", korean_name: "", department: "Production Team 1", is_sysadmin: false, auth_mode: "dev", is_equis_on: true }),
  "GET /api/doc-kinds": () => json(200, [{ kind: "SOP", version: 1 }, { kind: "WI", version: 1 }]),
  "GET /api/directory/departments": () => json(200, [{ dept_code: "QA1", name: "QA Team 1", name_ko: "품질보증1팀" }, { dept_code: "PR1", name: "Production Team 1", name_ko: "생산1팀" }]),
  "GET /api/templates/SOP": () => json(200, TEMPLATE),
  "GET /api/templates/WI": () => json(200, { kind: "WI", version: 1, rules: {}, skeleton: { en: "# 1 Instruction\n", ko: "" }, default_guide: TEMPLATE.default_guide }),
};

const OWNER = { id: 5, doc_no: "SOP-QA-0045", title: "Cleaning", kind: "SOP", dept_code: null, revision: { id: 5, seq: 1, state: "draft", rev: null, authors: [{ lang: "ko", login_id: "qa.member", name: "QA Member" }], updated_at: "2026-12-22T12:00:00+09:00" } };
const isFree = () => json(200, null); // 이 앱에 그 번호의 문서가 없다

/** 번호를 치고 멈춘 뒤(300 ms) 이 앱의 문서를 찾은 답까지 — EQUIS에는 묻지 않는다 */
async function typeNumber(number: string) {
  await changeValue("new-doc-no", number);
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 320));
  });
  await settle();
}

const isEnabled = (testId: string) => !findTestId<HTMLButtonElement>(testId).disabled;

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
    for (const text of ["1PurposeSay what it defines.", "2ScopeWrite here."]) expect(readTestId("new-doc-preview")).toContain(text);
    // 종이에서 짚는 셋 — 머리글 · 번호 · 안내 글
    for (const key of ["head", "numbers", "guide"]) expect(readTestId("new-doc-preview")).toContain(MESSAGES.en[`new-doc.callout.${key}`]);

    await clickTestId("new-doc-kind-WI");
    expect(readTestId("new-doc-preview")).toContain("1InstructionWrite here."); // 적힌 번호는 떼고, 안내를 정하지 않은 장은 서버의 짧은 안내
    expect(readTestId("new-doc-preview")).not.toContain(MESSAGES.en["new-doc.callout.numbers"]); // 장이 하나면 번호를 짚을 틈이 없다
  });

  it("starts with what was picked in the settings, and still lets each be changed", async () => {
    const preferences = { new_doc_kind: "WI", new_doc_lang: "ko", new_doc_dept: "QA1" };
    const fetchMock = stubApi({
      ...ROUTES,
      "GET /api/me": () => json(200, { login_id: "qa.member", name: "", korean_name: "", department: "Production Team 1", is_sysadmin: false, auth_mode: "dev", is_equis_on: true, preferences }),
      "POST /api/documents": () => json(201, { document_id: 3, revision_id: 9 }),
    });
    await renderUi(<NewDocumentScreen />);
    expect(["new-doc-kind-WI", "new-doc-lang-ko"].map((id) => findTestId(id).getAttribute("aria-pressed"))).toEqual(["true", "true"]);
    expect(findTestId<HTMLSelectElement>("new-doc-dept").value).toBe("QA1");
    await clickTestId("new-doc-kind-SOP");
    await changeSelect("new-doc-dept", "");
    await changeValue("new-doc-title", "Weighing");
    await clickTestId("new-doc-submit");
    expect(readBody(fetchMock)).toEqual({ kind: "SOP", lang: "ko", title: "Weighing", dept_code: null });
  });

  it("asks EQUIS only when told to, fills in what it knows and starts with the Rev. after the one in use", async () => {
    const fetchMock = stubApi({
      ...ROUTES,
      "GET /api/documents/by-number?doc_no=SOP-QA-0044": isFree,
      "GET /api/equis/lookup?number=SOP-QA-0044&fresh=true": () => json(200, EQUIS),
      "POST /api/documents": () => json(201, { document_id: 3, revision_id: 9 }),
    });
    await renderUi(<NewDocumentScreen />);
    expect(isEnabled("new-doc-look-up")).toBe(false); // 물을 번호가 없다
    await typeNumber("SOP-QA-0044");
    expect(listCalls(fetchMock).filter((call) => call.includes("/api/equis"))).toEqual([]);

    await clickTestId("new-doc-look-up");
    expect(readTestId("new-doc-equis")).toContain("4.0 In Review in progress");
    expect(findTestId<HTMLInputElement>("new-doc-title").value).toBe(""); // 채우기를 눌러야 들어간다
    await clickTestId("new-doc-equis-use");
    expect(findTestId<HTMLInputElement>("new-doc-title").value).toBe("Calibration");
    expect(findTestId<HTMLSelectElement>("new-doc-dept").value).toBe("QA1");
    expect(readTestId("new-doc-equis-rev")).toContain("Rev. 4.0");

    await clickTestId("new-doc-submit");
    expect(readBody(fetchMock)).toEqual({ kind: "SOP", lang: "en", title: "Calibration", dept_code: "QA1", doc_no: "SOP-QA-0044", rev: "4.0" });
    expect(router.push).toHaveBeenCalledWith("/documents/3/revisions/9");
  });

  it("marks a number EQUIS does not have, and starts that document as Rev. 1.0", async () => {
    const none = { ...EQUIS, number: "SOP-QA-0061", state: "not_found", title: "", department: "", current: null, next: null, next_rev: "1.0" };
    const fetchMock = stubApi({
      ...ROUTES,
      "GET /api/documents/by-number?doc_no=SOP-QA-0061": isFree,
      "GET /api/equis/lookup?number=SOP-QA-0061&fresh=true": () => json(200, none),
      "POST /api/documents": () => json(201, { document_id: 3, revision_id: 9 }),
    });
    await renderUi(<NewDocumentScreen />);
    await typeNumber("SOP-QA-0061");
    await clickTestId("new-doc-look-up");
    expect(readTestId("new-doc-equis-none")).toContain("Not registered in EQUIS");
    await changeValue("new-doc-title", "Weighing");
    await clickTestId("new-doc-submit");
    expect(readBody(fetchMock)).toMatchObject({ doc_no: "SOP-QA-0061", rev: "1.0" });
  });

  it("refuses a number this app already has, and forgets what EQUIS said when the number changes", async () => {
    const fetchMock = stubApi({
      ...ROUTES,
      "GET /api/documents/by-number?doc_no=SOP-QA-0044": isFree,
      "GET /api/documents/by-number?doc_no=SOP-QA-0045": () => json(200, OWNER),
      "GET /api/documents/by-number?doc_no=SOP-QA-0046": isFree,
      "GET /api/equis/lookup?number=SOP-QA-0044&fresh=true": () => json(200, EQUIS),
      "POST /api/documents": () => json(201, { document_id: 3, revision_id: 9 }),
    });
    await renderUi(<NewDocumentScreen />);
    await typeNumber("SOP-QA-0044");
    await clickTestId("new-doc-look-up");
    await clickTestId("new-doc-equis-use");

    await typeNumber("SOP-QA-0045");
    expect(hasTestId("new-doc-equis")).toBe(false);
    expect(readTestId("number-taken")).toContain("CleaningDraft");
    expect(findTestId("number-taken-open").getAttribute("href")).toBe("/documents/5");
    expect(isEnabled("new-doc-submit")).toBe(false);

    await typeNumber("SOP-QA-0046");
    await clickTestId("new-doc-submit");
    expect(readBody(fetchMock)).not.toHaveProperty("rev"); // 앞 번호에서 온 Rev.가 따라오지 않는다
  });

  it("says so when EQUIS does not answer, and still lets the document be made", async () => {
    stubApi({ ...ROUTES, "GET /api/documents/by-number?doc_no=SOP-QA-0044": isFree, "GET /api/equis/lookup?number=SOP-QA-0044&fresh=true": () => json(200, { ...EQUIS, state: "unavailable" }) });
    await renderUi(<NewDocumentScreen />);
    await typeNumber("SOP-QA-0044");
    await clickTestId("new-doc-look-up");
    expect(readTestId("new-doc-equis-failed")).toContain("No answer from EQUIS");
    expect(isEnabled("new-doc-submit")).toBe(true); // 조회는 있으면 좋은 것이다
  });

  it("shows no look-up button on a server without EQUIS", async () => {
    stubApi({ ...ROUTES, "GET /api/me": () => json(200, { login_id: "qa.member", name: "", korean_name: "", department: "", is_sysadmin: false, auth_mode: "dev", is_equis_on: false }) });
    await renderUi(<NewDocumentScreen />);
    expect(hasTestId("new-doc-look-up")).toBe(false);
  });

  it("asks for a title under the title field, and says why the server refused", async () => {
    const fetchMock = stubApi({ ...ROUTES, "POST /api/documents": () => json(422, { detail: { code: "kind_unknown", kind: "SOP" } }) });
    await renderUi(<NewDocumentScreen />);
    await clickTestId("new-doc-submit");
    expect(readTestId("new-doc-field-error")).toContain("Title required");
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
