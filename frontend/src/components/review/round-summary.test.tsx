// 차수 요약 시험 — 지금 차수와 검토자의 "끝", 서버 actions의 단추만, 닫기 · 버리기는 한 번 묻고, 차수가 없으면 "검토 부탁"(열 수 있을 때만), 사람이 많으면 접는다.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ActiveRound, ReviewAction, RoundAction, RoundView } from "@/lib/api-review";
import { MESSAGES } from "@/lib/i18n-messages";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, stubApi } from "@/test-utils/dom-harness";
import { makePerson, makeRound, REVIEWER, WRITER } from "@/test-utils/review-fixtures";

import { RoundSummary } from "./round-summary";

installDomHarness();

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-22T15:00:00+09:00"));
});

afterEach(() => {
  vi.useRealTimers();
});

function makeActive(extra: Partial<RoundView> & { state?: "draft" | "open" } = {}): RoundView & ActiveRound {
  return { ...makeRound(extra), state: extra.state ?? "open" };
}

async function mountSummary(round: (RoundView & ActiveRound) | null, actions: ReviewAction[] = [], isMailOn = true) {
  const handlers = { onEdit: vi.fn(), onChanged: vi.fn<(round: RoundView) => void>(), onReload: vi.fn() };
  await renderUi(<RoundSummary round={round} actions={actions} error={null} isMailOn={isMailOn} {...handlers} />);
  return handlers;
}

function listButtons(): string[] {
  return [...document.querySelectorAll<HTMLElement>("[data-testid=round-summary] button")].map((button) => button.dataset.testid ?? "");
}

describe("RoundSummary", () => {
  it("shows the round, who is done, and only the buttons the server allows", async () => {
    const reviewers = [
      { person: REVIEWER, requested_at: null, done_at: "2026-12-22T10:00:00+09:00" },
      { person: WRITER, requested_at: null, done_at: null },
    ];
    await mountSummary(makeActive({ reviewers }));
    expect(readTestId("round-summary-chip")).toBe("Review R1 · due 12-30");
    expect(readTestId("round-person-qc.lee")).toBe("Seojun Lee done");
    expect(readTestId("round-person-qa.jung")).toBe("Minseo Jung");
    expect(listButtons()).toEqual([]);
  });

  it.each<["draft" | "open", RoundAction[], string[]]>([
    ["draft", ["edit", "send", "discard"], ["round-send", "round-edit", "round-discard"]],
    ["open", ["edit", "close"], ["round-edit", "round-close"]],
    ["open", ["done"], []], // "검토 끝"은 검토 화면의 일
  ])("draws the buttons of a round that is %s", async (state, actions, buttons) => {
    await mountSummary(makeActive({ state, actions }));
    expect(listButtons()).toEqual(buttons);
  });

  it("sends a draft, and shows the server's reason when it cannot", async () => {
    let answer = json(422, { detail: { code: "review_no_reviewers" } });
    stubApi({ "POST /api/review/rounds/31/send": () => answer });
    const handlers = await mountSummary(makeActive({ state: "draft", due_on: null, reviewers: [], actions: ["edit", "send", "discard"] }));
    expect(readTestId("round-summary")).toContain(MESSAGES.en["review.no-reviewers"]);
    await clickTestId("round-send");
    expect(readTestId("round-summary-error")).toBe(MESSAGES.en["rule.review_no_reviewers"]);
    expect(handlers.onReload).toHaveBeenCalledTimes(1);

    answer = json(200, makeRound());
    await clickTestId("round-send");
    expect(handlers.onChanged).toHaveBeenCalledWith(makeRound());
    expect(hasTestId("round-summary-error")).toBe(false);
  });

  it("opens the round window instead when email is off — no one would hear of a round sent from here", async () => {
    const fetchMock = stubApi({});
    const handlers = await mountSummary(makeActive({ state: "draft", actions: ["edit", "send", "discard"] }), [], false);
    await clickTestId("round-send");
    expect(listCalls(fetchMock)).toEqual([]);
    expect(handlers.onEdit).toHaveBeenCalledTimes(1);
  });

  it("asks before it closes a round, since it cannot be opened again", async () => {
    const closed = makeRound({ state: "closed" });
    const fetchMock = stubApi({ "POST /api/review/rounds/31/close": () => json(200, closed) });
    const handlers = await mountSummary(makeActive({ actions: ["edit", "close"] }));
    await clickTestId("round-close");
    expect(readTestId("round-summary")).toContain(MESSAGES.en["review.round-close-confirm"]);
    await clickTestId("round-confirm-cancel");
    expect(listCalls(fetchMock)).toEqual([]);
    await clickTestId("round-close");
    await clickTestId("round-close-confirm");
    expect(handlers.onChanged).toHaveBeenCalledWith(closed);
  });

  it("asks before it discards a draft, and reads the rounds again after", async () => {
    const fetchMock = stubApi({ "DELETE /api/review/rounds/31": () => new Response(null, { status: 204 }) });
    const handlers = await mountSummary(makeActive({ state: "draft", actions: ["edit", "send", "discard"] }));
    await clickTestId("round-discard");
    expect(listCalls(fetchMock)).toEqual([]);
    await clickTestId("round-discard-confirm");
    expect(handlers.onReload).toHaveBeenCalledTimes(1);
    expect(handlers.onChanged).not.toHaveBeenCalled();
  });

  it("offers to ask for a review when no round is on, only to those who may", async () => {
    const handlers = await mountSummary(null, ["open_round"]);
    await clickTestId("round-open");
    expect(handlers.onEdit).toHaveBeenCalledTimes(1);
  });

  it("takes no room when there is nothing to say", async () => {
    await mountSummary(null);
    expect(hasTestId("round-summary")).toBe(false);
  });

  it("folds a long list of reviewers and opens it on demand", async () => {
    const reviewers = Array.from({ length: 9 }, (_, index) => ({ person: makePerson(`p${index}`), requested_at: null, done_at: null }));
    await mountSummary(makeActive({ reviewers }));
    const countShown = () => document.querySelectorAll('[data-testid^="round-person-"]').length;
    expect(countShown()).toBe(5);
    expect(readTestId("round-people-toggle")).toBe("+4 more");
    await clickTestId("round-people-toggle");
    expect(countShown()).toBe(9);
    expect(findTestId("round-people-toggle").getAttribute("aria-expanded")).toBe("true");
  });
});
