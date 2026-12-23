// 점검 보고서 화면 시험 — 머리의 한 줄과 수, 장을 눌러 거르기, 두 언어의 글과 칠한 곳 · 없는 번역, 두 언어의 같은 일은 한 줄에, 처음 다섯만 보이고 더 보기, 번역 제안은 자동 번역이 켜졌을 때만, "문제없음"으로 닫으면 다시 점검.
import { describe, expect, it, vi } from "vitest";

import type { ReportItem, RevisionReport } from "@/lib/api-report";
import { MESSAGES } from "@/lib/i18n-messages";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";

import ReportPage from "./page";

const router = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router, useParams: () => ({ id: "3", rid: "7" }) }));

installDomHarness();

function makeItem(change: Partial<ReportItem> = {}): ReportItem {
  return { lang: null, line: 3, args: {}, block_id: "b-aaaa", chapter: "b-ch02", place: { number: "2.1", names: { en: "Rinse", ko: "헹굼" } }, en: { line: 4, text: "Within 30 minutes.", marks: [[7, 9]] }, ko: { line: 5, text: "20분 안에.", marks: [[0, 2]] }, suspect: null, ...change };
}

const REPORT: RevisionReport = {
  made_at: "2026-12-23T20:55:00+09:00",
  versions: { en: 3, ko: 4 },
  counts: { block: 7, warn: 1, suspect: 1 },
  pairs: { total: 20, both: 13 },
  chapters: [
    { id: "b-ch01", number: "1", names: { en: "Purpose", ko: "목적" }, block: 0, warn: 0, suspect: 0 },
    { id: "b-ch02", number: "2", names: { en: "Steps", ko: "절차" }, block: 7, warn: 1, suspect: 0 },
    { id: "b-ch03", number: "3", names: { en: "Records", ko: "기록" }, block: 0, warn: 0, suspect: 1 },
  ],
  groups: [
    { code: "pair_missing", severity: "block", count: 7, items: Array.from({ length: 7 }, (_, index) => makeItem({ block_id: `b-mis${index}`, args: { lang: "ko", text: "x" }, en: null })) },
    { code: "pair_numbers", severity: "warn", count: 1, items: [makeItem()] },
    { code: "ai_suspect", severity: "suspect", count: 1, items: [makeItem({ chapter: "b-ch03", suspect: { id: 12, note_en: "Different valve.", note_ko: "밸브가 다르다." } })] },
  ],
};
const REVISION = { id: 7, document: { id: 3, doc_no: "SOP-1", title: "Tank", kind: "SOP" }, seq: 1, state: "draft", rev: "1.0", sources: [{ lang: "ko" }, { lang: "en" }], addable_langs: [] };
const AI = { is_on: true, can_check: true, drafts: [{ lang: "en", blocks: 7, batches: [] }], check: { seen: 1, suspects: 1, unseen: 0, skipped: {}, batches: [] } };

async function mount(routes: Parameters<typeof stubApi>[0] = {}) {
  const fetchMock = stubApi({ "GET /api/revisions/7": () => json(200, REVISION), "GET /api/revisions/7/report": () => json(200, REPORT), "GET /api/ai/revisions/7": () => json(200, AI), ...routes });
  await renderUi(<ReportPage />);
  await settle();
  return fetchMock;
}

const isShown = (id: string) => !findTestId(id).className.split(" ").includes("hidden");

describe("ReportPage", () => {
  it("says what is left and shows both texts with the difference marked", async () => {
    await mount();
    expect(findTestId("report-summary").dataset.headline).toBe("blocked");
    expect(findTestId("report-summary").textContent).toContain("Resolve 7 errors to confirm this revision");
    expect(findTestId("report-summary").textContent).toContain("13 of 20 paragraphs are in both languages");
    expect([readTestId("report-count-block"), readTestId("report-count-warn"), readTestId("report-count-suspect")]).toEqual(["7", "1", "1"]);
    const cell = findTestId<HTMLAnchorElement>("report-cell-pair_numbers-0-en");
    expect([cell.querySelector("mark")?.textContent, cell.getAttribute("href")]).toEqual(["30", "/documents/3/revisions/7?lang=en&line=4"]);
    const missing = findTestId<HTMLAnchorElement>("report-cell-pair_missing-0-en");
    expect([missing.textContent?.startsWith("No translation"), missing.getAttribute("href")]).toEqual([true, "/documents/3/revisions/7/pairs?block=b-mis0"]);
  });

  it("shows five of a group until asked for the rest", async () => {
    await mount();
    expect([isShown("report-item-pair_missing-4"), isShown("report-item-pair_missing-5")]).toEqual([true, false]); // 인쇄에는 모두 나오게 그려 두고 숨긴다
    await clickTestId("report-more-pair_missing");
    expect(isShown("report-item-pair_missing-6")).toBe(true);
    expect(hasTestId("report-more-pair_missing")).toBe(false);
  });

  it("narrows the groups to the chapter that was pressed, and back", async () => {
    await mount();
    expect(hasTestId("report-chapter-b-ch01")).toBe(false); // 볼 것이 없는 장
    expect(readTestId("report-chapter-b-ch02")).toBe("2 Steps8");
    await clickTestId("report-chapter-b-ch03");
    expect([hasTestId("report-group-ai_suspect"), hasTestId("report-group-pair_missing"), findTestId("report-chapter-b-ch03").getAttribute("aria-pressed")]).toEqual([true, false, "true"]);
    await clickTestId("report-chapter-b-ch03"); // 다시 누르면 모두
    expect(hasTestId("report-group-pair_missing")).toBe(true);
  });

  it("puts the same finding of both languages in one row, and says the reason where the text does not", async () => {
    const extra = (lang: "en" | "ko") => makeItem({ lang, args: { name: "References" }, block_id: "b-ref" });
    const noNumber = makeItem({ block_id: null, chapter: null, place: { number: "", names: {} }, en: null, ko: null });
    const groups = [{ code: "freeze_doc_no", severity: "block" as const, count: 1, items: [noNumber] }, { code: "section_extra", severity: "warn" as const, count: 2, items: [extra("en"), extra("ko")] }];
    await mount({ "GET /api/revisions/7/report": () => json(200, { ...REPORT, groups }) });
    expect([hasTestId("report-item-section_extra-0"), hasTestId("report-item-section_extra-1")]).toEqual([true, false]);
    expect([readTestId("report-fix-section_extra-0-en"), readTestId("report-fix-section_extra-0-ko")]).toEqual(["Within 30 minutes.Fix", "20분 안에.Fix"]);
    expect(findTestId("report-fix-freeze_doc_no-0").textContent).toContain(MESSAGES.en["check.freeze_doc_no"]);
  });

  it.each([[true], [false]])("offers drafts only while AI is on (%s)", async (isOn) => {
    await mount({ "GET /api/ai/revisions/7": () => json(200, { ...AI, is_on: isOn }) });
    expect(hasTestId("report-make-drafts-pair_missing")).toBe(isOn);
  });

  it("closes a doubt and checks again", async () => {
    const fetchMock = await mount({ "PATCH /api/ai/pair-checks/12": () => json(200, { rows: [], state: AI }) });
    expect(findTestId("report-group-ai_suspect").textContent).toContain("Different valve.");
    await clickTestId("report-dismiss-12");
    await settle();
    expect(listCalls(fetchMock).filter((call) => call.endsWith("/report") || call.startsWith("PATCH"))).toEqual(["GET /api/revisions/7/report", "PATCH /api/ai/pair-checks/12", "GET /api/revisions/7/report"]);
  });

  it("keeps the report in sight when checking again fails", async () => {
    const answers = [json(200, REPORT), json(503, {})];
    await mount({ "GET /api/revisions/7/report": () => answers.shift() ?? json(503, {}) });
    await clickTestId("report-reload");
    await settle();
    expect([hasTestId("report-error"), hasTestId("report-summary")]).toEqual([true, true]);
  });
});
