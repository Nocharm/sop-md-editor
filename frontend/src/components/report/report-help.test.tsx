// 점검 보고서의 AI 도움 시험 — 눌러야 묻고, 수정안은 바뀐 조각만 보이고, 적용하면 확인 없이 그 글만 보내고 다시 점검한다. 그사이 글이 바뀌었으면 그렇게 말하고, 쓸 수 없는 언어면 적용 단추가 없고, 다녀와도 답이 남는다.
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { ReportHelp } from "@/lib/api-ai";
import type { DocLang } from "@/lib/api-documents";
import type { RevisionReport } from "@/lib/api-report";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";

import { ReportHelpPanel } from "./report-help";

installDomHarness();

const HELP: ReportHelp = {
  summary: { ko: "4장에 할 일이 몰려 있습니다.", en: "Most of the work is in chapter 4." },
  fixes: [{ block_id: "b-aaaa", lang: "en", hash: "en1", partner_hash: "ko1", note: { ko: "표에도 5분입니다.", en: "The table also says 5 minutes." }, before: ["Filter", "15 min"], texts: ["Filter", "5 min"] }],
  terms: [{ ko: "배지", en: ["medium", "media"], places: [{ block_id: "b-bbbb", en: "media", number: "3.1" }] }],
  failed: null,
};
const PLACE = { number: "4.1.2", names: { en: "Wetting", ko: "적시기" } };
const REPORT = {
  groups: [{ code: "pair_numbers", severity: "warn", count: 1, items: [{ lang: null, line: 1, args: {}, block_id: "b-aaaa", chapter: null, place: PLACE, en: null, ko: null, suspect: null }] }],
} as unknown as RevisionReport;
const ASK = "POST /api/ai/revisions/70/report";
const SAVE = "PUT /api/revisions/70/sources/en/blocks/b-aaaa/pieces";

let revision = 70;

beforeEach(() => {
  revision += 1; // 답은 탭에 남는다 — 시험마다 다른 개정으로
});

async function mount(routes: Parameters<typeof stubApi>[0], { report = REPORT, writable = ["en", "ko"] }: { report?: RevisionReport; writable?: DocLang[] } = {}) {
  const at = (route: string) => route.replace("/revisions/70/", `/revisions/${revision}/`);
  const fetchMock = stubApi(Object.fromEntries(Object.entries(routes).map(([route, answer]) => [at(route), answer])));
  const onChanged = vi.fn();
  await renderUi(<ReportHelpPanel documentId="3" revisionId={revision} report={report} writable={writable} onChanged={onChanged} />);
  return { fetchMock, onChanged };
}

async function ask() {
  await clickTestId("report-help-ask");
  await settle();
}

describe("ReportHelpPanel", () => {
  it("asks only when it is pressed, and shows the summary, the changed words and the split term", async () => {
    const { fetchMock } = await mount({ [ASK]: () => json(200, HELP) });
    expect(listCalls(fetchMock)).toEqual([]);
    await ask();
    expect(readTestId("report-help-summary")).toBe("Most of the work is in chapter 4.");
    const card = findTestId("report-fix-b-aaaa");
    expect(card.textContent).toContain("4.1.2 Wetting");
    expect([card.querySelector("del")?.textContent, card.querySelector("ins")?.textContent, card.textContent?.includes("Filter")]).toEqual(["15", "5", false]); // 그대로인 조각은 보이지 않는다
    expect(findTestId("report-term-배지").querySelector("a")?.getAttribute("href")).toBe(`/documents/3/revisions/${revision}/pairs?block=b-bbbb`);
  });

  it("writes a correction as it came when it is applied, then asks for a new check", async () => {
    const { fetchMock, onChanged } = await mount({ [ASK]: () => json(200, HELP), [SAVE]: () => json(200, { rows: [], changed: [], state: {} }) });
    await ask();
    await clickTestId("report-fix-apply-b-aaaa");
    await settle();
    const [, init] = fetchMock.mock.calls.find(([, request]) => request?.method === "PUT") ?? [];
    expect(JSON.parse(String(init?.body))).toEqual({ hash: "en1", partner_hash: "ko1", texts: ["Filter", "5 min"], confirm: false });
    expect([findTestId("report-fix-b-aaaa").dataset.state, onChanged.mock.calls.length]).toEqual(["solved", 1]);
  });

  it("still names the clause once the correction has taken the problem off the report", async () => {
    await mount({ [ASK]: () => json(200, HELP) });
    await ask();
    const again = await renderUi(<ReportHelpPanel documentId="3" revisionId={revision} report={{ groups: [] } as unknown as RevisionReport} writable={["en"]} onChanged={vi.fn()} />);
    const card = again.querySelector<HTMLElement>('[data-testid="report-fix-b-aaaa"]');
    expect([card?.dataset.state, card?.textContent?.includes("4.1.2 Wetting")]).toEqual(["solved", true]);
  });

  it("says when the text changed in the meantime, and writes nothing more", async () => {
    await mount({ [ASK]: () => json(200, HELP), [SAVE]: () => json(200, { rows: [], changed: ["b-aaaa"], state: {} }) });
    await ask();
    await clickTestId("report-fix-apply-b-aaaa");
    await settle();
    expect([findTestId("report-fix-b-aaaa").dataset.state, hasTestId("report-fix-apply-b-aaaa")]).toEqual(["changed", false]);
  });

  it("folds a correction whose problem is gone", async () => {
    await mount({ [ASK]: () => json(200, HELP) }, { report: { ...REPORT, groups: [] } });
    await ask();
    expect(findTestId("report-fix-b-aaaa").dataset.state).toBe("solved");
  });

  it("shows a correction to someone who cannot write that language without the button", async () => {
    await mount({ [ASK]: () => json(200, HELP) }, { writable: ["ko"] });
    await ask();
    expect([hasTestId("report-fix-b-aaaa"), hasTestId("report-fix-apply-b-aaaa")]).toEqual([true, false]);
  });

  it("says what is missing when one of the two answers did not come, and why when none did", async () => {
    await mount({ [ASK]: () => json(200, { ...HELP, terms: [], failed: "timeout" }) });
    await ask();
    expect(readTestId("report-help-partial")).toContain("Part of the answer is missing: ");
  });

  it("gives the reason and the button back when AI cannot be reached", async () => {
    await mount({ [ASK]: () => json(503, { detail: { code: "ai_unavailable", reason: "timeout" } }) });
    await ask();
    expect([hasTestId("report-help-error"), hasTestId("report-help-ask")]).toEqual([true, true]);
  });

  it("still has the answer after a visit to the editor", async () => {
    const { fetchMock } = await mount({ [ASK]: () => json(200, HELP) });
    await ask();
    const again = await renderUi(<ReportHelpPanel documentId="3" revisionId={revision} report={REPORT} writable={["en"]} onChanged={vi.fn()} />);
    expect([listCalls(fetchMock).length, again.querySelector('[data-testid="report-help-summary"]') !== null]).toEqual([1, true]);
  });
});
