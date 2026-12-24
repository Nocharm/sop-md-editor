// 들여온 초안의 확인 띠 시험 — 진행 수, 누르면 그 자리로, 지워진 문단, 이 브라우저에만 남는 표시, 덜 본 채 끝낼 때의 물음, 저장하지 못했거나 서버가 거절했을 때, 끝낼 수 없는 사람.
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { RevisionImport } from "@/lib/api-documents";
import type { ReportItem } from "@/lib/api-imports";
import type { BlockInfo } from "@/lib/api-preview";
import { MESSAGES } from "@/lib/i18n-messages";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, stubApi } from "@/test-utils/dom-harness";
import { makeImportView } from "@/test-utils/import-fixtures";
import { returnToTab } from "@/test-utils/review-page";

import { ImportCheckBar } from "./import-check-bar";

const copy = vi.hoisted(() => vi.fn());
vi.mock("@/lib/clipboard", () => ({ copyText: copy }));

installDomHarness();
beforeEach(() => copy.mockReset());

const READ = "GET /api/imports/41";
const CONFIRM = "POST /api/imports/41/confirm";
const IMPORTED: RevisionImport = { import_id: 41, is_confirmed: false, confirmed_by: null, confirmed_at: null, must_count: 3, has_file: true, print: null, actions: ["confirm", "delete_file"] };
const REPORT: ReportItem[] = [
  { code: "text_lost", level: "must", lang: "ko", block_id: "b-aaaa", line: 4, text: "synthetic lost sentence", count: 1, block_state: "same" },
  { code: "symbol_unknown", level: "must", lang: "en", block_id: "b-bbbb", line: 6, text: "", count: 2, block_state: "edited" },
  { code: "image_redrawn", level: "must", lang: "en", block_id: "b-cccc", line: null, text: "", count: 1, block_state: "gone" },
  { code: "toc_dropped", level: "note", lang: null, block_id: null, line: null, text: "", count: 1, block_state: null },
];
const BLOCKS: BlockInfo[] = [{ id: "b-aaaa", kind: "paragraph", line_start: 9, line_end: 10 }];

interface MountOptions {
  imported?: RevisionImport;
  currentId?: string;
  routes?: Parameters<typeof stubApi>[0];
  prepared?: { ok: true; versions: Record<string, number> } | { ok: false; failure: unknown };
}

async function mountBar({ imported = IMPORTED, currentId, routes = {}, prepared = { ok: true, versions: { ko: 3, en: 2 } } }: MountOptions = {}) {
  const fetchMock = stubApi({ [READ]: () => json(200, makeImportView({ id: 41, state: "created", report: REPORT })), [CONFIRM]: () => json(200, {}), ...routes });
  const handlers = { onToggle: vi.fn<(isOpen: boolean) => void>(), onGo: vi.fn(), onOpenUnseen: vi.fn(), prepareConfirm: vi.fn(async () => prepared), onChanged: vi.fn() };
  await renderUi(<ImportCheckBar imported={imported} lang="ko" blocks={BLOCKS} isOpen currentId={currentId ?? null} {...handlers} />);
  return { fetchMock, handlers };
}

describe("ImportCheckBar — the list", () => {
  it("counts what must be seen and lists it first, with what happened to each paragraph since", async () => {
    await mountBar();
    expect(readTestId("import-check-progress")).toContain("0 / 3 checked");
    const codes = [0, 1, 2, 3].map((index) => findTestId(`import-check-item-${index}`).dataset.code);
    expect(codes).toEqual(["text_lost", "symbol_unknown", "image_redrawn", "toc_dropped"]);
    expect(readTestId("import-check-item-0")).toContain("synthetic lost sentence");
    expect(readTestId("import-check-state-1")).toBe(MESSAGES.en["imports.check.state.edited"]);
    expect(readTestId("import-check-state-2")).toBe(MESSAGES.en["imports.check.state.gone"]);
    expect(hasTestId("import-check-go-2")).toBe(false); // 지워진 문단에는 갈 곳이 없다
    expect(hasTestId("import-check-go-3")).toBe(false);
  });

  it("goes to the paragraph where it is now — on this screen's text, or in the other language", async () => {
    const { handlers } = await mountBar();
    await clickTestId("import-check-go-0");
    await clickTestId("import-check-go-1");
    expect(handlers.onGo.mock.calls).toEqual([
      [{ lang: "ko", line: 9 }, "must.0.text_lost.ko.b-aaaa"],
      [{ lang: "en", line: 6 }, "must.1.symbol_unknown.en.b-bbbb"],
    ]);
  });

  it("keeps the marks in this browser, without any text of the document", async () => {
    await mountBar();
    await clickTestId("import-check-mark-0");
    expect(readTestId("import-check-progress")).toContain("1 / 3 checked");
    expect(findTestId("import-check-item-0").dataset.seen).toBe("true");
    const stored = Object.entries(window.localStorage).filter(([key]) => key.startsWith("smde.importChecks."));
    expect(stored).toHaveLength(1);
    expect(JSON.stringify(stored)).not.toContain("synthetic lost sentence");
  });

  it("stands at the item pressed last — the list is new after going to the other language", async () => {
    const show = (Element.prototype.scrollIntoView = vi.fn());
    await mountBar({ currentId: "must.1.symbol_unknown.en.b-bbbb" });
    expect([0, 1, 2, 3].map((index) => findTestId(`import-check-item-${index}`).getAttribute("aria-current"))).toEqual([null, "true", null, null]);
    expect(show.mock.contexts).toEqual([findTestId("import-check-item-1")]);
  });

  it("is one line until it is opened, and asks the server for nothing — the count came with the revision", async () => {
    const fetchMock = stubApi({});
    window.localStorage.setItem("smde.importChecks.1.dev.admin.41", '{"marks":["must.0.text_lost.ko.b-aaaa","note.3.toc_dropped.-.-"],"versions":{}}');
    const onToggle = vi.fn();
    await renderUi(<ImportCheckBar imported={IMPORTED} lang="ko" blocks={null} isOpen={false} currentId={null} onToggle={onToggle} onGo={vi.fn()} onOpenUnseen={vi.fn()} prepareConfirm={vi.fn()} onChanged={vi.fn()} />);
    expect(hasTestId("import-check-list")).toBe(false);
    expect(readTestId("import-check-progress")).toContain("1 / 3 checked");
    expect(listCalls(fetchMock)).toEqual([]);
    expect(findTestId("import-check-toggle").getAttribute("aria-expanded")).toBe("false");
    await clickTestId("import-check-toggle");
    expect(onToggle).toHaveBeenCalledWith(true);
  });
});

describe("ImportCheckBar — copy counts only", () => {
  it("copies the numbers after the import became a document — also for someone who may not finish", async () => {
    copy.mockResolvedValue(true);
    await mountBar({ imported: { ...IMPORTED, actions: [] } });
    await clickTestId("import-copy-counts");
    expect(readTestId("import-copy-done")).toContain("Copied");
    const text = String(copy.mock.calls[0][0]);
    expect(text).toContain("state: created");
    expect(text).toContain("report.must.symbol_unknown: items=1 count=2");
    for (const secret of ["SECRET-customer-name", "synthetic lost sentence", "b-aaaa", "합성 절차서"]) expect(text, secret).not.toContain(secret);
  });

  it("shows the text to select when copying is not possible", async () => {
    copy.mockResolvedValue(false);
    await mountBar();
    await clickTestId("import-copy-counts");
    expect(findTestId<HTMLTextAreaElement>("import-copy-text").value).toContain("layout: sets_ko_en");
  });
});

describe("ImportCheckBar — finishing", () => {
  it("asks how many were not marked, and finishes anyway only when told to", async () => {
    const { fetchMock, handlers } = await mountBar();
    await clickTestId("import-check-mark-1");
    await clickTestId("import-check-finish");
    expect(readTestId("import-check-ask")).toContain("Must-check items not checked: 2");
    expect(document.activeElement).toBe(findTestId("import-check-cancel")); // 그냥 Enter를 치면 거둔다
    await clickTestId("import-check-cancel");
    expect(document.activeElement).toBe(findTestId("import-check-finish"));
    expect(listCalls(fetchMock)).not.toContain(CONFIRM);

    await clickTestId("import-check-finish");
    await clickTestId("import-check-confirm");
    const sent = fetchMock.mock.calls.find(([input, init]) => `${init?.method} ${String(input)}` === CONFIRM)?.[1]?.body;
    expect(JSON.parse(String(sent))).toEqual({ versions: { ko: 3, en: 2 } });
    expect(handlers.onChanged).toHaveBeenCalledTimes(1);
    expect(Object.keys(window.localStorage).filter((key) => key.startsWith("smde.importChecks."))).toEqual([]); // 끝난 것의 표시는 남기지 않는다
    expect(findTestId<HTMLButtonElement>("import-check-finish").disabled).toBe(true); // 판이 다시 읽힐 때까지
  });

  it("does not ask when everything that must be checked was seen", async () => {
    const { fetchMock } = await mountBar();
    for (const index of [0, 1, 2]) await clickTestId(`import-check-mark-${index}`);
    await clickTestId("import-check-finish");
    expect(hasTestId("import-check-ask")).toBe(false);
    expect(listCalls(fetchMock)).toContain(CONFIRM);
  });

  it("stops and says why when the typing could not be saved first", async () => {
    const { fetchMock, handlers } = await mountBar({ prepared: { ok: false, failure: new Error("offline") } });
    for (const index of [0, 1, 2]) await clickTestId(`import-check-mark-${index}`);
    await clickTestId("import-check-finish");
    expect(readTestId("import-check-failure")).toContain(MESSAGES.en["error.network"]);
    expect(listCalls(fetchMock)).not.toContain(CONFIRM);
    expect(handlers.onChanged).not.toHaveBeenCalled();
  });

  it.each([
    ["was never opened", "{}", "The English text has not been opened - check it, then finish again"],
    ["changed since it was looked at", '{"en":3}', "The English text changed"],
  ])("says which language %s, with the way to look at it, and reads the revision again", async (_, versions, said) => {
    window.localStorage.setItem("smde.importChecks.1.dev.admin.41", `{"marks":[],"versions":${versions}}`);
    const { fetchMock, handlers } = await mountBar({ routes: { [CONFIRM]: () => json(409, { detail: { code: "version_conflict", current_version: 4, lang: "en" } }) } });
    for (const index of [0, 1, 2]) await clickTestId(`import-check-mark-${index}`);
    await clickTestId("import-check-finish");
    expect(readTestId("import-check-failure")).toContain(said);
    await clickTestId("import-check-open-unseen");
    expect(handlers.onOpenUnseen).toHaveBeenCalledWith("en");
    expect(handlers.onChanged).toHaveBeenCalledTimes(1);
    expect(listCalls(fetchMock).filter((call) => call === READ)).toHaveLength(2); // 목록의 자리도 다시 읽는다
    expect(findTestId<HTMLButtonElement>("import-check-finish").disabled).toBe(false);
  });

  it("says why and offers nothing to open when it was refused for another reason — someone imported again meanwhile", async () => {
    const { handlers } = await mountBar({ routes: { [CONFIRM]: () => json(409, { detail: { code: "import_changed" } }) } });
    for (const index of [0, 1, 2]) await clickTestId(`import-check-mark-${index}`);
    await clickTestId("import-check-finish");
    expect(readTestId("import-check-failure")).toBe(MESSAGES.en["rule.import_changed"]);
    expect(hasTestId("import-check-open-unseen")).toBe(false);
    expect(handlers.onChanged).toHaveBeenCalledTimes(1);
  });

  it("reads the revision and the list again on coming back to this tab — someone else may have finished or edited", async () => {
    const { fetchMock, handlers } = await mountBar();
    await returnToTab();
    expect(handlers.onChanged).toHaveBeenCalledTimes(1);
    expect(listCalls(fetchMock).filter((call) => call === READ)).toHaveLength(2);
  });

  it("does not let anyone finish a list that could not be read, and has no counts to copy", async () => {
    await mountBar({ routes: { [READ]: () => json(500, {}) } });
    expect(hasTestId("import-copy-counts")).toBe(false);
    expect(readTestId("import-check-error")).toContain(MESSAGES.en["status.500"]);
    expect(findTestId<HTMLButtonElement>("import-check-finish").disabled).toBe(true);
  });

  it("shows the list but no way to finish to someone who may not", async () => {
    await mountBar({ imported: { ...IMPORTED, actions: [] } });
    expect(hasTestId("import-check-finish")).toBe(false);
    expect(readTestId("import-check")).toContain(MESSAGES.en["imports.check.readonly"]);
    expect(hasTestId("import-check-go-0")).toBe(true);
  });
});
