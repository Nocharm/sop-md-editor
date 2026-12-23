// 개정 이력 시험 — 작성자 넘기기 단추는 초안의 작성자(또는 관리자)에게만, 언제 무엇이 됐는지와 EQUIS의 어느 버전인지, 검토 차수는 상태 옆 칩으로.
import { describe, expect, it, vi } from "vitest";

import type { DocumentDetail, RevisionDetail } from "@/lib/api-documents";
import type { Me } from "@/lib/use-me";
import { findTestId, hasTestId, installDomHarness, readTestId, renderUi } from "@/test-utils/dom-harness";

import { RevisionList } from "./revision-list";

installDomHarness();

function makeRevision(id: number, state: RevisionDetail["state"], actions: RevisionDetail["actions"] = []): RevisionDetail {
  return {
    id,
    document: { id: 3, doc_no: "SOP-001", title: "Gloves", kind: "SOP" },
    seq: id,
    state,
    rev: String(id),
    rule_set: { id: 1, version: 1 },
    frozen_at: null,
    published_at: null,
    approved_on: null,
    effective_on: null,
    sources: [{ lang: "en", version: 1, author_login: "writer.one", author_name: "Writer One", updated_at: "2026-12-21T12:00:00+09:00", updated_by: "writer.one" }],
    actions,
    steps: [],
    addable_langs: [],
    review: { round: null, open_counts: {}, closed_no: null },
    imported: null,
    previous: null,
    next_rev: null,
    reimport: null,
  };
}

function makeDocument(revisions: RevisionDetail[]): DocumentDetail {
  return { id: 3, doc_no: "SOP-001", title: "Gloves", kind: "SOP", dept_code: null, created_by: "writer.one", created_at: "2026-12-01T09:00:00+09:00", revisions };
}

const AUTHOR = { login_id: "writer.one", is_sysadmin: false } as Me;
const ADMIN = { login_id: "dev.admin", is_sysadmin: true } as Me;

async function mountList(revisions: RevisionDetail[], me: Me) {
  await renderUi(<RevisionList document={makeDocument(revisions)} me={me} onChanged={vi.fn()} />);
}

describe("RevisionList — author change", () => {
  it("shows the button only on a draft, and only to the author or an administrator", async () => {
    await mountList([makeRevision(3, "published"), makeRevision(2, "frozen"), makeRevision(1, "draft")], AUTHOR);
    expect(hasTestId("author-change-1-en")).toBe(true);
    expect(hasTestId("author-change-2-en")).toBe(false);
    expect(hasTestId("author-change-3-en")).toBe(false);
  });

  it("lets an administrator hand over a draft but not a frozen revision", async () => {
    await mountList([makeRevision(2, "frozen"), makeRevision(1, "draft")], ADMIN);
    expect(hasTestId("author-change-1-en")).toBe(true);
    expect(hasTestId("author-change-2-en")).toBe(false);
  });
});

describe("RevisionList — what happened when", () => {
  it("shows the dates that go with each status, and which revision EQUIS has in use", async () => {
    const published = { ...makeRevision(1, "published"), approved_on: "2025-02-20", effective_on: "2025-03-02", equis_match: { state: "current" as const, version: "1.0", status: "Effective", approved_on: null, effective_on: null } };
    const confirmed = { ...makeRevision(2, "frozen"), frozen_at: "2025-12-20T10:00:00+09:00", equis_match: { state: "in_progress" as const, version: "2.0", status: "In Review", approved_on: null, effective_on: null } };
    await mountList([confirmed, published], AUTHOR);
    expect(readTestId("revision-dates-2")).toBe("2025-12-20"); // 무엇을 한 때인지는 곁의 상태가 말한다
    expect(readTestId("revision-dates-1")).toBe("Approved 2025-02-20Effective 2025-03-02");
    expect(readTestId("revision-equis-1")).toBe("In use in EQUIS");
    expect(readTestId("revision-equis-2")).toBe("EQUIS: In Review");
  });

  it("opens each language from its name", async () => {
    await mountList([makeRevision(1, "published")], AUTHOR);
    expect(findTestId("revision-open-1").getAttribute("href")).toBe("/documents/3/revisions/1");
    expect(findTestId("revision-open-1-en").getAttribute("href")).toBe("/documents/3/revisions/1?lang=en");
  });
});

describe("RevisionList — imported from Word", () => {
  const IMPORTED = { import_id: 41, is_confirmed: false, confirmed_by: null, confirmed_at: null, must_count: 1, has_file: true, print: null, actions: ["confirm" as const] };

  it("marks only a draft that still has to be compared with the original", async () => {
    await mountList([{ ...makeRevision(3, "draft"), imported: IMPORTED }, { ...makeRevision(2, "frozen"), imported: IMPORTED }, { ...makeRevision(1, "draft"), imported: { ...IMPORTED, is_confirmed: true } }], AUTHOR);
    expect([3, 2, 1].map((id) => hasTestId(`revision-imported-${id}`))).toEqual([true, false, false]);
  });
});

describe("RevisionList — review", () => {
  it("shows the round of a revision beside its status", async () => {
    const inReview = { ...makeRevision(2, "draft"), review: { round: { no: 3, state: "open" as const, due_on: null }, open_counts: { en: 1 }, closed_no: null } };
    await mountList([inReview, makeRevision(1, "published")], AUTHOR);
    expect(readTestId("revision-round-2")).toBe("Review R3");
    expect(hasTestId("revision-round-1")).toBe(false);
  });
});
