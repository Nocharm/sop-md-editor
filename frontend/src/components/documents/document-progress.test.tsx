// 단계 줄과 지금 할 일 카드 시험 — 서버의 단계를 그대로 그리고, 단계마다 무엇을 하라고 하는지 · 앞에 놓는 단추, 할 수 없는 사람에게는 지금 모습만, EQUIS 다시 확인.
import { describe, expect, it, vi } from "vitest";

import type { EquisInfo, EquisMatch, RevisionDetail, RevisionStep } from "@/lib/api-documents";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";
import { makeAiState } from "@/test-utils/pair-fixtures";
import { makeThread } from "@/test-utils/review-fixtures";

import { DocumentProgress } from "./document-progress";

const router = vi.hoisted(() => ({ push: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => router }));

installDomHarness();

const KEYS = ["write", "review", "confirm", "register", "publish"] as const;

/** "done skipped done now todo" → 서버가 보내는 꼴 */
function makeSteps(states: string): RevisionStep[] {
  return states.split(" ").map((state, index) => ({ key: KEYS[index], state: state as RevisionStep["state"] }));
}

const EQUIS: EquisInfo = { number: "SOP-001", state: "found", title: "Gloves", department: "", current: null, next: null, retired: null, url: null, checked_at: "2025-12-20T09:00:00+09:00" };

function makeRevision(state: RevisionDetail["state"], steps: string, extra: Partial<RevisionDetail> = {}): RevisionDetail {
  const actions: Record<RevisionDetail["state"], RevisionDetail["actions"]> = { draft: ["freeze"], frozen: ["unfreeze", "publish"], published: ["open_next"] };
  return {
    id: 7, document: { id: 3, doc_no: "SOP-001", title: "Gloves", kind: "SOP" }, seq: 1, state, rev: "5.0", rule_set: { id: 1, version: 1 }, frozen_at: null, published_at: null, approved_on: null, effective_on: null,
    sources: [{ lang: "en", version: 1, author_login: "writer.one", author_name: "Writer One", updated_at: "2026-12-21T12:00:00+09:00", updated_by: "writer.one" }],
    actions: actions[state], steps: makeSteps(steps), addable_langs: [], review: { round: null, open_counts: { en: 0 }, closed_no: null }, imported: null, previous: null, next_rev: null, reimport: null, ...extra,
  };
}

async function mount(revision: RevisionDetail, onChanged = vi.fn()) {
  await renderUi(<DocumentProgress documentId={3} revision={revision} onChanged={onChanged} />);
  return onChanged;
}

function isPrimary(testId: string): boolean {
  return findTestId(testId).className.includes("bg-primary");
}

describe("DocumentProgress — the five steps", () => {
  it("draws the server's states with what is left behind at each step", async () => {
    await mount(makeRevision("frozen", "done done done now todo", { review: { round: null, open_counts: {}, closed_no: 2 } }));
    expect(KEYS.map((key) => findTestId(`step-${key}`).dataset.state)).toEqual(["done", "done", "done", "now", "todo"]);
    expect(readTestId("step-review")).toBe("ReviewR2 finished");
    expect(findTestId("step-register").getAttribute("aria-current")).toBe("step");
  });
});

describe("DocumentProgress — what to do now", () => {
  const WAITING: EquisMatch = { state: "in_progress", version: "5.0", status: "In Review", approved_on: null, effective_on: null };
  const APPROVED: EquisMatch = { state: "current", version: "5.0", status: "Effective", approved_on: "2026-12-23", effective_on: "2027-01-04" };
  const IMPORTED = { import_id: 41, is_confirmed: false, confirmed_by: null, confirmed_at: null, must_count: 1, has_file: true, print: null, actions: ["confirm" as const] };

  it.each<[string, RevisionDetail, string]>([
    ["write", makeRevision("draft", "now todo todo todo todo"), "/documents/3/revisions/7"],
    ["check-word", makeRevision("draft", "now todo todo todo todo", { imported: IMPORTED }), "/documents/3/revisions/7?import=check"],
    ["review", makeRevision("draft", "done now todo todo todo", { review: { round: { no: 1, state: "open", due_on: null }, open_counts: { en: 1, ko: 2 }, closed_no: null } }), "/documents/3/revisions/7/review"],
  ])("a draft at %s leads to the text first, and to confirming second", async (step, revision, href) => {
    await mount(revision);
    expect(findTestId("next-step").dataset.step).toBe(step);
    expect(findTestId("next-step-open").getAttribute("href")).toBe(href);
    expect([isPrimary("next-step-open"), isPrimary("revision-action-freeze"), hasTestId("pdf-download")]).toEqual([true, false, false]);
    if (step === "review") expect([readTestId("next-step-open"), readTestId("next-step")]).toEqual(["Read the comments", expect.stringContaining("Open comments: 3")]);
  });

  it("puts confirming first after the review is closed", async () => {
    await mount(makeRevision("draft", "done done now todo todo"));
    expect([isPrimary("next-step-open"), isPrimary("revision-action-freeze")]).toEqual([false, true]);
  });

  it("asks to upload the PDF after confirming", async () => {
    stubApi({ "GET /api/me": () => json(200, { login_id: "writer.one", equis_url: "http://equis.test/ui/" }) });
    await mount(makeRevision("frozen", "done skipped done now todo", { equis: EQUIS }));
    expect(readTestId("next-step")).toContain("Upload the PDF to EQUIS");
    expect(hasTestId("pdf-download") && isPrimary("revision-action-publish")).toBe(true);
    expect(readTestId("equis-delay")).toBe("EQUIS results can be up to two days late");
    expect(findTestId("equis-open-app").getAttribute("href")).toBe("http://equis.test/ui/"); // 아직 등록되지 않았으면 첫 화면
  });

  it("asks to wait while EQUIS has it under way, and opens that document there", async () => {
    await mount(makeRevision("frozen", "done skipped done now todo", { equis: { ...EQUIS, url: "http://equis.test/doc/7" }, equis_match: WAITING }));
    expect(readTestId("next-step")).toContain("EQUIS 5.0 In Review");
    expect(findTestId("equis-open-app").getAttribute("href")).toBe("http://equis.test/doc/7");
    expect(isPrimary("revision-action-publish")).toBe(false);
  });

  it("asks to mark it as published, with the dates EQUIS gave", async () => {
    await mount(makeRevision("frozen", "done skipped done done now", { equis: EQUIS, equis_match: APPROVED }));
    for (const fact of ["EQUIS 5.0 Effective", "Approved 2026-12-23", "Effective 2027-01-04"]) expect(readTestId("next-step")).toContain(fact);
    expect([hasTestId("equis-recheck"), hasTestId("equis-delay")]).toEqual([false, false]);
  });

  it("tells a person who cannot act only what is going on", async () => {
    await mount(makeRevision("draft", "now todo todo todo todo", { actions: [] }));
    expect(readTestId("next-step")).toContain("This revision is being written");
    expect([hasTestId("revision-action-freeze"), isPrimary("next-step-open")]).toEqual([false, false]);
  });

  it("offers the next revision when everything is done", async () => {
    await mount(makeRevision("published", "done done done done done"));
    expect(readTestId("next-step")).toContain("This revision is published");
    expect(hasTestId("revision-action-open_next") && !isPrimary("revision-action-open_next")).toBe(true);
  });
});

describe("DocumentProgress — asking EQUIS again", () => {
  it("asks EQUIS itself, reads the revision again and says so", async () => {
    const fetchMock = stubApi({ "GET /api/equis/lookup?number=SOP-001&fresh=true": () => json(200, { ...EQUIS, next_rev: null }) });
    const onChanged = await mount(makeRevision("frozen", "done skipped done now todo", { equis: EQUIS }));
    expect(readTestId("equis-recheck-status")).toBe("Checked 2025-12-20");
    await clickTestId("equis-recheck");
    expect(listCalls(fetchMock).filter((call) => call.includes("/api/equis/"))).toHaveLength(1);
    expect(onChanged).toHaveBeenCalledTimes(1);
    expect(readTestId("equis-recheck-status")).toContain("Checked just now");
  });

  it("says when EQUIS does not answer", async () => {
    stubApi({ "GET /api/equis/lookup?number=SOP-001&fresh=true": () => json(503, { detail: { code: "equis_not_configured" } }) });
    await mount(makeRevision("frozen", "done skipped done now todo", { equis: EQUIS }));
    await clickTestId("equis-recheck");
    expect(readTestId("equis-recheck-status")).toContain("did not answer");
  });
});

describe("DocumentProgress — confirming from here", () => {
  it("goes to the first comment left open when confirming asks", async () => {
    const thread = makeThread(12, { lang: "en" });
    stubApi({ "GET /api/revisions/7/review/threads": () => json(200, { versions: { en: 1 }, threads: [thread, makeThread(13)] }), "GET /api/ai/revisions/7": () => json(200, makeAiState()) });
    await mount(makeRevision("draft", "done done now todo todo"));
    await clickTestId("revision-action-freeze");
    await settle();
    await clickTestId("freeze-open-threads-view");
    expect(router.push).toHaveBeenCalledWith("/documents/3/revisions/7?lang=en&thread=12");
  });
});
