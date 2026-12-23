// 판 목록 시험 — 작성자 넘기기 단추는 초안의 작성자(또는 관리자)에게만, 판 단추는 서버 actions대로, 검토 차수는 상태 옆 칩으로, 얼리기 앞의 "의견 보기"는 첫 의견으로.
import { describe, expect, it, vi } from "vitest";

import type { DocumentDetail, RevisionDetail } from "@/lib/api-documents";
import type { Me } from "@/lib/use-me";
import { clickTestId, hasTestId, installDomHarness, json, readTestId, renderUi, stubApi } from "@/test-utils/dom-harness";
import { makeAiState } from "@/test-utils/pair-fixtures";
import { makeThread } from "@/test-utils/review-fixtures";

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

describe("RevisionList — imported from Word", () => {
  const IMPORTED = { import_id: 41, is_confirmed: false, confirmed_by: null, confirmed_at: null, must_count: 1, has_file: true, print: null, actions: ["confirm" as const] };

  it("marks only a draft that still has to be compared with the original", async () => {
    await mountList([{ ...makeRevision(3, "draft"), imported: IMPORTED }, { ...makeRevision(2, "frozen"), imported: IMPORTED }, { ...makeRevision(1, "draft"), imported: { ...IMPORTED, is_confirmed: true } }], AUTHOR);
    expect([3, 2, 1].map((id) => hasTestId(`revision-imported-${id}`))).toEqual([true, false, false]);
  });

  it("goes to what must be checked when freezing is refused for it", async () => {
    stubApi({
      "GET /api/revisions/1/review/threads": () => json(200, { versions: { en: 1 }, threads: [] }),
      "GET /api/ai/revisions/1": () => json(200, makeAiState()), // 얼리기 앞에 읽는 번역 확인의 수 — 알릴 것이 없다
      "POST /api/revisions/1/freeze": () => json(409, { detail: { code: "checks_blocking", issues: [{ lang: "en", code: "import_not_confirmed", line: 0, args: {} }] } }),
    });
    const onOpenSource = vi.fn();
    await renderUi(<RevisionList document={makeDocument([{ ...makeRevision(1, "draft", ["freeze"]), imported: IMPORTED }])} me={AUTHOR} onChanged={vi.fn()} onOpenedNext={vi.fn()} onOpenSource={onOpenSource} />);
    await clickTestId("revision-action-freeze-1");
    await clickTestId("freeze-blocked-item-0");
    expect(onOpenSource).toHaveBeenCalledWith(1, { lang: "en", code: "import_not_confirmed", line: 0, args: {} });
  });
});

describe("RevisionList — review", () => {
  it("shows the round of a revision beside its status", async () => {
    const inReview = { ...makeRevision(2, "draft"), review: { round: { no: 3, state: "open" as const, due_on: null }, open_counts: { en: 1 } } };
    await mountList([inReview, makeRevision(1, "published")], AUTHOR);
    expect(readTestId("revision-round-2")).toBe("Review R3");
    expect(hasTestId("revision-round-1")).toBe(false);
  });

  it("goes to the first comment left open when freezing asks", async () => {
    const thread = makeThread(12, { lang: "en" });
    stubApi({ "GET /api/revisions/1/review/threads": () => json(200, { versions: { en: 1 }, threads: [thread, makeThread(13)] }) });
    const onOpenThread = vi.fn();
    await renderUi(<RevisionList document={makeDocument([makeRevision(1, "draft", ["freeze"])])} me={AUTHOR} onChanged={vi.fn()} onOpenedNext={vi.fn()} onOpenThread={onOpenThread} />);
    await clickTestId("revision-action-freeze-1");
    await clickTestId("freeze-open-threads-view");
    expect(onOpenThread).toHaveBeenCalledWith(1, thread);
  });
});
