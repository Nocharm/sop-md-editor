// 판 단추 시험 — 서버 actions만 따라 그리고, 얼림 앞에서 글을 먼저 저장하고, 막힘 · 얼림 풀기 · 발행 · 다음 판 열기 흐름을 fetch 스텁으로 본다.
import { describe, expect, it, vi } from "vitest";

import type { RevisionAction, RevisionDetail } from "@/lib/api-documents";
import { MESSAGES } from "@/lib/i18n-messages";
import { changeValue, clickTestId, findTestId, hasTestId, json, listCalls, readTestId, renderUi, stubApi, installDomHarness } from "@/test-utils/dom-harness";

import { RevisionActions } from "./revision-actions";

const FREEZE = "POST /api/revisions/7/freeze";
const UNFREEZE = "POST /api/revisions/7/unfreeze";
const PUBLISH = "POST /api/revisions/7/publish";
const OPEN_NEXT = "POST /api/documents/3/revisions";

installDomHarness();

function makeRevision(actions: RevisionAction[]): RevisionDetail {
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
    addable_langs: [],
    review: { round: null, open_counts: {} },
  };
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

  it("draws exactly the buttons of the list", async () => {
    const { view } = mountActions(["unfreeze", "publish"]);
    await view;
    expect(hasTestId("revision-action-freeze")).toBe(false);
    expect(readTestId("revision-action-unfreeze")).toBe(MESSAGES.en["revision.action.unfreeze"]);
    expect(readTestId("revision-action-publish")).toBe(MESSAGES.en["revision.action.publish"]);
    expect(hasTestId("revision-action-open_next")).toBe(false);
  });

  it("puts the revision id after the test id when asked, for lists with several revisions", async () => {
    const { view } = mountActions(["freeze"], { testIdSuffix: "7" });
    await view;
    expect(hasTestId("revision-action-freeze-7")).toBe(true);
    expect(hasTestId("revision-action-freeze")).toBe(false);
  });
});

describe("RevisionActions — freeze", () => {
  it("saves the typed text first and freezes only after that", async () => {
    const order: string[] = [];
    const fetchMock = stubApi({ [FREEZE]: () => json(200, makeRevision([])) });
    const flush = vi.fn(async () => {
      order.push("flush");
      return { ok: true as const };
    });
    const { handlers, view } = mountActions(["freeze"], { flush });
    await view;
    await clickTestId("revision-action-freeze");
    expect(flush).toHaveBeenCalledTimes(1);
    expect(listCalls(fetchMock)).toEqual([FREEZE]);
    expect(order).toEqual(["flush"]);
    expect(handlers.onChanged).toHaveBeenCalledTimes(1);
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
    stubApi({ [FREEZE]: () => json(409, { detail: { code: "revision_not_draft" } }) });
    const { view } = mountActions(["freeze"]);
    await view;
    await clickTestId("revision-action-freeze");
    expect(readTestId("revision-action-note")).toBe(MESSAGES.en["rule.revision_not_draft"]);
    expect(hasTestId("freeze-blocked")).toBe(false);
  });
});

describe("RevisionActions — unfreeze", () => {
  it("asks for a reason, blocks a blank one and sends the trimmed reason", async () => {
    const fetchMock = stubApi({ [UNFREEZE]: () => json(200, makeRevision([])) });
    const { handlers, view } = mountActions(["unfreeze", "publish"]);
    await view;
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
  it("opens the next revision and hands over its id", async () => {
    stubApi({ [OPEN_NEXT]: () => json(201, { ...makeRevision([]), id: 8 }) });
    const { handlers, view } = mountActions(["open_next"]);
    await view;
    await clickTestId("revision-action-open_next");
    expect(handlers.onOpenedNext).toHaveBeenCalledWith(8);
  });

  it("says why when a revision is already open", async () => {
    stubApi({ [OPEN_NEXT]: () => json(409, { detail: { code: "revision_open" } }) });
    const { handlers, view } = mountActions(["open_next"]);
    await view;
    await clickTestId("revision-action-open_next");
    expect(readTestId("revision-action-note")).toBe(MESSAGES.en["rule.revision_open"]);
    expect(handlers.onOpenedNext).not.toHaveBeenCalled();
  });
});

describe("RevisionActions — split (editor header)", () => {
  it("shows the next step as the black primary button and the rest behind ⋯", async () => {
    const { view } = mountActions(["unfreeze", "publish"], { variant: "split" });
    await view;
    expect(findTestId("revision-action-publish").className).toContain("bg-primary");
    expect(hasTestId("revision-action-unfreeze")).toBe(false);
    await clickTestId("revision-more");
    expect(readTestId("revision-action-unfreeze")).toBe(MESSAGES.en["revision.action.unfreeze"]);
  });

  it("draws no ⋯ when the server offers only the primary step", async () => {
    const { view } = mountActions(["freeze"], { variant: "split" });
    await view;
    expect(hasTestId("revision-action-freeze")).toBe(true);
    expect(hasTestId("revision-more")).toBe(false);
  });

  it("opens the unfreeze dialog from the ⋯ menu", async () => {
    stubApi({});
    const { view } = mountActions(["unfreeze", "publish"], { variant: "split" });
    await view;
    await clickTestId("revision-more");
    await clickTestId("revision-action-unfreeze");
    expect(hasTestId("unfreeze-dialog")).toBe(true);
  });
});
