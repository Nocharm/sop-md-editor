// 판 목록 시험 — 작성자 넘기기 단추는 초안의 작성자(또는 관리자)에게만, 판 단추는 서버 actions대로.
import { describe, expect, it, vi } from "vitest";

import type { DocumentDetail, RevisionDetail } from "@/lib/api-documents";
import type { Me } from "@/lib/use-me";
import { hasTestId, renderUi, installDomHarness } from "@/test-utils/dom-harness";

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
    addable_langs: [],
    review: { round: null, open_counts: {} },
  };
}

function makeDocument(revisions: RevisionDetail[]): DocumentDetail {
  return { id: 3, doc_no: "SOP-001", title: "Gloves", kind: "SOP", dept_code: null, created_by: "writer.one", created_at: "2026-12-01T09:00:00+09:00", revisions };
}

const AUTHOR = { login_id: "writer.one", is_sysadmin: false } as Me;
const ADMIN = { login_id: "dev.admin", is_sysadmin: true } as Me;

async function mountList(revisions: RevisionDetail[], me: Me) {
  await renderUi(<RevisionList document={makeDocument(revisions)} me={me} onChanged={vi.fn()} onOpenedNext={vi.fn()} />);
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

describe("RevisionList — revision buttons", () => {
  it("draws the server's actions per revision", async () => {
    await mountList([makeRevision(2, "published", ["open_next"]), makeRevision(1, "published")], AUTHOR);
    expect(hasTestId("revision-action-open_next-2")).toBe(true);
    expect(hasTestId("revision-action-open_next-1")).toBe(false);
  });
});
