// 메일 칸 시험 — 켜짐 · 꺼짐(빠진 env · 설정 문제 · 단추 꺼짐), 최근 7일의 수, 줄마다의 사람 · 문서 · 결과 칩과 까닭, 시험 메일이 sent가 될 때까지 다시 읽기, 다시 보내기, 서버 거절 문구.
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { MailList, MailRow } from "@/lib/api-admin";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, stubApi } from "@/test-utils/dom-harness";

import { MailTab } from "./mail-tab";

installDomHarness();

function makeRow(id: number, over: Partial<MailRow> = {}): MailRow {
  return { id, kind: "review_request", to_login: "qa.member", to: { login_id: "qa.member", name: "", korean_name: "", department: "", korean_dept: "" }, subject: "[SOP] Review request", about: "Weighing SOP", document: null, state: "sent", attempts: 1, last_error: null, created_at: "2026-12-22T09:00:00+09:00", sent_at: "2026-12-22T09:00:05+09:00", next_attempt_at: null, can_retry: false, ...over };
}

function makeList(over: Partial<MailList> = {}): MailList {
  return { configured: true, missing: [], problems: [], max_attempts: 5, week: { sent: 0, failed: 0, daily: [0, 0, 0, 0, 0, 0, 0], last_sent_at: null }, mails: [], ...over };
}

const LIST = "GET /api/admin/mail?limit=50";

async function advance(ms: number): Promise<void> {
  await act(async () => {
    vi.advanceTimersByTime(ms);
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

describe("MailTab", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] }); // setTimeout stays real — renderUi's settle waits on it
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("says mail is on, with no missing line and the test button enabled", async () => {
    stubApi({ [LIST]: () => json(200, makeList({ mails: [makeRow(2, { kind: "test", subject: "Mail test" })] })) });
    await renderUi(<MailTab />);
    expect(findTestId("mail-state").getAttribute("data-configured")).toBe("true");
    expect(hasTestId("mail-missing")).toBe(false);
    expect(findTestId<HTMLButtonElement>("mail-test-run").disabled).toBe(false);
    const row = findTestId("mail-row-2");
    expect(row.getAttribute("data-state")).toBe("sent");
    expect(row.getAttribute("data-kind")).toBe("test");
    expect(row.textContent).toContain("Test");
    expect(row.textContent).toContain("qa.member");
    expect(hasTestId("mail-retry-2")).toBe(false);
  });

  it("names the missing env, explains each setting problem and turns every button off when mail is off", async () => {
    stubApi({
      [LIST]: () =>
        json(200, makeList({ configured: false, missing: ["SMTP_HOST", "APP_PUBLIC_URL"], problems: ["bad_security", "brand_new_code"], mails: [makeRow(3, { can_retry: true, state: "skipped", last_error: "not_configured" })] })),
    });
    await renderUi(<MailTab />);
    expect(findTestId("mail-state").getAttribute("data-configured")).toBe("false");
    expect(readTestId("mail-missing")).toContain("SMTP_HOST, APP_PUBLIC_URL");
    expect(readTestId("mail-problem-bad_security")).toContain("SMTP_SECURITY");
    expect(readTestId("mail-problem-brand_new_code")).toBe("brand_new_code"); // a code the screen does not know is shown as sent
    expect(findTestId<HTMLButtonElement>("mail-test-run").disabled).toBe(true);
    expect(findTestId<HTMLButtonElement>("mail-retry-3").disabled).toBe(true);
    expect(readTestId("mail-row-3")).toContain("not_configured"); // the reason is shown as the server wrote it
  });

  it("shows the week in numbers and bars, and red only when something failed", async () => {
    const week = { sent: 12, failed: 0, daily: [1, 2, 0, 3, 2, 0, 4], last_sent_at: "2025-12-22T22:53:00+09:00" };
    const answers = [makeList({ week }), makeList({ week: { ...week, failed: 2 } })];
    stubApi({ [LIST]: () => json(200, answers.shift()), "POST /api/admin/mail/test": () => json(202, { id: 1, state: "queued" }) });
    await renderUi(<MailTab />);
    expect([readTestId("mail-week"), readTestId("mail-failed"), findTestId("mail-last").title]).toEqual(["12 mails", "0", "2025-12-22 22:53"]);
    expect(findTestId("admin-mail").querySelector("[role=img]")?.getAttribute("aria-label")).toBe("Mails sent each day for 7 days: 1 · 2 · 0 · 3 · 2 · 0 · 4");
    expect(findTestId("mail-failed").className).not.toContain("text-danger");
    await clickTestId("mail-test-run"); // 다시 읽는다
    expect([readTestId("mail-failed"), findTestId("mail-failed").className]).toEqual(["2", "text-danger"]);
  });

  it("names the person and leads to the document; without one it says what the subject says", async () => {
    const to = { login_id: "qa.member", name: "QA Member", korean_name: "품질담당", department: "QA Team 1", korean_dept: "품질보증1팀" };
    stubApi({
      [LIST]: () =>
        json(200, makeList({ mails: [makeRow(4, { to, document: { id: 41, doc_no: "SOP-IMP-0101", title: "합성 탱크 운전" } }), makeRow(3, { about: "번호 없는 문서" }), makeRow(2, { kind: "test", about: "[SOP MD Editor] Mail test" }), makeRow(1, { kind: "brand_new" })] })),
    });
    await renderUi(<MailTab />);
    expect(readTestId("mail-row-4")).toContain("Review requestQA MemberQA Team 1합성 탱크 운전SOP-IMP-0101Sent");
    expect(findTestId("mail-document-4").getAttribute("href")).toBe("/documents/41");
    expect(readTestId("mail-row-3")).toContain("qa.member번호 없는 문서");
    expect(readTestId("mail-row-2")).toContain("qa.member-Sent"); // 시험 메일은 문서 이야기가 아니다
    expect(readTestId("mail-row-1")).toContain("brand_new");
  });

  it("tells a first try from a later one, and gives the reason in words where it has them", async () => {
    const rows = [
      makeRow(5, { state: "queued", attempts: 2, last_error: "SMTPConnectError" }),
      makeRow(4, { state: "failed", attempts: 5, last_error: "SMTPRecipientsRefused 550" }),
      makeRow(3, { state: "skipped", attempts: 0, last_error: "mail_off" }),
      makeRow(2, { state: "sent" }),
    ];
    stubApi({ [LIST]: () => json(200, makeList({ mails: rows })) });
    await renderUi(<MailTab />);
    const readResult = (id: number) => [...findTestId(`mail-row-${id}`).children][3];
    expect([5, 4, 3, 2].map((id) => [readResult(id).textContent, readResult(id).querySelector<HTMLElement>("[data-tone]")?.dataset.tone])).toEqual([
      ["Trying again 2/5SMTPConnectError", "warn"],
      ["FailedSMTPRecipientsRefused 550", "bad"],
      ["Not sentMail was off.", "off"],
      ["Sent", "ok"],
    ]);
  });

  it("does not wait for a line that nobody will send while mail is off", async () => {
    const fetchMock = stubApi({ [LIST]: () => json(200, makeList({ configured: false, missing: ["SMTP_HOST"], mails: [makeRow(1, { state: "queued", attempts: 0 })] })) });
    await renderUi(<MailTab />);
    await advance(9000);
    expect([listCalls(fetchMock).length, hasTestId("mail-waiting")]).toEqual([1, false]);
  });

  it("shows the empty state", async () => {
    stubApi({ [LIST]: () => json(200, makeList()) });
    await renderUi(<MailTab />);
    expect(hasTestId("mail-empty")).toBe(true);
    expect(hasTestId("mail-table")).toBe(false);
  });

  it("shows the status text for a failed read", async () => {
    stubApi({ [LIST]: () => json(500, { detail: "boom" }) });
    await renderUi(<MailTab />);
    expect(findTestId("mail-error").getAttribute("role")).toBe("alert");
    expect(hasTestId("mail-state")).toBe(false);
  });

  it("sends a test mail, then re-reads every 3 s until the row is sent", async () => {
    let reads = 0;
    const fetchMock = stubApi({
      [LIST]: () => {
        reads += 1;
        if (reads === 1) return json(200, makeList());
        if (reads === 2) return json(200, makeList({ mails: [makeRow(7, { kind: "test", state: "queued", attempts: 0 })] }));
        return json(200, makeList({ mails: [makeRow(7, { kind: "test" })] }));
      },
      "POST /api/admin/mail/test": () => json(202, { id: 7, state: "queued" }),
    });
    await renderUi(<MailTab />);
    await clickTestId("mail-test-run");
    expect(findTestId("mail-row-7").getAttribute("data-state")).toBe("queued");
    expect(hasTestId("mail-waiting")).toBe(true);
    await advance(3000);
    expect(findTestId("mail-row-7").getAttribute("data-state")).toBe("sent");
    expect(hasTestId("mail-waiting")).toBe(false);
    await advance(9000);
    expect(listCalls(fetchMock).filter((call) => call === LIST)).toHaveLength(3); // stops once the row is sent
  });

  it("stops re-reading when the first try failed and a later try is waiting (the reason is shown)", async () => {
    let reads = 0;
    stubApi({
      [LIST]: () => {
        reads += 1;
        return json(200, makeList({ mails: reads === 1 ? [] : [makeRow(8, { kind: "test", state: "queued", attempts: 1, last_error: "SMTPConnectError" })] }));
      },
      "POST /api/admin/mail/test": () => json(202, { id: 8, state: "queued" }),
    });
    await renderUi(<MailTab />);
    await clickTestId("mail-test-run");
    await advance(9000);
    expect(reads).toBe(2);
    expect(readTestId("mail-row-8")).toContain("SMTPConnectError");
  });

  it("sends a failed row again and follows it", async () => {
    let isRetried = false;
    const fetchMock = stubApi({
      [LIST]: () => json(200, makeList({ mails: [makeRow(5, isRetried ? { state: "queued", attempts: 0 } : { state: "failed", attempts: 5, last_error: "SMTPRecipientsRefused", can_retry: true })] })),
      "POST /api/admin/mail/5/retry": () => {
        isRetried = true;
        return json(202, { id: 5, state: "queued" });
      },
    });
    await renderUi(<MailTab />);
    expect(findTestId("mail-row-5").getAttribute("data-state")).toBe("failed");
    await clickTestId("mail-retry-5");
    expect(listCalls(fetchMock)).toContain("POST /api/admin/mail/5/retry");
    expect(findTestId("mail-row-5").getAttribute("data-state")).toBe("queued");
    expect(hasTestId("mail-retry-5")).toBe(false);
    expect(hasTestId("mail-waiting")).toBe(true);
  });

  it("asks for one resend however often the button is pressed", async () => {
    const answers: ((response: Response) => void)[] = [];
    const fetchMock = stubApi({
      [LIST]: () => json(200, makeList({ mails: [makeRow(6, { can_retry: true, state: "failed" })] })),
      "POST /api/admin/mail/6/retry": () => new Promise<Response>((resolve) => answers.push(resolve)),
    });
    await renderUi(<MailTab />);
    await clickTestId("mail-retry-6");
    expect(findTestId<HTMLButtonElement>("mail-retry-6").disabled).toBe(true);
    await clickTestId("mail-retry-6");
    expect(listCalls(fetchMock).filter((call) => call.startsWith("POST"))).toHaveLength(1);
    answers[0](json(202, { id: 6, state: "queued" }));
  });

  it("still shows an answer that takes longer than the reading interval", async () => {
    const answers: ((response: Response) => void)[] = [];
    let reads = 0;
    stubApi({
      [LIST]: () => {
        reads += 1;
        return reads === 1 ? json(200, makeList()) : new Promise<Response>((resolve) => answers.push(resolve));
      },
      "POST /api/admin/mail/test": () => json(202, { id: 7, state: "queued" }),
    });
    await renderUi(<MailTab />);
    await clickTestId("mail-test-run");
    await advance(9000);
    expect(reads).toBe(2); // the read under way is not thrown away for a newer one
    answers[0](json(200, makeList({ mails: [makeRow(7, { kind: "test" })] })));
    await advance(0);
    expect(findTestId("mail-row-7").getAttribute("data-state")).toBe("sent");
  });

  it("shows the refusal text of the server", async () => {
    stubApi({
      [LIST]: () => json(200, makeList({ mails: [makeRow(9, { can_retry: true, state: "failed", last_error: "x" })] })),
      "POST /api/admin/mail/9/retry": () => json(409, { detail: { code: "mail_not_retryable", state: "sent" } }),
    });
    await renderUi(<MailTab />);
    await clickTestId("mail-retry-9");
    expect(readTestId("mail-error")).toContain("Only a failed or skipped mail can be sent again");
  });

  it("shows the refusal text when the test mail cannot be queued", async () => {
    stubApi({
      [LIST]: () => json(200, makeList()),
      "POST /api/admin/mail/test": () => json(409, { detail: { code: "mail_not_configured" } }),
    });
    await renderUi(<MailTab />);
    await clickTestId("mail-test-run");
    expect(readTestId("mail-error")).toContain("Mail is not set up");
  });
});
