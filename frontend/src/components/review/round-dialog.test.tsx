// 차수 창 시험 — 검토자를 이름으로 · 부서에서 고르고, 마감 · 메일 글과 함께 초안으로 두거나 보내고(본문은 계약대로), 이미 연 차수는 저장만, 메일이 꺼졌으면 링크를 복사하고, 적은 것을 둔 채 닫으면 한 번 묻는다.
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Employee } from "@/lib/api-documents";
import type { RoundView } from "@/lib/api-review";
import { MESSAGES } from "@/lib/i18n-messages";
import { changeValue, clickTestId, findTestId, hasTestId, installDomHarness, isAskedOnClose, json, listCalls, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";
import { makePerson, makeRound, REVIEWER } from "@/test-utils/review-fixtures";
import { readBody } from "@/test-utils/review-page";

import { RoundDialog } from "./round-dialog";

installDomHarness();

const CREATE = "POST /api/revisions/7/review/rounds";
const UPDATE = "PATCH /api/review/rounds/31";
const SEND = "POST /api/review/rounds/31/send";
const LINK = "http://server.test/documents/3/revisions/7/review";

function makeEmployee(loginId: string, name: string, department: string): Employee {
  return { login_id: loginId, name, korean_name: "", department, korean_dept: "" };
}

const LEE = makeEmployee("qc.lee", "Seojun Lee", "QC");
const PARK = makeEmployee("prod.park", "Jiwoo Park", "Production");
const DRAFT = makeRound({ state: "draft", due_on: "2026-12-30", message: "봐 주세요", sent_by: null, sent_at: null });

function findPeople(query: string): string {
  return `GET /api/directory/employees?q=${query}`;
}

async function mountDialog(routes: Parameters<typeof stubApi>[0], props: Partial<Parameters<typeof RoundDialog>[0]> = {}) {
  const fetchMock = stubApi(routes);
  const handlers = { onChanged: vi.fn<(round: RoundView) => void>(), onRefused: vi.fn(), onClose: vi.fn() };
  await renderUi(<RoundDialog documentId={3} revisionId={7} round={null} nextNo={2} isMailOn reviewUrl={LINK} {...handlers} {...props} />);
  return { fetchMock, handlers };
}

function listPicked(): string[] {
  return [...document.querySelectorAll<HTMLElement>('li[data-testid^="round-reviewer-"]')].map((chip) => (chip.textContent ?? "").replace("×", ""));
}

async function pickFromSearch(query: string, loginId: string) {
  await changeValue("round-reviewer-search", query);
  await clickTestId(`round-reviewer-option-${loginId}`);
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-22T15:00:00+09:00"));
});

afterEach(() => {
  vi.useRealTimers();
});

describe("RoundDialog — a new round", () => {
  it("sends the people, the due date and the message, in the screen's language to begin with", async () => {
    window.localStorage.setItem("smde.lang", "ko");
    const round = makeRound({ no: 2 });
    const { fetchMock, handlers } = await mountDialog({ [findPeople("lee")]: () => json(200, [LEE]), [CREATE]: () => json(201, round) });
    expect(findTestId("round-dialog").querySelector("h2")?.textContent).toBe("검토 부탁 · R2");
    expect(findTestId<HTMLTextAreaElement>("round-message").value).toBe(MESSAGES.ko["review.mail-message-default"]);
    expect(findTestId<HTMLInputElement>("round-due").min).toBe("2026-12-22");

    await pickFromSearch("lee", "qc.lee");
    expect(listPicked()).toEqual(["Seojun Lee · QC"]);
    expect(findTestId<HTMLInputElement>("round-reviewer-search").value).toBe(""); // 다음 사람을 이어서 찾는다
    await changeValue("round-due", "2026-12-30");
    await changeValue("round-message", "6.2절 위주로 봐 주세요.");
    await clickTestId("round-submit");
    expect(readBody(fetchMock, CREATE)).toEqual({ reviewers: ["qc.lee"], due_on: "2026-12-30", message: "6.2절 위주로 봐 주세요.", send: true });
    expect(handlers.onChanged).toHaveBeenCalledWith(round);
    expect(handlers.onClose).toHaveBeenCalledTimes(1);
  });

  it("can be left as a draft before anything is decided", async () => {
    const { fetchMock, handlers } = await mountDialog({ [CREATE]: () => json(201, DRAFT) });
    await clickTestId("round-save-draft");
    expect(readBody(fetchMock, CREATE)).toEqual({ reviewers: [], due_on: null, message: MESSAGES.en["review.mail-message-default"], send: false });
    expect(handlers.onClose).toHaveBeenCalledTimes(1);
  });

  it("picks several people from a department and takes one out again", async () => {
    const { fetchMock } = await mountDialog({
      "GET /api/directory/departments": () => json(200, [{ dept_code: "D1", name: "Quality", name_ko: "품질" }]),
      "GET /api/directory/employees?q=&dept_code=D1&limit=200": () => json(200, [LEE, PARK]),
      [CREATE]: () => json(201, DRAFT),
    });
    await clickTestId("round-dept-pick");
    expect(listCalls(fetchMock)).toEqual(["GET /api/directory/departments"]); // 부서를 고르기 전에는 사람을 묻지 않는다
    const select = findTestId<HTMLSelectElement>("round-dept-select");
    await act(async () => {
      select.value = "D1";
      select.dispatchEvent(new Event("change", { bubbles: true }));
    });
    await settle();
    await clickTestId("round-dept-person-qc.lee");
    await clickTestId("round-dept-person-prod.park");
    expect(listPicked()).toEqual(["Seojun Lee · QC", "Jiwoo Park · Production"]);
    await clickTestId("round-dept-person-qc.lee");
    expect(findTestId<HTMLInputElement>("round-dept-person-qc.lee").checked).toBe(false);
    await clickTestId("round-save-draft");
    expect(readBody(fetchMock, CREATE)).toMatchObject({ reviewers: ["prod.park"] });
  });

  it("does not offer someone twice, and drops the late answer of an older search", async () => {
    let answerOld: (response: Response) => void = () => {};
    await mountDialog({
      [findPeople("l")]: () => new Promise<Response>((resolve) => (answerOld = resolve)),
      [findPeople("lee")]: () => json(200, [LEE]),
      [findPeople("nobody")]: () => json(200, []),
    });
    await changeValue("round-reviewer-search", "l");
    await pickFromSearch("lee", "qc.lee");
    await changeValue("round-reviewer-search", "lee");
    await act(async () => answerOld(json(200, [PARK])));
    await settle();
    expect(hasTestId("round-reviewer-option-prod.park")).toBe(false);
    expect(findTestId<HTMLButtonElement>("round-reviewer-option-qc.lee").disabled).toBe(true);
    await clickTestId("round-reviewer-remove-qc.lee");
    expect(findTestId<HTMLButtonElement>("round-reviewer-option-qc.lee").disabled).toBe(false);
    await changeValue("round-reviewer-search", "nobody");
    expect(readTestId("round-dialog")).toContain(MESSAGES.en["review.reviewer-none"]);
  });

  it("keeps the window open with the server's reason", async () => {
    const { handlers } = await mountDialog({ [CREATE]: () => json(422, { detail: { code: "review_reviewer_invalid", login_id: "qa.jung", reason: "author" } }) });
    await clickTestId("round-submit");
    expect(readTestId("round-error")).toBe(MESSAGES.en["rule.review_reviewer_invalid.author"].replace("{login_id}", "qa.jung"));
    expect(handlers.onRefused).toHaveBeenCalledTimes(1);
    expect(handlers.onClose).not.toHaveBeenCalled();
    expect(findTestId<HTMLButtonElement>("round-submit").disabled).toBe(false);
  });
});

describe("RoundDialog — a round that is there", () => {
  it("saves a draft before it sends it", async () => {
    const sent = makeRound();
    const { fetchMock, handlers } = await mountDialog({ [UPDATE]: () => json(200, DRAFT), [SEND]: () => json(200, sent) }, { round: DRAFT });
    expect(findTestId("round-dialog").querySelector("h2")?.textContent).toBe("Review R1");
    expect(listPicked()).toEqual(["Seojun Lee · QC"]);
    await changeValue("round-due", "2026-12-31");
    await clickTestId("round-submit");
    expect(listCalls(fetchMock)).toEqual([UPDATE, SEND]);
    expect(readBody(fetchMock, UPDATE)).toEqual({ reviewers: ["qc.lee"], due_on: "2026-12-31", message: "봐 주세요" });
    expect(handlers.onChanged).toHaveBeenLastCalledWith(sent);
    expect(handlers.onClose).toHaveBeenCalledTimes(1);
  });

  it("keeps what was written in the draft when sending is refused, and then closes without asking", async () => {
    const saved = { ...DRAFT, due_on: null };
    const { handlers } = await mountDialog({ [UPDATE]: () => json(200, saved), [SEND]: () => json(422, { detail: { code: "review_due_required" } }) }, { round: DRAFT });
    await changeValue("round-due", "");
    await clickTestId("round-submit");
    expect(readTestId("round-error")).toBe(MESSAGES.en["rule.review_due_required"]);
    expect(handlers.onChanged).toHaveBeenCalledWith(saved);
    await clickTestId("round-cancel");
    expect(handlers.onClose).toHaveBeenCalledTimes(1);
  });

  it("only saves a round that is already open", async () => {
    const open = makeRound({ reviewers: [{ person: REVIEWER, requested_at: null, done_at: null }, { person: makePerson("prod.park", { name: "Jiwoo Park" }), requested_at: null, done_at: null }] });
    const { fetchMock } = await mountDialog({ [UPDATE]: () => json(200, open) }, { round: open });
    expect(hasTestId("round-save-draft")).toBe(false);
    expect(readTestId("round-submit")).toBe(MESSAGES.en["review.round-save"]);
    await clickTestId("round-reviewer-remove-qc.lee");
    await clickTestId("round-submit");
    expect(listCalls(fetchMock)).toEqual([UPDATE]);
    expect(readBody(fetchMock, UPDATE)).toMatchObject({ reviewers: ["prod.park"] });
  });
});

describe("RoundDialog — email is off", () => {
  function stubCopy(isAllowed = true) {
    const copied: { text: string; isInDialog: boolean }[] = [];
    const execCommand = vi.fn(() => {
      const area = document.querySelector<HTMLTextAreaElement>("textarea[readonly]");
      area?.focus(); // 브라우저에서는 글을 고르면 포커스도 옮겨 간다
      copied.push({ text: area?.value ?? "", isInDialog: area?.closest("dialog") !== null });
      return isAllowed;
    });
    Object.defineProperty(document, "execCommand", { value: execCommand, configurable: true });
    return copied;
  }

  it("shows the link to hand over and copies it from inside the window", async () => {
    const copied = stubCopy();
    await mountDialog({}, { isMailOn: false });
    expect(readTestId("round-mail-off")).toContain(MESSAGES.en["review.mail-off"]);
    expect(readTestId("round-mail-off")).toContain(LINK);
    findTestId("round-copy-link").focus();
    await clickTestId("round-copy-link");
    expect(copied).toEqual([{ text: LINK, isInDialog: true }]); // 창 밖은 inert라 평문 HTTP의 복사가 먹지 않는다
    expect(readTestId("round-copy-link-result")).toBe(MESSAGES.en["review.link-copied"]);
    expect(document.activeElement).toBe(findTestId("round-copy-link"));
  });

  it("uses the address of this page when the server does not know its own, and says when copying failed", async () => {
    stubCopy(false);
    await mountDialog({}, { isMailOn: false, reviewUrl: null });
    expect(readTestId("round-mail-off")).toContain(`${window.location.origin}/documents/3/revisions/7/review`);
    await clickTestId("round-copy-link");
    expect(readTestId("round-copy-link-result")).toBe(MESSAGES.en["review.link-copy-failed"]);
  });

  it("says nothing about links when email is on", async () => {
    await mountDialog({});
    expect(hasTestId("round-mail-off")).toBe(false);
  });
});

describe("RoundDialog — closing", () => {
  async function pressEscape() {
    await act(async () => {
      findTestId("round-dialog").dispatchEvent(new Event("cancel", { cancelable: true }));
    });
  }

  it("closes at once when nothing was entered", async () => {
    const { handlers } = await mountDialog({});
    await pressEscape();
    expect(handlers.onClose).toHaveBeenCalledTimes(1);
  });

  it("asks once when something was entered", async () => {
    const { handlers } = await mountDialog({});
    await changeValue("round-message", "아직 쓰는 중");
    await clickTestId("round-cancel");
    expect(handlers.onClose).not.toHaveBeenCalled();
    expect(readTestId("round-unsaved")).toBe(MESSAGES.en["review.unsaved"]);

    await clickTestId("round-stay");
    expect(findTestId<HTMLTextAreaElement>("round-message").value).toBe("아직 쓰는 중");
    await pressEscape();
    expect(handlers.onClose).not.toHaveBeenCalled();
    await pressEscape(); // 물은 뒤 또 닫으려 하면 닫는다
    expect(handlers.onClose).toHaveBeenCalledTimes(1);
  });

  it("asks before the browser window closes over it too, until it is saved", async () => {
    await mountDialog({ [UPDATE]: () => json(200, DRAFT), [SEND]: () => json(422, { detail: { code: "review_due_required" } }) }, { round: DRAFT });
    expect(isAskedOnClose()).toBe(false);
    await changeValue("round-message", "아직 쓰는 중");
    expect(isAskedOnClose()).toBe(true);
    await clickTestId("round-submit"); // 보내기는 거절됐지만 적은 것은 초안에 있다
    expect(isAskedOnClose()).toBe(false);
  });

  it("closes when told to discard", async () => {
    const { handlers } = await mountDialog({});
    await changeValue("round-due", "2026-12-30");
    await clickTestId("round-dialog-close");
    await clickTestId("round-leave");
    expect(handlers.onClose).toHaveBeenCalledTimes(1);
  });
});
