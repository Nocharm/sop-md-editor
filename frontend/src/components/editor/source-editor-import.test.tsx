// 편집 화면의 들여온 초안(D66) 시험 — 머리 아래 확인 띠, 막힌 얼리기에서 확인 목록으로, 친 글을 먼저 저장하고 본 version으로 대조를 끝냄, 다른 언어의 줄로 가기, 판 메뉴의 다시 들여오기를 fetch 스텁으로 본다.
import { EditorView } from "@codemirror/view";
import { act } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { RevisionDetail, RevisionImport } from "@/lib/api-documents";
import { MESSAGES } from "@/lib/i18n-messages";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";
import { makeImportView } from "@/test-utils/import-fixtures";
import { makeAiState } from "@/test-utils/pair-fixtures";
import { makeQuietReview } from "@/test-utils/review-fixtures";
import { installRangeBoxes } from "@/test-utils/review-page";

import { SourceEditor, type ImportCheckState } from "./source-editor";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

installDomHarness();
beforeEach(installRangeBoxes);

const TEXT = "칭량은 ±0.5% 이내로 한다. {#b-aaaa}\n\n저울을 닦는다. {#b-bbbb}\n";
const SAVE = "PUT /api/revisions/7/sources/ko";
const PREVIEW = "POST /api/revisions/7/preview";
const READ = "GET /api/imports/41";
const CONFIRM = "POST /api/imports/41/confirm";
const FREEZE = "POST /api/revisions/7/freeze";
const DELETE_FILE = "DELETE /api/imports/41/file";
const BLOCKS = [
  { id: "b-aaaa", kind: "paragraph", line_start: 0, line_end: 1 },
  { id: "b-bbbb", kind: "paragraph", line_start: 2, line_end: 3 },
];
const REPORT = [
  { code: "text_lost", level: "must" as const, lang: "ko" as const, block_id: "b-bbbb", line: 2, text: "synthetic", count: 1, block_state: "same" as const },
  { code: "symbol_unknown", level: "must" as const, lang: "en" as const, block_id: "b-bbbb", line: 5, text: "", count: 1, block_state: "same" as const },
];

function makeImported(extra: Partial<RevisionImport> = {}): RevisionImport {
  return { import_id: 41, is_confirmed: false, confirmed_by: null, confirmed_at: null, must_count: 2, has_file: true, print: null, actions: ["confirm", "delete_file"], ...extra };
}

/** 판 화면이 드는 목록의 상태 — 펼친 채 */
function makeOpenCheck(): ImportCheckState {
  return { isOpen: true, setOpen: () => {}, currentId: null, setCurrentId: () => {} };
}

function makeRevision(extra: Partial<RevisionDetail> = {}): RevisionDetail {
  const meta = { author_login: "qa.jung", author_name: "Minseo Jung", updated_at: "2026-12-22T12:00:00+09:00", updated_by: "qa.jung" };
  return {
    id: 7,
    document: { id: 3, doc_no: null, title: "칭량", kind: "SOP" },
    seq: 1,
    state: "draft",
    rev: null,
    rule_set: { id: 1, version: 1 },
    frozen_at: null,
    published_at: null,
    approved_on: null,
    effective_on: null,
    sources: [
      { lang: "en", version: 4, ...meta },
      { lang: "ko", version: 1, ...meta },
    ],
    actions: ["freeze"],
    steps: [],
    addable_langs: [],
    review: { round: null, open_counts: {}, closed_no: null },
    imported: makeImported(),
    previous: null,
    next_rev: null,
    reimport: "replace",
    ...extra,
  };
}

async function mountEditor({ revision = makeRevision(), routes = {}, props = {} }: { revision?: RevisionDetail; routes?: Parameters<typeof stubApi>[0]; props?: Partial<Parameters<typeof SourceEditor>[0]> } = {}) {
  let version = 1;
  const fetchMock = stubApi({
    [PREVIEW]: () => json(200, { html: "", checks: [], numbers: [], targets: [], guides: [], blocks: BLOCKS }),
    [SAVE]: () => json(200, { version: (version += 1), id_edits: [], saved_at: "2026-12-22T15:01:00+09:00" }),
    [READ]: () => json(200, makeImportView({ id: 41, state: "created", report: REPORT })),
    ...makeQuietReview(7),
    ...routes,
  });
  const handlers = { onOpenSource: vi.fn(), onRevisionChanged: vi.fn(), onReload: vi.fn() };
  await renderUi(
    <SourceEditor
      revision={revision}
      header={{ crumbs: [], title: "칭량", meta: null }}
      source={{ lang: "ko", source: TEXT, version: 1, author_login: "qa.jung", author_name: "Minseo Jung", updated_at: "2026-12-22T12:00:00+09:00", can_write: revision.state === "draft" }}
      onOpenedNext={() => {}}
      onOpenPairs={() => {}}
      onOpenReport={() => {}}
      onOpenThread={() => {}}
      onLanguageAdded={async () => {}}
      {...handlers}
      {...props}
    />,
  );
  const content = document.querySelector<HTMLElement>(".cm-content");
  const view = content ? EditorView.findFromDOM(content) : null;
  if (!view) throw new Error("the editor was not mounted");
  return { view, fetchMock, handlers };
}

function readBody(fetchMock: ReturnType<typeof stubApi>, key: string): unknown {
  const call = fetchMock.mock.calls.find(([input, init]) => `${init?.method ?? "GET"} ${String(input)}` === key);
  return JSON.parse(String(call?.[1]?.body));
}

async function type(view: EditorView, insert: string) {
  await act(async () => view.dispatch({ changes: { from: 0, insert }, userEvent: "input.type" }));
}

describe("SourceEditor — a draft that came from Word", () => {
  it("shows what to check under the header only while the draft waits for it", async () => {
    const { fetchMock } = await mountEditor();
    expect(readTestId("import-check-progress")).toContain("0 of 2 seen");
    expect(hasTestId("import-check-list")).toBe(false); // 접힌 채 한 줄
    expect(listCalls(fetchMock)).not.toContain(READ); // 보고는 펼칠 때 읽는다
  });

  it.each([
    ["the check is finished", makeRevision({ imported: makeImported({ is_confirmed: true, actions: [] }) })],
    ["it did not come from Word", makeRevision({ imported: null })],
    ["it is not a draft any more", makeRevision({ state: "frozen" })],
  ])("shows nothing when %s", async (_, revision) => {
    await mountEditor({ revision, routes: { "GET /api/revisions/7/review/threads?lang=ko": () => json(200, { versions: { ko: 1 }, threads: [] }) } });
    expect(hasTestId("import-check")).toBe(false);
  });

  it("opens the list from the refusal to freeze, and puts the focus there", async () => {
    await mountEditor({
      routes: {
        "GET /api/revisions/7/review/threads": () => json(200, { versions: { ko: 1, en: 4 }, threads: [] }),
        "GET /api/ai/revisions/7": () => json(200, makeAiState()), // 얼리기 앞에 읽는 번역 확인의 수 — 알릴 것이 없다
        [FREEZE]: () => json(409, { detail: { code: "checks_blocking", issues: [{ lang: "en", code: "import_not_confirmed", line: 0, args: {} }] } }),
      },
    });
    await clickTestId("revision-action-freeze");
    const item = findTestId("freeze-blocked-item-0");
    expect(item.textContent).toContain(MESSAGES.en["check.import_not_confirmed"]);
    expect(item.textContent).toContain(MESSAGES.en["freeze-blocked.open-check"]);
    expect(item.textContent).not.toContain("Line"); // 줄의 일이 아니다
    await clickTestId("freeze-blocked-item-0");
    expect(hasTestId("import-check-list")).toBe(true);
    expect(document.activeElement).toBe(findTestId("import-check"));
  });

  it("goes to the paragraph in this language, and to the other language after saving the typing", async () => {
    const { view, fetchMock, handlers } = await mountEditor({ props: { importCheck: makeOpenCheck() } });
    await clickTestId("import-check-go-0");
    expect(view.state.doc.lineAt(view.state.selection.main.head).number).toBe(3);
    await type(view, "고침 ");
    await clickTestId("import-check-go-1");
    expect(handlers.onOpenSource).toHaveBeenCalledWith("en", 5);
    expect(listCalls(fetchMock)).toContain(SAVE);
  });

  it("finishes with the texts this person has seen — this one after saving, the other language as last opened", async () => {
    window.localStorage.setItem("smde.importChecks.1.dev.admin.41", '{"marks":[],"versions":{"en":6}}');
    const { view, fetchMock, handlers } = await mountEditor({ routes: { [CONFIRM]: () => json(200, makeRevision()) }, props: { importCheck: makeOpenCheck() } });
    await type(view, "고침 ");
    await clickTestId("import-check-finish");
    await clickTestId("import-check-confirm");
    expect(readBody(fetchMock, CONFIRM)).toEqual({ versions: { en: 6, ko: 2 } });
    expect(handlers.onRevisionChanged).toHaveBeenCalledTimes(1);
  });

  it("sends 0 for a language that was never opened — the version the revision came with is not one that was seen", async () => {
    const { fetchMock } = await mountEditor({ routes: { [CONFIRM]: () => json(409, { detail: { code: "version_conflict", current_version: 4, lang: "en" } }) }, props: { importCheck: makeOpenCheck() } });
    await clickTestId("import-check-finish");
    await clickTestId("import-check-confirm");
    expect(readBody(fetchMock, CONFIRM)).toEqual({ versions: { en: 0, ko: 1 } });
  });

  it("does not remember what was opened of a revision that waits for no check", async () => {
    await mountEditor({ revision: makeRevision({ imported: makeImported({ is_confirmed: true, actions: [] }) }) });
    expect(Object.keys(window.localStorage).filter((key) => key.startsWith("smde.importChecks."))).toEqual([]);
  });

  it.each([
    ["the other language — goes there like the tab, at the same place", "en"],
    ["this language — opens the saved text again", "ko"],
  ] as const)("opens the text that was not looked at: %s", async (_, lang) => {
    const { handlers } = await mountEditor({
      routes: {
        [CONFIRM]: () => json(409, { detail: { code: "version_conflict", current_version: 9, lang } }),
        "GET /api/revisions/7/pair-line?from=ko&to=en&line=0": () => json(200, { line: 3, found: true }),
      },
      props: { importCheck: makeOpenCheck() },
    });
    await clickTestId("import-check-finish");
    await clickTestId("import-check-confirm");
    await clickTestId("import-check-open-unseen");
    if (lang === "en") expect(handlers.onOpenSource).toHaveBeenCalledWith("en", 3, expect.any(Number));
    else expect(handlers.onReload).toHaveBeenCalledTimes(1);
  });

  it("does not finish when the typing could not be saved", async () => {
    const { view, fetchMock } = await mountEditor({ routes: { [SAVE]: () => json(403, { detail: { code: "not_author" } }) }, props: { importCheck: makeOpenCheck() } });
    await type(view, "고침 ");
    await clickTestId("import-check-finish");
    await clickTestId("import-check-confirm");
    expect(readTestId("import-check-failure")).toContain(MESSAGES.en["rule.not_author"]);
    expect(listCalls(fetchMock)).not.toContain(CONFIRM);
  });

  it("imports again from the revision menu — what happens, and the file goes to this revision", async () => {
    const { view, fetchMock } = await mountEditor({
      routes: { "POST /api/imports/for-revision/7": () => json(201, makeImportView({ id: 52 })) },
    });
    await type(view, "고침 ");
    await clickTestId("revision-more");
    await clickTestId("reimport-menu");
    expect(listCalls(fetchMock)).toContain(SAVE); // 앞 글이 저장 기록에 남게 먼저 저장한다
    expect(findTestId("reimport-what").dataset.mode).toBe("replace");
    expect(readTestId("reimport-what")).toBe(MESSAGES.en["imports.reimport.replace"]);
    await act(async () => {
      const file = new File([new Uint8Array([0x50, 0x4b, 3, 4])], "weighing.docx");
      const input = findTestId<HTMLInputElement>("import-file-input");
      Object.defineProperty(input, "files", { value: [file], configurable: true });
      input.dispatchEvent(new Event("change", { bubbles: true }));
    });
    await settle();
    await clickTestId("import-read");
    await settle();
    expect(listCalls(fetchMock)).toContain("POST /api/imports/for-revision/7");
  });

  it.each([
    ["the published revision came from Word", makeImported({ is_confirmed: true, has_file: false, actions: [] })],
    ["it was edited in the app since", null],
  ])("opens a new revision from Word after publishing, and says so: %s", async (_, imported) => {
    await mountEditor({ revision: makeRevision({ state: "published", actions: ["open_next"], imported, reimport: "next" }) });
    await clickTestId("revision-more");
    await clickTestId("reimport-menu");
    expect(findTestId("reimport-what").dataset.mode).toBe("next");
    expect(readTestId("reimport-what")).toBe(MESSAGES.en["imports.reimport.next"]);
  });

  it("does not offer it when the server does not", async () => {
    await mountEditor({ revision: makeRevision({ imported: makeImported({ actions: ["confirm"] }), previous: null, next_rev: null, reimport: null }), routes: { "GET /api/revisions/7/review": () => json(200, { rounds: [], actions: ["open_round"], open_counts: {}, is_mail_on: true, review_url: null }) } });
    await clickTestId("revision-more");
    expect(hasTestId("round-open-menu")).toBe(true);
    expect(hasTestId("reimport-menu")).toBe(false);
    expect(hasTestId("original-delete-menu")).toBe(false);
  });

  it("deletes the original Word file after asking once, and reads the revision again", async () => {
    const { fetchMock, handlers } = await mountEditor({ routes: { [DELETE_FILE]: () => new Response(null, { status: 204 }) } });
    await clickTestId("revision-more");
    await clickTestId("original-delete-menu");
    expect(findTestId("original-delete-dialog").textContent).toContain(MESSAGES.en["imports.original.delete.check-stays"]);
    await clickTestId("original-delete-cancel");
    expect(listCalls(fetchMock)).not.toContain(DELETE_FILE);
    await clickTestId("revision-more");
    await clickTestId("original-delete-menu");
    await clickTestId("original-delete-confirm");
    expect(listCalls(fetchMock)).toContain(DELETE_FILE);
    expect(hasTestId("original-delete-dialog")).toBe(false);
    expect(handlers.onRevisionChanged).toHaveBeenCalledTimes(1);
  });

  it("says why the file was not deleted and keeps asking", async () => {
    const { handlers } = await mountEditor({ routes: { [DELETE_FILE]: () => json(403, { detail: { code: "not_allowed" } }) } });
    await clickTestId("revision-more");
    await clickTestId("original-delete-menu");
    await clickTestId("original-delete-confirm");
    expect(readTestId("original-delete-error")).toBe(MESSAGES.en["rule.not_allowed"]);
    expect(handlers.onRevisionChanged).toHaveBeenCalledTimes(1); // 작성자가 바뀌었을 수 있다
  });

  it("reads the revision again after going back to a saved record — the Word file it belongs to may be another one", async () => {
    const { handlers } = await mountEditor({
      routes: {
        "GET /api/revisions/7/sources/ko/snapshots": () => json(200, [{ id: 12, version: 1, reason: "import", saved_by: "qa.jung", saved_at: "2026-12-22T12:00:00+09:00" }]),
        "GET /api/revisions/7/events": () => json(200, []),
        "POST /api/revisions/7/sources/ko/restore": () => json(200, { version: 2, id_edits: [], saved_at: "2026-12-22T15:01:00+09:00" }),
      },
    });
    await clickTestId("history-toggle");
    await clickTestId("history-restore-12");
    await clickTestId("history-restore-confirm");
    expect(handlers.onReload).toHaveBeenCalledTimes(1);
    expect(handlers.onRevisionChanged).toHaveBeenCalledTimes(1);
  });
});
