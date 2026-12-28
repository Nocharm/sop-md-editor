// 문서 목록 시험 — 다녀와도 거른 그대로이고 보고 온 줄을 짚는 것, 거르기와 수, 내 할 일 카드의 말과 갈 곳, EQUIS 칸의 갈래, 종류를 못 읽어도 목록은 보이는 것.
import { act, useState } from "react";
import { describe, expect, it, vi } from "vitest";

import type { DocumentRow, EquisInfo, Todo } from "@/lib/api-documents";
import { changeSelect, changeValue, clickTestId, findTestId, hasTestId, installDomHarness, json, readTestId, renderUi, stubApi } from "@/test-utils/dom-harness";

import { DocumentList } from "./document-list";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

installDomHarness();

function makeRow(id: number, changes: Partial<DocumentRow> = {}, revision: Partial<DocumentRow["revision"]> = {}): DocumentRow {
  return {
    id, doc_no: `SOP-QA-${id}`, title: `Document ${id}`, kind: "SOP", dept_code: null, equis: null,
    revision: { id, seq: 1, state: "draft", rev: "1.0", authors: [{ lang: "ko", login_id: "qa.member", name: "QA Member" }], updated_at: "2026-12-22T12:00:00+09:00", is_imported_draft: false, ...revision },
    ...changes,
  };
}

function makeEquis(changes: Partial<EquisInfo>): EquisInfo {
  return { number: "SOP-QA-1", state: "found", title: "", department: "", current: null, next: null, retired: null, url: null, checked_at: null, ...changes };
}

function makeTodo(changes: Partial<Todo>): Todo {
  return {
    kind: "review", document: { id: 7, doc_no: null, title: "Daily balance check", kind: "WI" }, revision_id: 70, rev: "1.0", langs: ["ko"], lang: null, thread_id: null,
    count: 0, suggestions: 0, follow_ups: 0, person: null, due_on: null, at: null, ...changes,
  };
}

const PERSON = { login_id: "prod.member", name: "Prod Member", korean_name: "생산담당", department: "", korean_dept: "" };

async function renderList({ rows = [], todos = [], routes = {} }: { rows?: DocumentRow[]; todos?: Todo[]; routes?: Parameters<typeof stubApi>[0] } = {}) {
  stubApi({
    "GET /api/documents": () => json(200, rows),
    "GET /api/doc-kinds": () => json(200, [{ kind: "SOP", version: 1 }, { kind: "WI", version: 1 }]),
    "GET /api/me/todos": () => json(200, todos),
    "GET /api/directory/departments": () => json(200, [{ dept_code: "QA1", name: "QA Team 1", name_ko: "품질보증1팀" }]),
    ...routes,
  });
  await renderUi(<DocumentList />);
}

function listShown(): string[] {
  return [...document.querySelectorAll('[data-testid^="docs-row-"]')].map((link) => link.textContent ?? "");
}

/** 목록을 떠났다가 돌아온다 */
function Visits() {
  const [isShown, setIsShown] = useState(true);
  return (
    <>
      <button type="button" data-testid="leave-or-return" onClick={() => setIsShown((shown) => !shown)} />
      {isShown ? <DocumentList /> : null}
    </>
  );
}

describe("DocumentList — coming back", () => {
  const ROUTES = {
    "GET /api/doc-kinds": () => json(200, [{ kind: "SOP", version: 1 }, { kind: "WI", version: 1 }]),
    "GET /api/me/todos": () => json(200, []),
    "GET /api/directory/departments": () => json(200, []),
  };
  const pressRow = (id: number, init: MouseEventInit = {}) =>
    act(async () => {
      window.addEventListener("click", (event) => event.preventDefault(), { once: true }); // jsdom은 고리를 따라가지 못한다
      findTestId(`docs-row-${id}`).dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, ...init }));
    });
  const readSeen = () => [...document.querySelectorAll('[data-seen="true"]')].map((row) => row.querySelector('[data-testid^="docs-row-"]')?.textContent);

  it("keeps the filters and the rows while it reads again, and marks the row that was opened", async () => {
    let answer: (response: Response) => void = () => undefined;
    let reads = 0;
    stubApi({ ...ROUTES, "GET /api/documents": () => (++reads === 1 ? json(200, [makeRow(1), makeRow(2), makeRow(3, { kind: "WI" })]) : new Promise((resolve) => (answer = resolve))) });
    await renderUi(<Visits />);
    await changeSelect("docs-kind-filter", "SOP");
    await changeValue("docs-search", "document");
    await pressRow(2);
    await clickTestId("leave-or-return");
    await clickTestId("leave-or-return");
    expect([listShown(), findTestId<HTMLInputElement>("docs-search").value, readSeen(), hasTestId("docs-loading")]).toEqual([["Document 1", "Document 2"], "document", ["Document 2"], false]);

    await act(async () => answer(json(200, [makeRow(2, { title: "Renamed document" })])));
    expect(listShown()).toEqual(["Renamed document"]);
  });

  it("keeps the rows with the reason when it cannot read again", async () => {
    let reads = 0;
    stubApi({ ...ROUTES, "GET /api/documents": () => (++reads === 1 ? json(200, [makeRow(1)]) : json(500, { detail: "boom" })) });
    await renderUi(<Visits />);
    await clickTestId("leave-or-return");
    await clickTestId("leave-or-return");
    expect([listShown(), hasTestId("docs-error")]).toEqual([["Document 1"], true]);
  });

  it("keeps the to-do cards too, with the reason beside them", async () => {
    let reads = 0;
    stubApi({ ...ROUTES, "GET /api/documents": () => json(200, [makeRow(1)]), "GET /api/me/todos": () => (++reads === 1 ? json(200, [makeTodo({})]) : json(500, { detail: "boom" })) });
    await renderUi(<Visits />);
    await clickTestId("leave-or-return");
    await clickTestId("leave-or-return");
    expect([hasTestId("todos"), hasTestId("todos-error")]).toEqual([true, true]);
  });

  it("does not take a row opened in a new tab for the one that was seen", async () => {
    stubApi({ ...ROUTES, "GET /api/documents": () => json(200, [makeRow(1)]) });
    await renderUi(<Visits />);
    await pressRow(1, { metaKey: true });
    await clickTestId("leave-or-return");
    await clickTestId("leave-or-return");
    expect(readSeen()).toEqual([]);
  });
});

describe("DocumentList", () => {
  it("says so when the document kinds cannot be read, and still lists documents", async () => {
    await renderList({ rows: [makeRow(1)], routes: { "GET /api/doc-kinds": () => json(500, { detail: "boom" }) } });
    expect(listShown()).toEqual(["Document 1"]);
    expect(readTestId("docs-kinds-error")).toContain("All kinds");
  });

  it("invites to start when there is no document, without filters to try", async () => {
    await renderList();
    expect([hasTestId("docs-empty"), hasTestId("docs-kind-filter"), hasTestId("docs-kinds-error")]).toEqual([true, false, false]);
  });

  it("marks a draft from Word that nobody has compared with the original yet", async () => {
    await renderList({ rows: [makeRow(1, {}, { is_imported_draft: true }), makeRow(2)] });
    expect([1, 2].map((id) => hasTestId(`docs-imported-${id}`))).toEqual([true, false]);
  });

  it("counts each status after the other filters, so the number is what a press shows", async () => {
    const mine = { authors: [{ lang: "ko" as const, login_id: "dev.admin", name: "Admin" }] }; // dev 모드의 기본 사용자
    await renderList({ rows: [makeRow(1), makeRow(2, {}, { state: "frozen", ...mine }), makeRow(3, { kind: "WI" }, { state: "published" }), makeRow(4, {}, mine)] });
    const readCounts = () => ["all", "draft", "frozen", "published"].map((state) => readTestId(`docs-state-filter-${state}`)?.replace(/\D/g, ""));
    expect(readCounts()).toEqual(["4", "2", "1", "1"]);

    await changeSelect("docs-kind-filter", "SOP");
    await clickTestId("docs-mine");
    expect(readCounts()).toEqual(["2", "1", "1", "0"]);
    await clickTestId("docs-state-filter-frozen");
    expect(listShown()).toEqual(["Document 2"]);

    await changeValue("docs-search", "nothing like this");
    expect(hasTestId("docs-no-match")).toBe(true);
    await clickTestId("docs-clear");
    expect(listShown()).toHaveLength(4);
    expect(findTestId<HTMLInputElement>("docs-search").value).toBe("");
  });

  it("shows the EQUIS column only when the server asks EQUIS", async () => {
    await renderList({ rows: [makeRow(1), makeRow(2)] });
    expect(hasTestId("docs-equis-1")).toBe(false);
  });

  it("tells what EQUIS has: in use and on its way, not registered, not asked yet, no answer, retired", async () => {
    await renderList({
      rows: [
        makeRow(1, { equis: makeEquis({ current: { version: "3.0", status: "Effective", approved_on: null, effective_on: "2025-03-02" }, next: { version: "4.0", status: "In Review" }, url: "https://equis.test/1" }) }),
        makeRow(2, { equis: makeEquis({ current: { version: "2.0", status: "Effective", approved_on: null, effective_on: "2025-03-02" } }) }),
        makeRow(3, { equis: makeEquis({ state: "not_found" }) }),
        makeRow(4, { equis: makeEquis({ state: "pending" }) }),
        makeRow(5, { equis: makeEquis({ state: "unavailable" }) }),
        makeRow(6, { equis: makeEquis({ retired: { version: "5.0", status: "Obsolete", on: "2026-01-01" } }) }),
        makeRow(7),
      ],
    });
    expect([1, 2, 3, 4, 5, 6, 7].map((id) => readTestId(`docs-equis-${id}`)?.replace(/\s+/g, " ").trim())).toEqual([
      "3.0 Effective4.0 In Review", "2.0 Effective", "Not registered", "Checking", "No answer", "5.0 Obsolete", "-",
    ]);
    expect(findTestId("docs-equis-2").querySelector("[title]")?.getAttribute("title")).toBe("Effective 2025-03-02"); // 날짜는 툴팁에
  });

  it("goes straight to the text from the row, to EQUIS and to both languages when there are two", async () => {
    window.localStorage.setItem("smde.devUser", "qa.member");
    const both = { authors: [{ lang: "ko" as const, login_id: "qa.member", name: "QA Member" }, { lang: "en" as const, login_id: "prod.member", name: "Prod Member" }] };
    await renderList({ rows: [makeRow(1, { equis: makeEquis({ url: "https://equis.test/1" }) }, both), makeRow(2, {}, { state: "published" })] });
    expect([readTestId("docs-open-text-1"), readTestId("docs-open-text-2")]).toEqual(["Continue", "Read the text"]); // 내가 쓰는 초안만 이어 쓴다
    expect(["docs-open-text-1", "docs-open-pairs-1", "docs-open-equis-1"].map((id) => findTestId(id).getAttribute("href"))).toEqual(["/documents/1/revisions/1", "/documents/1/revisions/1/pairs", "https://equis.test/1"]);
    expect([hasTestId("docs-open-pairs-2"), hasTestId("docs-open-equis-2"), hasTestId("pdf-download-2")]).toEqual([false, false, true]);
  });

  it("names the department in the language of the screen", async () => {
    await renderList({ rows: [makeRow(1, { dept_code: "QA1" })] });
    expect(findTestId("docs-list").textContent).toContain("QA Team 1");
  });
});

describe("TodoCards", () => {
  it("is not there when nothing waits", async () => {
    await renderList({ rows: [makeRow(1)] });
    expect(hasTestId("todos")).toBe(false);
  });

  it("keeps the order of the server, folds after three, and goes where each task is done", async () => {
    await renderList({
      todos: [
        makeTodo({ person: PERSON, due_on: "2026-12-28" }),
        makeTodo({ kind: "publish", revision_id: 71 }),
        makeTodo({ kind: "threads", revision_id: 72, lang: "en", thread_id: 9, count: 4, suggestions: 2, follow_ups: 1, person: PERSON, at: "2026-12-22T09:30:00+09:00" }),
        makeTodo({ kind: "import_check", revision_id: 73, count: 5 }),
        makeTodo({ kind: "register", revision_id: 74, at: "2026-12-17T14:03:00+09:00" }),
      ],
    });
    const listCards = () => [...document.querySelectorAll('[data-testid^="todo-"]')].map((link) => [link.getAttribute("data-testid"), link.getAttribute("href")]);
    expect(listCards()).toEqual([
      ["todo-review-70", "/documents/7/revisions/70/review?lang=ko"],
      ["todo-publish-71", "/documents/7"],
      ["todo-threads-72", "/documents/7/revisions/72?lang=en&thread=9"],
    ]);
    expect(findTestId("todo-threads-72").closest("li")?.textContent).toContain("Suggested changes 2 · Comments 1 · Follow-ups 1");
    expect(findTestId("todo-publish-71").closest("li")?.textContent).toContain("Approved in EQUIS");

    await act(async () => findTestId("todos-more").click());
    expect(listCards().slice(3)).toEqual([
      ["todo-import_check-73", "/documents/7/revisions/73?import=check"],
      ["todo-register-74", "/documents/7"],
    ]);
  });

  it("says when the tasks could not be read, and the list stays", async () => {
    await renderList({ rows: [makeRow(1)], routes: { "GET /api/me/todos": () => json(500, { detail: "boom" }) } });
    expect(hasTestId("todos-error")).toBe(true);
    expect(listShown()).toEqual(["Document 1"]);
  });
});
