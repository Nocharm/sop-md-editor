// 다시 들여오기의 미리보기 화면 시험 — 머리 칸 대신 무엇이 바뀌고 지켜지는지, 적용이 본 것(version · 배치 · 갈래)을 보내고 그 판으로 가며, 할 수 없는 때와 그 사이 바뀐 것을 알린다.
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ImportView, ReimportTarget } from "@/lib/api-imports";
import { MESSAGES } from "@/lib/i18n-messages";
import { changeSelect, clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, stubApi } from "@/test-utils/dom-harness";
import { makeImportView, PREVIEW_HTML } from "@/test-utils/import-fixtures";

import { ImportScreen } from "./import-screen";

const router = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));

installDomHarness();

beforeEach(() => {
  router.push.mockReset();
  Element.prototype.scrollIntoView = vi.fn();
});

const APPLY = "POST /api/imports/1/apply";

function makeTarget(extra: Partial<ReimportTarget> = {}): ReimportTarget {
  const meta = { author_login: "writer.one", author_name: "Writer One", updated_at: "2026-12-22T12:00:00+09:00", updated_by: "writer.one" };
  return {
    document_id: 9,
    revision_id: 7,
    doc_no: "SOP-QA-0101",
    title: "Weighing",
    rev: "4",
    mode: "replace",
    refusal: null,
    edited_revs: [],
    sources: [
      { lang: "en", version: 3, ...meta },
      { lang: "ko", version: 5, ...meta },
    ],
    added_langs: [],
    kept_langs: ["en"],
    broken_pairs: 0,
    head: [{ lang: "ko", name: "rev", current: "4", word: "3.0" }],
    ...extra,
  };
}

// 서버의 지금 모습 — 시험이 바꾸면 다음 읽기가 그것을 준다
function mountScreen(target: ReimportTarget, routes: Parameters<typeof stubApi>[0] = {}) {
  const server: { view: ImportView } = {
    view: makeImportView({ langs: ["ko"], layout: "ko_only", checks: { ko: { block: 0, warn: 0 }, en: { block: 1, warn: 0 } }, target }),
  };
  const fetchMock = stubApi({
    "GET /api/imports/1": () => json(200, server.view),
    "GET /api/imports/1/preview?lang=ko": () => json(200, { html: PREVIEW_HTML }),
    "GET /api/doc-kinds": () => json(503, {}), // 새 문서의 것이라 다시 들여오기에는 없어도 된다
    "GET /api/directory/departments": () => json(200, []),
    "GET /api/icons": () => json(200, []),
    [APPLY]: () => json(200, { document_id: 9, revision_id: 7 }),
    ...routes,
  });
  return { server, fetchMock, view: renderUi(<ImportScreen importId={1} />) };
}

function readSent(fetchMock: ReturnType<typeof stubApi>): unknown {
  const call = fetchMock.mock.calls.find(([input, init]) => `${init?.method} ${String(input)}` === APPLY);
  return JSON.parse(String(call?.[1]?.body));
}

describe("ImportScreen — importing into a revision again", () => {
  it("says which revision it goes into, what is replaced and what stays, instead of asking for the header", async () => {
    await mountScreen(makeTarget()).view;
    expect(readTestId("reimport-target")).toContain(MESSAGES.en["imports.reimport.replace"]);
    expect(findTestId("reimport-source-ko").dataset.change).toBe("changed");
    expect(readTestId("reimport-source-ko")).toContain("Writer One");
    expect(findTestId("reimport-source-en").dataset.change).toBe("kept"); // 이번 Word에 없는 언어
    expect(readTestId("reimport-head-ko-rev")).toContain("3.0");
    expect(readTestId("import-checks-en")).toContain("1 blocking"); // 그대로 두는 언어의 검사도
    expect(hasTestId("import-meta")).toBe(false);
    expect(hasTestId("import-create")).toBe(false);
    expect(findTestId("import-back-revision").getAttribute("href")).toBe("/documents/9/revisions/7");
    expect(findTestId<HTMLButtonElement>("import-apply").disabled).toBe(false);
  });

  it("applies what it showed — the versions of the texts, the arrangement and the kind — and goes to the revision", async () => {
    const { fetchMock, view } = mountScreen(makeTarget());
    await view;
    await clickTestId("import-apply");
    expect(readSent(fetchMock)).toEqual({ versions: { en: 3, ko: 5 }, layout: "ko_only", mode: "replace" });
    expect(router.push).toHaveBeenCalledWith("/documents/9/revisions/7");
  });

  it("opens the new revision after a published one, and says that is what happens", async () => {
    const { fetchMock, view } = mountScreen(makeTarget({ mode: "next", kept_langs: [], head: [] }), { [APPLY]: () => json(200, { document_id: 9, revision_id: 12 }) });
    await view;
    expect(readTestId("reimport-target")).toContain(MESSAGES.en["imports.reimport.next"]);
    expect(hasTestId("reimport-head")).toBe(false);
    expect(hasTestId("reimport-edited")).toBe(false);
    await clickTestId("import-apply");
    expect(hasTestId("reimport-add-dialog")).toBe(false); // 새로 생기는 언어가 없다
    expect(readSent(fetchMock)).toMatchObject({ mode: "next" });
    expect(router.push).toHaveBeenCalledWith("/documents/9/revisions/12");
  });

  it.each(["import_not_allowed_now", "import_no_shared_lang"] as const)("does not offer to apply when it cannot be, and says why: %s", async (refusal) => {
    await mountScreen(makeTarget({ refusal })).view;
    expect(findTestId<HTMLButtonElement>("import-apply").disabled).toBe(true);
    expect(readTestId("reimport-refusal")).toBe(MESSAGES.en[`rule.${refusal}`]);
    expect(findTestId<HTMLSelectElement>("import-layout-select").disabled).toBe(false); // 배치를 바꾸면 풀린다
  });

  it("says how many paragraphs lose their pair in the language that stays, and what was edited in the app since", async () => {
    await mountScreen(makeTarget({ mode: "next", broken_pairs: 3, edited_revs: ["4", "5"] })).view;
    expect(readTestId("reimport-source-en")).toContain("3 paragraph(s) lose their translation pair");
    expect(readTestId("reimport-edited")).toContain("Rev. 4, 5");
  });

  it("asks once before a language is added — it cannot be taken out — and says how to leave it out", async () => {
    const target = makeTarget({ sources: [makeTarget().sources[1]], added_langs: ["en"], kept_langs: [] });
    const { fetchMock, view } = mountScreen(target);
    await view;
    await clickTestId("import-apply");
    expect(readTestId("reimport-add-what")).toContain("English");
    expect(findTestId("reimport-add-dialog").textContent).toContain(MESSAGES.en["imports.layout.ko_only"]);
    await clickTestId("reimport-add-cancel");
    expect(listCalls(fetchMock)).not.toContain(APPLY);
    await clickTestId("import-apply");
    await clickTestId("reimport-add-confirm");
    expect(readSent(fetchMock)).toEqual({ versions: { ko: 5 }, layout: "ko_only", mode: "replace" });
    expect(router.push).toHaveBeenCalledWith("/documents/9/revisions/7");
  });

  it.each(["version_conflict", "import_changed", "import_not_allowed_now", "not_allowed"])("reads the page again when the server refuses with %s — someone changed it meanwhile", async (code) => {
    const { server, view, fetchMock } = mountScreen(makeTarget(), { [APPLY]: () => json(409, { detail: { code } }) });
    await view;
    server.view = { ...server.view, target: makeTarget({ mode: "next" }) };
    await clickTestId("import-apply");
    expect(readTestId("import-action-error")).toBe(MESSAGES.en[`rule.${code}`]);
    expect(listCalls(fetchMock).filter((call) => call === "GET /api/imports/1")).toHaveLength(2);
    expect(findTestId("reimport-target").dataset.mode).toBe("next"); // 지금 것을 보고 다시 누른다
    expect(router.push).not.toHaveBeenCalled();
  });

  it("goes to the revision when the answer was lost but the import was applied", async () => {
    const { server, view } = mountScreen(makeTarget(), {
      [APPLY]: () => {
        throw new TypeError("network down");
      },
    });
    await view;
    server.view = makeImportView({ state: "created", document_id: 9, revision_id: 7, target: null });
    await clickTestId("import-apply");
    expect(router.push).toHaveBeenCalledWith("/documents/9/revisions/7");
  });

  it("returns to the revision when it is thrown away, and re-reads the arrangement like any import", async () => {
    const { server, view } = mountScreen(makeTarget(), {
      "DELETE /api/imports/1": () => new Response(null, { status: 204 }),
      "PUT /api/imports/1/layout": () => {
        server.view = { ...server.view, layout: "sets_ko_en", langs: ["ko", "en"], target: makeTarget({ kept_langs: [] }) };
        return json(200, server.view);
      },
    });
    await view;
    await changeSelect("import-layout-select", "sets_ko_en");
    expect(findTestId("reimport-source-en").dataset.change).toBe("changed");
    await clickTestId("import-discard");
    await clickTestId("import-discard-confirm");
    expect(router.push).toHaveBeenCalledWith("/documents/9/revisions/7");
  });
});
