// 문서 화면 시험 — 얼리기의 답이 끊기거나 이미 얼었다고 거절되면 판 목록을 다시 읽어 얼린 판을 보이고(지난 까닭은 거둔다), 다시 읽기마저 끊겨도 목록과 쓰던 사유가 남아 닿을 때까지 다시 읽는다.
import { act } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { DocumentDetail, RevisionDetail } from "@/lib/api-documents";
import { REREAD_RETRY_MS } from "@/lib/use-kept-resource";
import { makeAiState } from "@/test-utils/pair-fixtures";
import { changeValue, clickTestId, findTestId, hasTestId, installDomHarness, json, renderUi, settle, stubApi } from "@/test-utils/dom-harness";

import DocumentPage from "./page";

const push = vi.hoisted(() => vi.fn());
vi.mock("next/navigation", () => ({ useParams: () => ({ id: "3" }), useRouter: () => ({ push }) }));

installDomHarness();

afterEach(() => {
  vi.useRealTimers();
});

const DOCUMENT = "GET /api/documents/3";
const ME = { login_id: "writer.one", name: "Writer One", korean_name: "", department: "", is_sysadmin: false, auth_mode: "dev" };

function makeDocument(state: RevisionDetail["state"]): DocumentDetail {
  const revision: RevisionDetail = {
    id: 7,
    document: { id: 3, doc_no: "SOP-001", title: "Gloves", kind: "SOP" },
    seq: 1,
    state,
    rev: "1",
    rule_set: { id: 1, version: 1 },
    frozen_at: null,
    published_at: null,
    approved_on: null,
    effective_on: null,
    sources: [{ lang: "en", version: 1, author_login: "writer.one", author_name: "Writer One", updated_at: "2026-12-21T12:00:00+09:00", updated_by: "writer.one" }],
    actions: state === "draft" ? ["freeze"] : ["unfreeze", "publish"],
    steps: [],
    addable_langs: [],
    review: { round: null, open_counts: {}, closed_no: null },
    imported: null,
    previous: null,
    next_rev: null,
    reimport: null,
  };
  return { id: 3, doc_no: "SOP-001", title: "Gloves", kind: "SOP", dept_code: null, created_by: "writer.one", created_at: "2026-12-01T09:00:00+09:00", revisions: [revision] };
}

describe("DocumentPage — when the list is behind the server", () => {
  it.each<[string, () => Response]>([
    [
      "only the answer of the freeze is lost",
      () => {
        throw new TypeError("network down");
      },
    ],
    ["someone froze it first", () => json(409, { detail: { code: "revision_not_draft" } })],
  ])("shows the frozen revision, without the reason of the try before: %s", async (_, answer) => {
    let state: RevisionDetail["state"] = "draft";
    stubApi({
      "GET /api/me": () => json(200, ME),
      [DOCUMENT]: () => json(200, makeDocument(state)),
      "GET /api/ai/revisions/7": () => json(200, makeAiState()),
      "GET /api/revisions/7/review/threads": () => json(200, { versions: { en: 1 }, threads: [] }),
      "POST /api/revisions/7/freeze": () => {
        state = "frozen";
        return answer();
      },
    });
    await renderUi(<DocumentPage />);
    await clickTestId("revision-action-freeze");
    expect(findTestId("revision-state-7").dataset.state).toBe("frozen");
    expect(hasTestId("revision-action-publish")).toBe(true);
    expect(hasTestId("revision-action-note")).toBe(false);
  });

  it("keeps the list and the reason being written when it cannot be read again either, until the server is back", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    let isDown = false;
    let state: RevisionDetail["state"] = "frozen";
    stubApi({
      "GET /api/me": () => json(200, ME),
      [DOCUMENT]: () => (isDown ? json(502, {}) : json(200, makeDocument(state))),
      "POST /api/revisions/7/unfreeze": () => {
        isDown = true;
        state = "draft";
        throw new TypeError("network down");
      },
    });
    await renderUi(<DocumentPage />);
    await clickTestId("revision-more");
    await clickTestId("revision-action-unfreeze");
    await changeValue("unfreeze-reason", "6.2절 오타");
    await clickTestId("unfreeze-confirm");
    expect(hasTestId("document-error")).toBe(true);
    expect(findTestId<HTMLTextAreaElement>("unfreeze-reason").value).toBe("6.2절 오타");

    isDown = false;
    await act(async () => vi.advanceTimersByTimeAsync(REREAD_RETRY_MS));
    await settle();
    expect(hasTestId("document-error")).toBe(false);
    expect(findTestId("revision-state-7").dataset.state).toBe("draft");
    expect(hasTestId("unfreeze-dialog")).toBe(false); // 이미 풀렸다
  });
});

describe("DocumentPage — a draft from Word", () => {
  it("opens the revision with what must be checked when freezing is refused for it", async () => {
    stubApi({
      "GET /api/me": () => json(200, ME),
      [DOCUMENT]: () => json(200, makeDocument("draft")),
      "GET /api/ai/revisions/7": () => json(200, makeAiState()), // 얼리기 앞에 읽는 번역 확인의 수 — 알릴 것이 없다
      "GET /api/revisions/7/review/threads": () => json(200, { versions: { en: 1 }, threads: [] }),
      "POST /api/revisions/7/freeze": () => json(409, { detail: { code: "checks_blocking", issues: [{ lang: "en", code: "import_not_confirmed", line: 0, args: {} }] } }),
    });
    await renderUi(<DocumentPage />);
    await clickTestId("revision-action-freeze");
    await clickTestId("freeze-blocked-item-0");
    expect(push).toHaveBeenCalledWith("/documents/3/revisions/7?import=check");
  });
});
