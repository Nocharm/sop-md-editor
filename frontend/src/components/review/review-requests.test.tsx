// 홈 "검토 요청" 시험 — 있으면 줄마다 문서 · 차수 · 마감(지났으면 경고)과 검토 화면 고리, 없으면 아무것도 없고, 못 읽으면 까닭 한 줄.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { AssignedView } from "@/lib/api-review";
import { MESSAGES } from "@/lib/i18n-messages";
import { findTestId, hasTestId, installDomHarness, json, readTestId, renderUi, stubApi } from "@/test-utils/dom-harness";
import { WRITER } from "@/test-utils/review-fixtures";

import { ReviewRequests } from "./review-requests";

installDomHarness();

const ASSIGNED = "GET /api/review/assigned";

function makeRequest(revisionId: number, dueOn: string, extra: Partial<AssignedView> = {}): AssignedView {
  return {
    revision_id: revisionId,
    document: { id: 9, doc_no: "SOP-QA-001", title: "칭량 SOP", kind: "SOP" },
    seq: 1,
    rev: "4",
    langs: ["en", "ko"],
    round: { id: revisionId * 10, no: 1, due_on: dueOn, sent_at: "2026-12-20T09:00:00+09:00" },
    requested_by: WRITER,
    done_at: null,
    ...extra,
  };
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-22T15:00:00+09:00"));
});

afterEach(() => {
  vi.useRealTimers();
});

describe("ReviewRequests", () => {
  it("lists what I was asked to review, with the days left, in the screen's language", async () => {
    window.localStorage.setItem("smde.lang", "ko");
    stubApi({
      [ASSIGNED]: () =>
        json(200, [
          makeRequest(5, "2026-12-30"),
          makeRequest(6, "2026-12-20", { langs: ["en"], document: { id: 10, doc_no: null, title: "세척 WI", kind: "WI" } }),
          makeRequest(7, "2026-12-22", { done_at: "2026-12-21T10:00:00+09:00" }),
        ]),
    });
    await renderUi(<ReviewRequests />);

    const [first, late, done] = [5, 6, 7].map((id) => findTestId(`review-request-${id}`));
    expect(first.getAttribute("href")).toBe("/documents/9/revisions/5/review?lang=ko");
    expect(first.parentElement?.textContent).toBe("칭량 SOPSOP-QA-001Rev. 4 · R1정민서 님이 요청12-30까지 · 8일 남음");
    expect(late.getAttribute("href")).toBe("/documents/10/revisions/6/review?lang=en");
    expect(late.parentElement?.textContent).toContain("12-20까지 · 2일 지남");
    expect(late.parentElement?.querySelector(".text-warn")?.textContent).toBe("12-20까지 · 2일 지남");
    expect(done.dataset.done).toBe("true");
    expect(done.parentElement?.textContent).toContain("검토 완료오늘까지");
  });

  it("takes no room when nothing is asked of me", async () => {
    stubApi({ [ASSIGNED]: () => json(200, []) });
    await renderUi(<ReviewRequests />);
    expect(hasTestId("review-requests")).toBe(false);
    expect(hasTestId("review-requests-error")).toBe(false);
  });

  it("says why it could not be read", async () => {
    stubApi({ [ASSIGNED]: () => json(500, { detail: "boom" }) });
    await renderUi(<ReviewRequests />);
    expect(readTestId("review-requests-error")).toContain(MESSAGES.en["status.500"]);
  });
});
