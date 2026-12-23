// 판 단추 시험 — 서버 actions만 따라 그리고, 얼림 앞에서 글을 먼저 저장하고 안 닫힌 의견과 저장하지 못해 남긴 글을 묻고, 막힘 · 얼림 풀기 · 발행 · 다음 판 열기 흐름과 화면이 서버보다 낡았을 때를 fetch 스텁으로 본다.
import { act, useState } from "react";
import { describe, expect, it, vi } from "vitest";

import type { RevisionAction, RevisionDetail } from "@/lib/api-documents";
import type { ThreadView } from "@/lib/api-review";
import { MESSAGES } from "@/lib/i18n-messages";
import { buildKeptTextKey, forgetText, keepText } from "@/lib/kept-text";
import { trackLastSave } from "@/lib/last-saves";
import { changeValue, clickTestId, findTestId, hasTestId, json, listCalls, readTestId, renderUi, settle, stubApi, installDomHarness } from "@/test-utils/dom-harness";
import { makeAiState } from "@/test-utils/pair-fixtures";
import { GENERAL_ANCHOR, makeOrigin, makeThread } from "@/test-utils/review-fixtures";

import { RevisionActions } from "./revision-actions";

const FREEZE = "POST /api/revisions/7/freeze";
const THREADS = "GET /api/revisions/7/review/threads"; // 두 언어 모두 — lang 없이
const AI_STATE = "GET /api/ai/revisions/7"; // 얼리기 앞에서 AI 번역 확인의 수도 읽는다 — 알리기만 한다
const UNFREEZE = "POST /api/revisions/7/unfreeze";
const PUBLISH = "POST /api/revisions/7/publish";
const OPEN_NEXT = "POST /api/documents/3/revisions";

installDomHarness();

function makeRevision(actions: RevisionAction[], extra: Partial<RevisionDetail> = {}): RevisionDetail {
  return {
    id: 7,
    document: { id: 3, doc_no: null, title: "Gloves", kind: "SOP" },
    seq: 1,
    state: "draft",
    rev: null,
    rule_set: { id: 1, version: 1 },
    frozen_at: null,
    published_at: null,
    approved_on: null,
    effective_on: null,
    sources: [],
    actions,
    steps: [],
    addable_langs: [],
    review: { round: null, open_counts: {}, closed_no: null },
    imported: null,
    previous: null,
    next_rev: null,
    reimport: null,
    ...extra,
  };
}

/** 얼리기 앞에서 읽는 의견들 */
function giveThreads(threads: ThreadView[]) {
  return () => json(200, { versions: { ko: 1 }, threads });
}

function mountActions(actions: RevisionAction[], extra: Partial<Parameters<typeof RevisionActions>[0]> = {}) {
  const handlers = { onChanged: vi.fn(), onOpenedNext: vi.fn(), onSelectBlocker: vi.fn() };
  const view = renderUi(<RevisionActions revision={makeRevision(actions)} {...handlers} {...extra} />);
  return { handlers, view };
}

describe("RevisionActions — buttons follow the server's actions", () => {
  it("draws no button for an empty list", async () => {
    const { view } = mountActions([]);
    await view;
    for (const action of ["freeze", "unfreeze", "publish", "open_next"]) expect(hasTestId(`revision-action-${action}`)).toBe(false);
  });

  it("draws exactly the buttons of the list — the next step as a button, the rest behind ⋯", async () => {
    const { view } = mountActions(["unfreeze", "publish"]);
    await view;
    expect(hasTestId("revision-action-freeze")).toBe(false);
    expect(findTestId("revision-action-publish").className).toContain("bg-primary");
    expect(readTestId("revision-action-publish")).toBe(MESSAGES.en["revision.action.publish"]);
    expect(hasTestId("revision-action-unfreeze")).toBe(false);
    await clickTestId("revision-more");
    expect(readTestId("revision-action-unfreeze")).toBe(MESSAGES.en["revision.action.unfreeze"]);
  });

  it("puts what the screen adds behind ⋯ too, even when the server offers only the primary step", async () => {
    const onSelect = vi.fn();
    const { view } = mountActions(["freeze"], { menuItems: [{ testId: "ask-review", label: "Ask", onSelect }] });
    await view;
    expect(hasTestId("ask-review")).toBe(false);
    await clickTestId("revision-more");
    await clickTestId("ask-review");
    expect(onSelect).toHaveBeenCalledTimes(1);
    expect(hasTestId("ask-review")).toBe(false);
  });

  it("draws no ⋯ when the server offers only the primary step, and steps back when something else comes first", async () => {
    const { view } = mountActions(["freeze"], { primaryVariant: "secondary" });
    await view;
    expect(findTestId("revision-action-freeze").className).not.toContain("bg-primary");
    expect(hasTestId("revision-more")).toBe(false);
  });
});

describe("RevisionActions — freeze", () => {
  /** 저장 · 잠금 · 요청을 일어난 차례로 적는다 */
  function recordSteps(answers: { freeze?: () => Response; flush?: () => { ok: true } | { ok: false; failure: unknown }; threads?: ThreadView[] } = {}) {
    const steps: string[] = [];
    stubApi({
      [AI_STATE]: () => json(200, makeAiState()),
      [THREADS]: () => {
        steps.push("read comments");
        return giveThreads(answers.threads ?? [])();
      },
      [FREEZE]: () => {
        steps.push("freeze");
        return answers.freeze?.() ?? json(200, makeRevision([]));
      },
    });
    const flush = async () => {
      steps.push("save");
      return answers.flush?.() ?? { ok: true as const };
    };
    return { steps, flush, onFreezing: (isFreezing: boolean) => steps.push(isFreezing ? "lock" : "unlock") };
  }

  it("saves the typing first, and once more behind the lock right before it freezes", async () => {
    const { steps, ...props } = recordSteps();
    const { handlers, view } = mountActions(["freeze"], props);
    await view;
    await clickTestId("revision-action-freeze");
    expect(steps).toEqual(["save", "read comments", "lock", "save", "freeze"]); // 얼린 뒤에는 풀지 않는다 — 판이 다시 읽혀 편집기가 새로 뜬다
    expect(handlers.onChanged).toHaveBeenCalledTimes(1);
  });

  it("has the source locked before that last save looks at the text — a key pressed in between would be lost", async () => {
    const seen: boolean[] = [];
    function Host() {
      const [isLocked, setIsLocked] = useState(false);
      const flush = async () => {
        seen.push(hasTestId("locked"));
        return { ok: true as const };
      };
      return (
        <>
          {isLocked ? <p data-testid="locked" /> : null}
          <RevisionActions revision={makeRevision(["freeze"])} flush={flush} onFreezing={setIsLocked} onChanged={() => {}} onOpenedNext={() => {}} onSelectBlocker={() => {}} />
        </>
      );
    }
    stubApi({ [AI_STATE]: () => json(200, makeAiState()), [THREADS]: giveThreads([]), [FREEZE]: () => json(200, makeRevision([])) });
    await renderUi(<Host />);
    await clickTestId("revision-action-freeze");
    expect(seen).toEqual([false, true]);
  });

  it("cannot be pressed twice while it freezes, and can be again after a refusal — and says so to the screen", async () => {
    let refuse: (response: Response) => void = () => {};
    stubApi({ [AI_STATE]: () => json(200, makeAiState()), [THREADS]: giveThreads([makeThread(1)]), [FREEZE]: () => new Promise<Response>((resolve) => (refuse = resolve)) });
    const onBusy = vi.fn<(isBusy: boolean) => void>();
    const { view } = mountActions(["freeze"], { onBusy });
    await view;
    await clickTestId("revision-action-freeze");
    expect(onBusy.mock.calls).toEqual([[true], [false]]); // 묻는 동안은 창이 화면을 막는다
    await clickTestId("freeze-open-threads-confirm");
    expect(onBusy).toHaveBeenLastCalledWith(true);
    expect(findTestId<HTMLButtonElement>("revision-action-freeze").disabled).toBe(true);
    await act(async () => refuse(json(409, { detail: { code: "revision_not_draft" } })));
    await settle();
    expect(onBusy).toHaveBeenLastCalledWith(false);
    expect(findTestId<HTMLButtonElement>("revision-action-freeze").disabled).toBe(false);
  });

  it("does not start while the screen is moving to the other language", async () => {
    const { view } = mountActions(["unfreeze", "publish"], { isBlocked: true });
    await view;
    expect(["revision-action-publish", "revision-more"].map((id) => findTestId<HTMLButtonElement>(id).disabled)).toEqual([true, true]);
  });

  it("saves what was typed while it asked about the open comments", async () => {
    const { steps, ...props } = recordSteps({ threads: [makeThread(1)] });
    const { view } = mountActions(["freeze"], props);
    await view;
    await clickTestId("revision-action-freeze");
    expect(steps).toEqual(["save", "read comments"]);
    await clickTestId("freeze-open-threads-confirm");
    expect(steps.slice(2)).toEqual(["lock", "save", "freeze"]);
  });

  it("stops, unlocks and says why when the last save fails", async () => {
    let saves = 0;
    const { steps, ...props } = recordSteps({ flush: () => ((saves += 1) === 1 ? { ok: true } : { ok: false, failure: new Error("offline") }) });
    const { handlers, view } = mountActions(["freeze"], props);
    await view;
    await clickTestId("revision-action-freeze");
    expect(steps).toEqual(["save", "read comments", "lock", "save", "unlock"]);
    expect(readTestId("revision-action-note")).toBe(`Your latest typing could not be saved first — ${MESSAGES.en["error.network"]}`);
    expect(handlers.onChanged).not.toHaveBeenCalled();
    expect(findTestId<HTMLButtonElement>("revision-action-freeze").disabled).toBe(false);
  });

  it("unlocks when the server refuses to freeze", async () => {
    const { steps, ...props } = recordSteps({ freeze: () => json(409, { detail: { code: "revision_not_draft" } }) });
    const { view } = mountActions(["freeze"], props);
    await view;
    await clickTestId("revision-action-freeze");
    expect(steps.slice(-2)).toEqual(["freeze", "unlock"]);
  });

  it("does not freeze and says why when the text could not be saved", async () => {
    const fetchMock = stubApi({});
    const flush = vi.fn(async () => ({ ok: false as const, failure: new Error("offline") }));
    const { handlers, view } = mountActions(["freeze"], { flush });
    await view;
    await clickTestId("revision-action-freeze");
    expect(listCalls(fetchMock)).toEqual([]);
    expect(handlers.onChanged).not.toHaveBeenCalled();
    expect(readTestId("revision-action-note")).toContain(MESSAGES.en["error.network"]);
  });

  it("lists the blocking checks by language, line and text and jumps to the one that is picked", async () => {
    stubApi({
      [AI_STATE]: () => json(200, makeAiState()),
      [THREADS]: giveThreads([]),
      [FREEZE]: () =>
        json(409, {
          detail: {
            code: "checks_blocking",
            issues: [
              { lang: "en", code: "freeze_rev", line: 0, args: {} },
              { lang: "ko", code: "freeze_doc_no", line: 0, args: {} },
            ],
          },
        }),
    });
    const { handlers, view } = mountActions(["freeze"]);
    await view;
    await clickTestId("revision-action-freeze");
    expect(handlers.onChanged).not.toHaveBeenCalled();
    expect(readTestId("freeze-blocked-item-0")).toContain(MESSAGES.en["lang.en"]);
    expect(readTestId("freeze-blocked-item-0")).toContain(MESSAGES.en["check.freeze_rev"]);
    expect(readTestId("freeze-blocked-item-1")).toContain(MESSAGES.en["lang.ko"]);

    await clickTestId("freeze-blocked-item-1");
    expect(handlers.onSelectBlocker).toHaveBeenCalledWith({ lang: "ko", code: "freeze_doc_no", line: 0, args: {} });
    expect(hasTestId("freeze-blocked")).toBe(false);
  });

  it("shows the server's reason when freezing is refused for another cause", async () => {
    stubApi({ [AI_STATE]: () => json(200, makeAiState()), [THREADS]: giveThreads([]), [FREEZE]: () => json(409, { detail: { code: "revision_not_draft" } }) });
    const { view } = mountActions(["freeze"]);
    await view;
    await clickTestId("revision-action-freeze");
    expect(readTestId("revision-action-note")).toBe(MESSAGES.en["rule.revision_not_draft"]);
    expect(hasTestId("freeze-blocked")).toBe(false);
  });
});

describe("RevisionActions — comments still open when freezing", () => {
  const OPEN = [
    makeThread(1, { lang: "en", kind: "suggestion", quote: "0.5%", suggestion_text: "0.3%" }),
    makeThread(2, { anchor: GENERAL_ANCHOR, quote: "" }),
    makeThread(3, { kind: "follow_up", quote: "", origin: makeOrigin({ quote: "wipe", suggestion_text: "clean" }), messages: [] }),
    makeThread(5, { kind: "follow_up", quote: "", origin: makeOrigin({ quote: "rinse", suggestion_text: "wash", is_undone: true }), messages: [] }),
  ];

  it("asks first, counting the open comments of both languages, and freezes only after a yes", async () => {
    const fetchMock = stubApi({ [AI_STATE]: () => json(200, makeAiState()), [THREADS]: giveThreads([...OPEN, makeThread(4, { state: "resolved" })]), [FREEZE]: () => json(200, makeRevision([])) });
    const { handlers, view } = mountActions(["freeze"]);
    await view;
    await clickTestId("revision-action-freeze");
    expect(findTestId("freeze-open-threads-dialog").querySelector("h2")?.textContent).toBe("4 comments are still open");
    expect(readTestId("freeze-open-threads-count")).toBe("4");
    expect([1, 2, 3, 5].map((id) => readTestId(`freeze-open-threads-item-${id}`))).toEqual([
      `${MESSAGES.en["lang.en"]}Seojun Lee: “0.5%”${MESSAGES.en["review.suggestion"]}`,
      `${MESSAGES.en["lang.ko"]}Seojun Lee: ${MESSAGES.en["review.general"]}`,
      `${MESSAGES.en["lang.ko"]}${MESSAGES.en["review.follow-up"]}: “wipe”`,
      `${MESSAGES.en["lang.ko"]}${MESSAGES.en["review.undo-task"]}: “rinse”`,
    ]);
    expect(listCalls(fetchMock)).toEqual([THREADS, AI_STATE]);

    await clickTestId("freeze-open-threads-confirm");
    expect(listCalls(fetchMock)).toEqual([THREADS, AI_STATE, FREEZE]);
    expect(handlers.onChanged).toHaveBeenCalledTimes(1);
    expect(hasTestId("freeze-open-threads-dialog")).toBe(false);
  });

  it("does nothing on Cancel, and reads the comments again the next time", async () => {
    let threads = OPEN.slice(0, 1);
    const fetchMock = stubApi({ [AI_STATE]: () => json(200, makeAiState()), [THREADS]: () => giveThreads(threads)(), [FREEZE]: () => json(200, makeRevision([])) });
    const { handlers, view } = mountActions(["freeze"]);
    await view;
    await clickTestId("revision-action-freeze");
    expect(findTestId("freeze-open-threads-dialog").querySelector("h2")?.textContent).toBe(MESSAGES.en["review.freeze.title-1"]);
    await clickTestId("freeze-open-threads-cancel");
    expect(hasTestId("freeze-open-threads-dialog")).toBe(false);
    expect(handlers.onChanged).not.toHaveBeenCalled();

    threads = [];
    await clickTestId("revision-action-freeze");
    expect(listCalls(fetchMock)).toEqual([THREADS, AI_STATE, THREADS, AI_STATE, FREEZE]);
  });

  it("says when the comments could not be read, and still lets the writer freeze", async () => {
    const fetchMock = stubApi({ [AI_STATE]: () => json(200, makeAiState()), [THREADS]: () => json(500, { detail: "boom" }), [FREEZE]: () => json(200, makeRevision([])) });
    const { handlers, view } = mountActions(["freeze"], { onViewThreads: vi.fn() });
    await view;
    await clickTestId("revision-action-freeze");
    expect(readTestId("freeze-open-threads-unknown")).toContain(MESSAGES.en["status.500"]);
    expect(hasTestId("freeze-open-threads-count")).toBe(false);
    expect(hasTestId("freeze-open-threads-view")).toBe(false);
    await clickTestId("freeze-open-threads-confirm");
    expect(listCalls(fetchMock)).toEqual([THREADS, AI_STATE, FREEZE]);
    expect(handlers.onChanged).toHaveBeenCalledTimes(1);
  });

  it("goes to the comments instead, when the screen can show them", async () => {
    stubApi({ [AI_STATE]: () => json(200, makeAiState()), [THREADS]: giveThreads(OPEN) });
    const onViewThreads = vi.fn<(open: readonly ThreadView[]) => void>();
    const { handlers, view } = mountActions(["freeze"], { onViewThreads });
    await view;
    await clickTestId("revision-action-freeze");
    await clickTestId("freeze-open-threads-view");
    expect(onViewThreads.mock.lastCall?.[0].map(({ id }) => id)).toEqual([1, 2, 3, 5]);
    expect(hasTestId("freeze-open-threads-dialog")).toBe(false);
    expect(handlers.onChanged).not.toHaveBeenCalled();
  });

  it("lists a few of many and still shows the blocking checks after a yes", async () => {
    const many = Array.from({ length: 7 }, (_, index) => makeThread(index + 1));
    stubApi({
      [AI_STATE]: () => json(200, makeAiState()),
      [THREADS]: giveThreads(many),
      [FREEZE]: () => json(409, { detail: { code: "checks_blocking", issues: [{ lang: "ko", code: "freeze_rev", line: 0, args: {} }] } }),
    });
    const { view } = mountActions(["freeze"]);
    await view;
    await clickTestId("revision-action-freeze");
    expect(document.querySelectorAll('[data-testid^="freeze-open-threads-item-"]')).toHaveLength(5);
    expect(readTestId("freeze-open-threads-dialog")).toContain("and 2 more");
    expect(hasTestId("freeze-open-threads-view")).toBe(false); // 갈 곳을 주지 않은 화면
    await clickTestId("freeze-open-threads-confirm");
    expect(hasTestId("freeze-blocked-item-0")).toBe(true);
  });
});

describe("RevisionActions — text that was never saved when freezing", () => {
  const KOREAN = buildKeptTextKey("dev.admin", 7, "ko"); // 인증 층 밖의 사람은 고른 dev 사용자

  it("asks first, naming the languages it is in, and freezes only after a yes", async () => {
    const fetchMock = stubApi({ [AI_STATE]: () => json(200, makeAiState()), [THREADS]: giveThreads([]), [FREEZE]: () => json(200, makeRevision([])) });
    for (const key of [KOREAN, buildKeptTextKey("dev.admin", 7, "en")]) keepText(key, "친 글\n");
    const { handlers, view } = mountActions(["freeze"], { onViewThreads: vi.fn() }); // flush 없이 — 판 목록에서 얼릴 때처럼
    await view;
    await clickTestId("revision-action-freeze");
    expect(findTestId("freeze-open-threads-dialog").querySelector("h2")?.textContent).toBe(MESSAGES.en["review.freeze.kept-title"]);
    expect(readTestId("freeze-kept-text")).toContain("English, 한국어");
    expect(["freeze-open-threads-count", "freeze-open-threads-view", "freeze-open-threads-unknown"].filter(hasTestId)).toEqual([]);
    expect(listCalls(fetchMock)).toEqual([THREADS, AI_STATE]);

    await clickTestId("freeze-open-threads-confirm");
    expect(listCalls(fetchMock)).toEqual([THREADS, AI_STATE, FREEZE]);
    expect(handlers.onChanged).toHaveBeenCalledTimes(1);
  });

  it("says it together with the open comments, or that they could not be read", async () => {
    let answer = giveThreads([makeThread(1)]);
    stubApi({ [AI_STATE]: () => json(200, makeAiState()), [THREADS]: () => answer() });
    keepText(KOREAN, "친 글\n");
    const { view } = mountActions(["freeze"]);
    await view;
    await clickTestId("revision-action-freeze");
    expect(findTestId("freeze-open-threads-dialog").querySelector("h2")?.textContent).toBe(MESSAGES.en["review.freeze.title-1"]);
    expect(["freeze-kept-text", "freeze-open-threads-item-1"].map(hasTestId)).toEqual([true, true]);
    await clickTestId("freeze-open-threads-cancel");

    answer = () => json(500, {});
    await clickTestId("revision-action-freeze");
    expect(["freeze-kept-text", "freeze-open-threads-unknown"].map(hasTestId)).toEqual([true, true]);
  });

  it("does not ask about another revision, or about someone else's text", async () => {
    const fetchMock = stubApi({ [AI_STATE]: () => json(200, makeAiState()), [THREADS]: giveThreads([]), [FREEZE]: () => json(200, makeRevision([])) });
    for (const key of [buildKeptTextKey("dev.admin", 8, "ko"), buildKeptTextKey("qa.lead", 7, "ko")]) keepText(key, "친 글\n");
    const { view } = mountActions(["freeze"]);
    await view;
    await clickTestId("revision-action-freeze");
    expect(listCalls(fetchMock)).toEqual([THREADS, AI_STATE, FREEZE]);
  });

  it("waits for the save that was sent on leaving the other language, and asks nothing when that got in", async () => {
    const fetchMock = stubApi({ [AI_STATE]: () => json(200, makeAiState()), [THREADS]: giveThreads([]), [FREEZE]: () => json(200, makeRevision([])) });
    let endLeaving: () => void = () => {};
    keepText(KOREAN, "친 글\n");
    trackLastSave(7, "ko", new Promise<void>((resolve) => (endLeaving = resolve)));
    const { view } = mountActions(["freeze"]);
    await view;
    await clickTestId("revision-action-freeze");
    expect(listCalls(fetchMock)).toEqual([]);
    expect(findTestId<HTMLButtonElement>("revision-action-freeze").disabled).toBe(true);

    forgetText(KOREAN, "친 글\n");
    await act(async () => endLeaving());
    await settle();
    expect(listCalls(fetchMock)).toEqual([THREADS, AI_STATE, FREEZE]);
  });
});

describe("RevisionActions — unfreeze", () => {
  it("asks for a reason, blocks a blank one and sends the trimmed reason", async () => {
    const fetchMock = stubApi({ [UNFREEZE]: () => json(200, makeRevision([])) });
    const { handlers, view } = mountActions(["unfreeze", "publish"]);
    await view;
    await clickTestId("revision-more");
    await clickTestId("revision-action-unfreeze");
    expect(findTestId<HTMLButtonElement>("unfreeze-confirm").disabled).toBe(true);

    await changeValue("unfreeze-reason", "   ");
    expect(findTestId<HTMLButtonElement>("unfreeze-confirm").disabled).toBe(true);
    await changeValue("unfreeze-reason", "  fix a typo  ");
    await clickTestId("unfreeze-confirm");
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toEqual({ reason: "fix a typo" });
    expect(handlers.onChanged).toHaveBeenCalledTimes(1);
    expect(hasTestId("unfreeze-dialog")).toBe(false);
  });
});

describe("RevisionActions — publish", () => {
  it("sends the approval and effective dates", async () => {
    const fetchMock = stubApi({ [PUBLISH]: () => json(200, makeRevision([])) });
    const { handlers, view } = mountActions(["unfreeze", "publish"]);
    await view;
    await clickTestId("revision-action-publish");
    expect(findTestId<HTMLButtonElement>("publish-confirm").disabled).toBe(true);

    await changeValue("publish-approved-on", "2026-12-01");
    await changeValue("publish-effective-on", "2026-12-15");
    await clickTestId("publish-confirm");
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toEqual({ approved_on: "2026-12-01", effective_on: "2026-12-15" });
    expect(handlers.onChanged).toHaveBeenCalledTimes(1);
  });

  it("fills in the dates of a revision EQUIS has in use, and lets the person change them", async () => {
    const fetchMock = stubApi({ [PUBLISH]: () => json(200, makeRevision([])) });
    const equis = { number: "SOP-001", state: "found" as const, title: "", department: "", current: null, next: null, retired: null, url: null, checked_at: null };
    const match = { state: "current" as const, version: "5.0", status: "Effective", approved_on: "2026-12-23", effective_on: "2027-01-04" };
    await mountActions(["publish"], { revision: makeRevision(["publish"], { rev: "5", equis, equis_match: match }) }).view;
    await clickTestId("revision-action-publish");
    expect(readTestId("publish-equis")).toBe(`${MESSAGES.en["publish.equis-approved"]}SOP-001 · 5.0 Effective`);
    await changeValue("publish-effective-on", "2027-01-05");
    await clickTestId("publish-confirm");
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toEqual({ approved_on: "2026-12-23", effective_on: "2027-01-05" });
  });

  it("says that EQUIS does not have the revision yet, and leaves the dates to the person", async () => {
    stubApi({});
    const equis = { number: "SOP-001", state: "not_found" as const, title: "", department: "", current: null, next: null, retired: null, url: null, checked_at: null };
    await mountActions(["publish"], { revision: makeRevision(["publish"], { rev: "5", equis, equis_match: null }) }).view;
    await clickTestId("revision-action-publish");
    expect(readTestId("publish-equis")).toContain("Rev. 5");
    expect(findTestId<HTMLInputElement>("publish-approved-on").value).toBe("");
  });

  it("keeps the window open with the server's reason when the dates are out of order", async () => {
    stubApi({ [PUBLISH]: () => json(422, { detail: { code: "dates_order" } }) });
    const { handlers, view } = mountActions(["publish"]);
    await view;
    await clickTestId("revision-action-publish");
    await changeValue("publish-approved-on", "2026-12-15");
    await changeValue("publish-effective-on", "2026-12-01");
    await clickTestId("publish-confirm");
    expect(readTestId("publish-error")).toBe(MESSAGES.en["rule.dates_order"]);
    expect(handlers.onChanged).not.toHaveBeenCalled();
  });
});

describe("RevisionActions — next revision", () => {
  it("asks for the new Rev. first, offering the one the server suggests, and hands over the new revision", async () => {
    const fetchMock = stubApi({ [OPEN_NEXT]: () => json(201, { ...makeRevision([]), id: 8 }) });
    const { handlers, view } = mountActions(["open_next"], { revision: makeRevision(["open_next"], { rev: "5.0", next_rev: "6.0" }) });
    await view;
    await clickTestId("revision-action-open_next");
    expect(fetchMock).not.toHaveBeenCalled();
    expect(findTestId<HTMLInputElement>("next-revision-rev").value).toBe("6.0");
    await changeValue("next-revision-rev", " 5.1 ");
    await clickTestId("next-revision-confirm");
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toEqual({ rev: "5.1" });
    expect(handlers.onOpenedNext).toHaveBeenCalledWith(8);
  });

  it("does not start without a number", async () => {
    stubApi({});
    await mountActions(["open_next"], { revision: makeRevision(["open_next"], { rev: "A", next_rev: "" }) }).view;
    await clickTestId("revision-action-open_next");
    expect(findTestId<HTMLButtonElement>("next-revision-confirm").disabled).toBe(true);
  });

  it("says why when a revision is already open", async () => {
    stubApi({ [OPEN_NEXT]: () => json(409, { detail: { code: "revision_open" } }) });
    const { handlers, view } = mountActions(["open_next"], { revision: makeRevision(["open_next"], { next_rev: "2" }) });
    await view;
    await clickTestId("revision-action-open_next");
    await clickTestId("next-revision-confirm");
    expect(readTestId("next-revision-error")).toBe(MESSAGES.en["rule.revision_open"]);
    expect(handlers.onOpenedNext).not.toHaveBeenCalled();
  });
});

describe("RevisionActions — when the screen may be behind the server", () => {
  const PRESS: [RevisionAction, string, () => Promise<void>][] = [
    ["freeze", FREEZE, () => clickTestId("revision-action-freeze")],
    [
      "unfreeze",
      UNFREEZE,
      async () => {
        await clickTestId("revision-more");
        await clickTestId("revision-action-unfreeze");
        await changeValue("unfreeze-reason", "fix a typo");
        await clickTestId("unfreeze-confirm");
      },
    ],
    [
      "publish",
      PUBLISH,
      async () => {
        await clickTestId("revision-action-publish");
        await changeValue("publish-approved-on", "2026-12-01");
        await changeValue("publish-effective-on", "2026-12-15");
        await clickTestId("publish-confirm");
      },
    ],
    [
      "open_next",
      OPEN_NEXT,
      async () => {
        await clickTestId("revision-action-open_next");
        await changeValue("next-revision-rev", "2");
        await clickTestId("next-revision-confirm");
      },
    ],
  ];
  const CONFIRM: Partial<Record<RevisionAction, string>> = { unfreeze: "unfreeze-confirm", publish: "publish-confirm", open_next: "next-revision-confirm" };

  it.each(PRESS)("reads the revision again when only the answer was lost, for the server may have done it: %s", async (action, key, press) => {
    let presses = 0;
    stubApi({ [AI_STATE]: () => json(200, makeAiState()), [THREADS]: giveThreads([]), [key]: () => ((presses += 1) === 1 ? json(504, {}) : Promise.reject(new TypeError("network down"))) });
    const { handlers, view } = mountActions([action]);
    await view;
    await press();
    expect(handlers.onChanged).toHaveBeenCalledTimes(1);
    const confirm = CONFIRM[action];
    if (confirm) await clickTestId(confirm); // 창은 쓴 것을 든 채 남는다
    else await press();
    expect(handlers.onChanged).toHaveBeenCalledTimes(2);
    expect(handlers.onOpenedNext).not.toHaveBeenCalled();
  });

  const REFUSED: Record<RevisionAction, string> = { freeze: "revision_not_draft", unfreeze: "not_frozen", publish: "not_frozen", open_next: "revision_open" };

  it.each(PRESS)("reads it again when the server says the revision is past that already: %s", async (action, key, press) => {
    stubApi({ [AI_STATE]: () => json(200, makeAiState()), [THREADS]: giveThreads([]), [key]: () => json(409, { detail: { code: REFUSED[action] } }) });
    const { handlers, view } = mountActions([action]);
    await view;
    await press();
    expect(document.body.textContent).toContain(MESSAGES.en[`rule.${REFUSED[action]}`]);
    expect(handlers.onChanged).toHaveBeenCalledTimes(1);
  });

  it.each(PRESS)("does not when the server said no for another reason: %s", async (action, key, press) => {
    stubApi({ [AI_STATE]: () => json(200, makeAiState()), [THREADS]: giveThreads([]), [key]: () => json(403, { detail: { code: "not_allowed" } }) });
    const { handlers, view } = mountActions([action]);
    await view;
    await press();
    expect(document.body.textContent).toContain(MESSAGES.en["rule.not_allowed"]);
    expect(handlers.onChanged).not.toHaveBeenCalled();
  });
});

describe("RevisionActions — what the AI translation check found when freezing", () => {
  const CHECK = { seen: 8, suspects: 2, unseen: 3, skipped: {}, batches: [] };

  async function askToFreeze(state: ReturnType<typeof makeAiState> | null) {
    const fetchMock = stubApi({
      [THREADS]: giveThreads([]),
      [AI_STATE]: () => (state ? json(200, state) : json(503, {})),
      [FREEZE]: () => json(200, makeRevision([])),
    });
    const { handlers, view } = mountActions(["freeze"]);
    await view;
    await clickTestId("revision-action-freeze");
    return { fetchMock, handlers };
  }

  it("lets the person know about suspicions and pairs not seen, without stopping the freeze", async () => {
    const { fetchMock, handlers } = await askToFreeze(makeAiState([], { check: CHECK }));
    expect(findTestId("freeze-open-threads-dialog").querySelector("h2")?.textContent).toBe(MESSAGES.en["review.freeze.ai-title"]);
    expect(readTestId("freeze-ai-suspects")).toBe("Places to look at again: 2");
    expect(readTestId("freeze-ai-unseen")).toBe("Paragraphs not checked: 3");
    expect(listCalls(fetchMock)).not.toContain(FREEZE);
    await clickTestId("freeze-open-threads-confirm");
    expect(listCalls(fetchMock)).toContain(FREEZE);
    expect(handlers.onChanged).toHaveBeenCalledTimes(1);
  });

  it("leaves out a line whose number is zero, and tells only the suspicions when AI is off", async () => {
    await askToFreeze(makeAiState([], { is_on: false, check: CHECK }));
    expect(readTestId("freeze-ai-suspects")).toBe("Places to look at again: 2");
    expect(hasTestId("freeze-ai-unseen")).toBe(false);
  });

  it("does not ask at all when there is nothing to tell", async () => {
    const { fetchMock } = await askToFreeze(makeAiState([], { check: { ...CHECK, suspects: 0, unseen: 0 } }));
    expect(hasTestId("freeze-open-threads-dialog")).toBe(false);
    expect(listCalls(fetchMock)).toContain(FREEZE);
  });

  it("says it could not read the numbers, as it does for the comments, and still lets the person freeze", async () => {
    const { fetchMock, handlers } = await askToFreeze(null);
    expect(findTestId("freeze-open-threads-dialog").querySelector("h2")?.textContent).toBe(MESSAGES.en["review.freeze.ai-unread-title"]);
    expect(readTestId("freeze-ai-unread")).toBe("Could not read the numbers of the translation check. You can still confirm the revision.");
    expect(listCalls(fetchMock)).not.toContain(FREEZE);
    await clickTestId("freeze-open-threads-confirm");
    expect(listCalls(fetchMock)).toContain(FREEZE);
    expect(handlers.onChanged).toHaveBeenCalledTimes(1);
  });

  it("does not hold the freeze longer than five seconds for an answer that does not come", async () => {
    stubApi({ [THREADS]: giveThreads([]), [AI_STATE]: () => new Promise<Response>(() => undefined), [FREEZE]: () => json(200, makeRevision([])) });
    const { view } = mountActions(["freeze"]);
    await view;
    vi.useFakeTimers(); // 그리고 난 뒤에 — 그리기가 타이머로 기다린다
    try {
      await act(async () => findTestId("revision-action-freeze").click());
      await act(async () => vi.advanceTimersByTimeAsync(4_999));
      expect(hasTestId("freeze-open-threads-dialog")).toBe(false);
      await act(async () => vi.advanceTimersByTimeAsync(1));
      expect(hasTestId("freeze-ai-unread")).toBe(true);
    } finally {
      vi.useRealTimers();
    }
  });

  it("says nothing about a revision with one language — there is nothing to check", async () => {
    const fetchMock = stubApi({ [THREADS]: giveThreads([]), [AI_STATE]: () => json(409, { detail: { code: "pairs_need_two_langs" } }), [FREEZE]: () => json(200, makeRevision([])) });
    const { view } = mountActions(["freeze"]);
    await view;
    await clickTestId("revision-action-freeze");
    expect(hasTestId("freeze-open-threads-dialog")).toBe(false);
    expect(listCalls(fetchMock)).toContain(FREEZE);
  });
});
