// 의견 카드 시험 — 단추는 서버 actions대로만, 고침 제안의 지움 · 더함, 낡음 까닭, 넣을 수 없는 까닭, 따라 고칠 것 · 되돌릴 일, 닫힌 의견, 받은 글이 사라진 의견, 답글과 거절에 실리는 글, 내 글 고치기 · 지우기.
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ThreadAction, ThreadView } from "@/lib/api-review";
import { MESSAGES } from "@/lib/i18n-messages";
import { NO_WORK, type CardWork, type ThreadRequest } from "@/lib/review-model";
import { changeValue, clickTestId, findTestId, hasTestId, installDomHarness, readTestId, renderUi } from "@/test-utils/dom-harness";
import { GENERAL_ANCHOR, makeMessage, makeOrigin, makeThread, STALE_ANCHOR, WRITER } from "@/test-utils/review-fixtures";

import { ThreadCard } from "./thread-card";

installDomHarness();

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] }); // 날짜만 — 오늘 단 의견은 시각만 보인다
  vi.setSystemTime(new Date("2026-12-22T15:00:00+09:00"));
});

afterEach(() => {
  vi.useRealTimers();
});

interface MountOptions {
  isSelected?: boolean;
  hiddenActions?: ThreadAction[];
  initial?: Partial<CardWork>; // 이 카드에서 이미 하던 일
}

/** 하던 일은 목록이 든다 — 여기서는 카드가 부탁한 것과 바꾼 것만 본다(부탁이 된 뒤 비우기 · 안 된 까닭은 thread-panel 시험) */
async function mountCard(thread: ThreadView, { isSelected = false, hiddenActions, initial = {} }: MountOptions = {}) {
  const onSelect = vi.fn<(thread: ThreadView) => void>();
  const handleRequest = vi.fn<(request: ThreadRequest) => Promise<void>>(async () => undefined);
  function Host() {
    const [work, setWork] = useState<CardWork>({ ...NO_WORK, ...initial });
    return (
      <ThreadCard
        thread={thread}
        isSelected={isSelected}
        work={work}
        hiddenActions={hiddenActions}
        openHref="/documents/9/revisions/5?lang=ko&thread=1"
        onSelect={onSelect}
        onWork={(change) => setWork((current) => ({ ...current, ...change }))}
        onRequest={handleRequest}
      />
    );
  }
  await renderUi(<Host />);
  return { onSelect, requests: () => handleRequest.mock.calls.map(([request]) => request) };
}

function listButtonIds(): string[] {
  return [...document.querySelectorAll<HTMLElement>('[data-testid^="review-action-"]')].map((button) => button.dataset.testid ?? "");
}

describe("ThreadCard — what it shows", () => {
  it("shows who said what about which text, and nothing the server did not allow", async () => {
    await mountCard(makeThread(1, { actions: [] }));
    const card = findTestId("review-card-1");
    expect(card.dataset).toMatchObject({ kind: "comment", state: "open", anchor: "ok", selected: "false" });
    expect(card.textContent).toContain("Seojun LeeQC14:20");
    expect(readTestId("review-card-quote-1")).toBe("0.5%");
    expect(readTestId("review-message-10")).toContain("무엇으로 재는지 적어 주세요.");
    expect(listButtonIds()).toEqual([]);
    expect(hasTestId("review-reply-input-1")).toBe(false);
  });

  it("shows a suggestion as struck and added words", async () => {
    await mountCard(makeThread(1, { kind: "suggestion", quote: "칭량은 ±0.5% 이내", suggestion_text: "칭량은 ±0.3% 이내", messages: [makeMessage(10, "")] }));
    const change = findTestId("review-card-suggestion-1");
    expect(change.querySelector("del")?.textContent).toBe("±0.5%");
    expect(change.querySelector("ins")?.textContent).toBe("±0.3%");
    expect(hasTestId("review-message-10")).toBe(false); // 까닭을 적지 않은 제안에는 빈 글 자리가 없다
  });

  it("does not show the cell and line breaks a one-line suggestion lost as a change", async () => {
    await mountCard(makeThread(1, { kind: "suggestion", quote: "온도\t20 ℃\n시간", suggestion_text: "온도 25 ℃ 시간", messages: [] }));
    const change = findTestId("review-card-suggestion-1");
    expect([...change.querySelectorAll("del, ins")].map((piece) => piece.textContent)).toEqual(["20", "25"]);
  });

  it("says why an outdated comment lost its place", async () => {
    await mountCard(makeThread(1, { anchor: STALE_ANCHOR }));
    expect(findTestId("review-card-1").dataset.anchor).toBe("stale");
    expect(readTestId("review-card-stale-1")).toBe(`${MESSAGES.en["review.outdated"]} · ${MESSAGES.en["review.stale.text_changed"]}`);
  });

  it.each(["markup", "too_long"] as const)("tells the writer why the server cannot put a suggestion in: %s", async (reason) => {
    await mountCard(makeThread(1, { kind: "suggestion", suggestion_text: "0.3%", apply_blocked: reason, actions: ["reject", "resolve"] }));
    expect(readTestId("review-card-blocked-1")).toBe(MESSAGES.en[`rule.review_cannot_apply.${reason}`]);
  });

  it.each<[string, Partial<ThreadView>]>([
    ["someone who could not accept it anyway", { apply_blocked: "too_long", actions: ["reply"] }],
    ["an outdated one, which has its own line", { apply_blocked: "stale", anchor: STALE_ANCHOR, actions: ["reject", "resolve"] }],
  ])("does not tell it to %s", async (_, extra) => {
    await mountCard(makeThread(1, { kind: "suggestion", suggestion_text: "0.3%", ...extra }));
    expect(hasTestId("review-card-blocked-1")).toBe(false);
  });

  it("tells about the change made in the other language, with one button to mark it applied", async () => {
    const { requests } = await mountCard(
      makeThread(1, {
        kind: "follow_up",
        quote: "",
        origin: makeOrigin(),
        messages: [],
        actions: ["reply", "resolve"],
      }),
    );
    expect(findTestId("review-card-1").textContent).toContain(MESSAGES.en["review.follow-up"]);
    expect(readTestId("review-card-origin-1")).toBe("Change accepted in English: “±0.5%” → “±0.3%”");
    expect(listButtonIds()).toEqual(["review-action-apply-1"]);
    await clickTestId("review-action-apply-1");
    expect(requests()).toEqual([{ type: "resolve", applied: true, body: "" }]);
  });

  it("says only where a follow-up came from when a comment was marked applied — nobody knows to what", async () => {
    await mountCard(makeThread(1, { kind: "follow_up", quote: "", origin: makeOrigin({ quote: "wipe", suggestion_text: null }), messages: [], actions: [] }));
    expect(readTestId("review-card-origin-1")).toBe("From a comment on “wipe” in English. Check whether this needs a change too.");
  });

  it.each([
    ["±0.3%", "The accepted change in English was taken back: “±0.5%” → “±0.3%”. If you followed it here, change it back."],
    ["", "Deleted text was put back in English: “±0.5%”. If you deleted it here too, put it back."],
  ])("asks to change it back, under another name, once the accept in the other language was undone (%j)", async (suggestion_text, text) => {
    await mountCard(makeThread(1, { kind: "follow_up", quote: "", origin: makeOrigin({ suggestion_text, is_undone: true }), messages: [], actions: ["resolve"] }));
    expect(findTestId("review-card-1").querySelector("header")?.textContent).toContain(MESSAGES.en["review.undo-task"]);
    expect(findTestId("review-card-1").textContent).not.toContain(MESSAGES.en["review.follow-up"]);
    expect(readTestId("review-card-origin-1")).toBe(text);
    expect(listButtonIds()).toEqual(["review-action-apply-1"]);
  });

  it("says that the accepted text is gone when the server lets it be reopened instead of undone", async () => {
    const accepted = { kind: "suggestion", state: "accepted", suggestion_text: "0.3%", anchor: STALE_ANCHOR, closed_by: WRITER, closed_at: "2026-12-22T14:30:00+09:00" } as const;
    await mountCard(makeThread(1, { ...accepted, actions: ["reopen", "reply"] }));
    expect(readTestId("review-card-accept-lost-1")).toBe(MESSAGES.en["review.accept-lost"]);
    expect(hasTestId("review-card-stale-1")).toBe(false); // 같은 말을 두 번 하지 않는다
    expect(listButtonIds()).toEqual(["review-action-reopen-1"]);
  });

  it.each<[string, Partial<ThreadView>]>([
    ["an accept that can still be undone", { state: "accepted", actions: ["unaccept"] }],
    ["a comment that was closed", { state: "resolved", actions: ["reopen"] }],
  ])("does not say so for %s", async (_, extra) => {
    await mountCard(makeThread(1, extra));
    expect(hasTestId("review-card-accept-lost-1")).toBe(false);
  });

  it("says when a comment is on the whole document", async () => {
    await mountCard(makeThread(1, { anchor: GENERAL_ANCHOR, quote: "" }));
    expect(readTestId("review-card-quote-1")).toBe(MESSAGES.en["review.general"]);
  });

  it("says who closed it and that a reply opens it again", async () => {
    await mountCard(
      makeThread(1, { state: "resolved", is_applied: true, closed_by: WRITER, closed_at: "2026-12-21T09:00:00+09:00", actions: ["reply", "reopen"] }),
      { isSelected: true },
    );
    expect(readTestId("review-card-closed-1")).toBe("Marked applied by Minseo Jung · 12-21");
    expect(listButtonIds()).toEqual(["review-action-reopen-1"]);
    expect(findTestId("review-card-1").textContent).toContain(MESSAGES.en["review.reply-reopens"]);
  });
});

describe("ThreadCard — what it asks for", () => {
  it("offers the writer's actions in order, with closing split in two", async () => {
    const { requests } = await mountCard(makeThread(1, { kind: "suggestion", suggestion_text: "0.3%", actions: ["accept", "reject", "resolve", "reply"] }));
    expect(listButtonIds()).toEqual(["review-action-accept-1", "review-action-reject-1", "review-action-apply-1", "review-action-resolve-1"]);
    for (const id of listButtonIds()) await clickTestId(id);
    expect(requests()).toEqual([
      { type: "accept" },
      { type: "reject", body: "" },
      { type: "resolve", applied: true, body: "" },
      { type: "resolve", applied: false, body: "" },
    ]);
  });

  it("leaves out what this screen does not do and links to where it is done", async () => {
    await mountCard(makeThread(1, { kind: "suggestion", suggestion_text: "0.3%", actions: ["accept", "reject", "reply"] }), { hiddenActions: ["accept", "unaccept"] });
    expect(listButtonIds()).toEqual(["review-action-reject-1"]);
    expect(findTestId("review-open-in-editor-1").getAttribute("href")).toBe("/documents/9/revisions/5?lang=ko&thread=1");
  });

  it("has no link for a reviewer, who cannot accept anyway", async () => {
    await mountCard(makeThread(1, { kind: "suggestion", suggestion_text: "0.3%", actions: ["reply"] }), { hiddenActions: ["accept", "unaccept"] });
    expect(hasTestId("review-open-in-editor-1")).toBe(false);
  });

  it("selects from anywhere on the card, once a press, and along with its buttons so a closed card stays in sight", async () => {
    const thread = makeThread(1, { actions: ["resolve"] });
    const { onSelect } = await mountCard(thread);
    await clickTestId("review-card-1");
    await clickTestId("review-card-quote-1");
    await clickTestId("review-action-resolve-1");
    expect(onSelect.mock.calls).toEqual([[thread], [thread], [thread]]);
  });

  it("goes back to the text from a selected card, but its buttons and boxes only do their own work", async () => {
    const { onSelect } = await mountCard(makeThread(1, { actions: ["resolve", "reply"] }), { isSelected: true });
    await clickTestId("review-action-resolve-1");
    await clickTestId("review-reply-input-1");
    expect(onSelect).not.toHaveBeenCalled();
    await clickTestId("review-card-quote-1");
    expect(onSelect).toHaveBeenCalledTimes(1);
  });

  it("sends a reply without the spaces around it and keeps the cursor in the box", async () => {
    const { requests } = await mountCard(makeThread(1), { isSelected: true });
    expect(findTestId<HTMLButtonElement>("review-reply-submit-1").disabled).toBe(true);
    await changeValue("review-reply-input-1", " 저울 이름을 적겠습니다. ");
    await clickTestId("review-reply-submit-1");
    expect(requests()).toEqual([{ type: "reply", body: "저울 이름을 적겠습니다." }]);
    expect(document.activeElement).toBe(findTestId("review-reply-input-1"));
  });

  it("sends the text in the reply box along when it rejects, marks applied or closes, and says so", async () => {
    const { requests } = await mountCard(makeThread(1, { kind: "suggestion", suggestion_text: "0.3%", actions: ["reject", "resolve", "reply"] }), { isSelected: true });
    expect(findTestId("review-card-1").textContent).not.toContain("leaves this text too");
    await changeValue("review-reply-input-1", "이미 고쳤습니다.");
    expect(findTestId("review-card-1").textContent).toContain("Pressing Reject · Mark applied · Close leaves this text too.");
    for (const name of ["reject", "apply", "resolve"]) await clickTestId(`review-action-${name}-1`);
    expect(requests()).toEqual([
      { type: "reject", body: "이미 고쳤습니다." },
      { type: "resolve", applied: true, body: "이미 고쳤습니다." },
      { type: "resolve", applied: false, body: "이미 고쳤습니다." },
    ]);
  });
});

describe("ThreadCard — my own messages", () => {
  const mine = makeThread(1, { kind: "suggestion", suggestion_text: "0.3%", messages: [makeMessage(10, "새 저울 기준", { actions: ["edit", "delete"] })] });

  it("edits the suggestion and its reason together", async () => {
    const { requests } = await mountCard(mine);
    await clickTestId("review-message-edit-10");
    expect(findTestId<HTMLTextAreaElement>("review-message-form-10-suggestion").value).toBe("0.3%");
    await changeValue("review-message-form-10-suggestion", "0.2%");
    await changeValue("review-message-form-10-body", "새 저울");
    await clickTestId("review-message-form-10-submit");
    expect(requests()).toEqual([{ type: "edit", messageId: 10, body: "새 저울", suggestionText: "0.2%" }]);
    expect(document.activeElement).toBe(findTestId("review-card-1")); // 고치기 칸은 곧 사라진다
  });

  it("edits one message at a time, unless the one being edited was deleted elsewhere before anything was typed", async () => {
    const two = { ...mine, messages: [...mine.messages, makeMessage(11, "덧붙임", { actions: ["edit", "delete"] })] };
    const isOff = () => findTestId<HTMLButtonElement>("review-message-edit-10").disabled;
    await mountCard(two);
    await clickTestId("review-message-edit-11");
    expect(isOff()).toBe(true); // 새로 열면 고치던 글을 덮는다
    await clickTestId("review-message-form-11-cancel");
    expect(isOff()).toBe(false);
    await mountCard(mine, { initial: { edit: { messageId: 11, body: "덧붙임", suggestion: "", isTouched: false } } });
    expect(isOff()).toBe(false);
    expect(hasTestId("review-edit-lost-1")).toBe(false);
  });

  it("deletes only after asking once more", async () => {
    const { requests } = await mountCard(mine);
    await clickTestId("review-message-delete-10");
    expect(requests()).toEqual([]);
    expect(readTestId("review-message-10")).toContain(MESSAGES.en["review.delete-thread-confirm"]);
    await clickTestId("review-message-delete-confirm-10");
    expect(requests()).toEqual([{ type: "delete", messageId: 10 }]);
  });

  it("shows replies by name and offers nothing on someone else's", async () => {
    await mountCard(makeThread(1, { messages: [makeMessage(10, "의견"), makeMessage(11, "적겠습니다", { author: WRITER, edited_at: "2026-12-22T14:40:00+09:00" })] }));
    expect(readTestId("review-message-11")).toBe("Minseo Jung14:20적겠습니다Edited");
    expect(hasTestId("review-message-edit-11")).toBe(false);
  });
});
