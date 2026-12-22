// 의견 칸 시험 — 거르기(열린 것/모두 · 사람 · 이 문단만), 열린 수, 빈 목록의 까닭, 고른 카드는 거르기에 걸려도 남고 밖에서 고르면 그 카드로 구른다. 카드마다 하던 일(쓰던 답글 · 안 된 까닭)과 그것을 칸 밖에서 드는 길.
import { act, useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api";
import type { ThreadView } from "@/lib/api-review";
import { MESSAGES } from "@/lib/i18n-messages";
import { useUnsentWork } from "@/lib/use-unsent-work";
import { changeValue, clickTestId, findTestId, hasTestId, installDomHarness, readTestId, renderUi, settle } from "@/test-utils/dom-harness";
import { GENERAL_ANCHOR, makeAnchor, makeThread, WRITER } from "@/test-utils/review-fixtures";

import { ThreadPanel } from "./thread-panel";

installDomHarness();

const THREADS = [
  makeThread(1, { anchor: GENERAL_ANCHOR, quote: "" }),
  makeThread(2, { created_by: WRITER }),
  makeThread(3, { anchor: makeAnchor(0, 2, { block_id: "b-bbbb" }) }),
  makeThread(4, { state: "resolved" }),
];

type PanelProps = Omit<Parameters<typeof ThreadPanel>[0], "work">;

/** 카드마다 하던 일은 화면이 들고 넘긴다 */
function Panel(props: PanelProps) {
  const { cards } = useUnsentWork(5, "ko");
  return <ThreadPanel {...props} work={cards} />;
}

async function mountPanel(threads: ThreadView[] | null, extra: Partial<PanelProps> = {}) {
  await renderUi(
    <Panel
      threads={threads}
      error={null}
      selectedId={null}
      revealKey={null}
      focusBlockId={null}
      canWrite
      onSelect={() => undefined}
      onRequest={async () => undefined}
      {...extra}
    />,
  );
}

async function choose(id: string, value: string) {
  const select = findTestId<HTMLSelectElement>(id);
  await act(async () => {
    select.value = value;
    select.dispatchEvent(new Event("change", { bubbles: true }));
  });
  await settle();
}

function listShown(): string[] {
  return [...document.querySelectorAll<HTMLElement>("[data-thread-id]")].map((card) => card.dataset.threadId ?? "");
}

describe("ThreadPanel", () => {
  it("starts with open comments and filters by status, person and paragraph", async () => {
    await mountPanel(THREADS, { focusBlockId: "b-bbbb" });
    expect(readTestId("review-count")).toBe("3");
    expect(listShown()).toEqual(["1", "2", "3"]);
    await choose("review-filter-state", "all");
    expect(listShown()).toEqual(["1", "2", "3", "4"]);
    await choose("review-filter-person", "qa.jung");
    expect(listShown()).toEqual(["2"]);
    await choose("review-filter-person", "");
    await clickTestId("review-filter-block");
    expect(listShown()).toEqual(["3"]);
    expect(findTestId("review-filter-block").getAttribute("aria-pressed")).toBe("true");
  });

  it("offers the paragraph filter only when a paragraph is chosen", async () => {
    await mountPanel(THREADS);
    expect(findTestId<HTMLButtonElement>("review-filter-block").disabled).toBe(true);
  });

  it.each<[string, ThreadView[], Partial<PanelProps>, string]>([
    ["nothing yet, and I may write", [], {}, "review.empty-hint"],
    ["nothing yet, and I may only read", [], { canWrite: false }, "review.empty"],
    ["everything is closed", [makeThread(4, { state: "resolved" })], {}, "review.empty-open"],
  ])("says why it is empty: %s", async (_, threads, extra, key) => {
    await mountPanel(threads, extra);
    expect(readTestId("review-empty")).toBe(MESSAGES.en[key]);
  });

  it("says so when no comment is on the chosen paragraph", async () => {
    await mountPanel([makeThread(2)], { focusBlockId: "b-none" });
    await clickTestId("review-filter-block");
    expect(readTestId("review-empty")).toBe(MESSAGES.en["review.empty-filter"]);
  });

  it("shows a chosen comment the filters would hide, and scrolls to it", async () => {
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
      if (this instanceof HTMLElement && this.dataset.threadId === "4") return new DOMRect(0, 700, 380, 100);
      return new DOMRect(0, 100, 380, 400); // 칸 100–500
    });
    await mountPanel(THREADS, { selectedId: 4, revealKey: "4-1" });
    expect(findTestId("review-card-4").dataset.selected).toBe("true");
    expect(findTestId("review-card-4").parentElement?.scrollTop).toBe(700 + 100 - 500 + 8);
  });

  it("moves the cursor to a comment that was just left", async () => {
    await mountPanel(THREADS, { selectedId: 2, revealKey: "2-1", focusKey: "2" });
    expect(document.activeElement).toBe(findTestId("review-card-2"));
  });

  it("empties the reply box once the reply is in, and keeps it with the reason when it is not", async () => {
    let isRefused = true;
    const onRequest = vi.fn(async () => {
      if (isRefused) throw new ApiError(403, "review_not_participant", {}, "refused");
    });
    await mountPanel(THREADS, { selectedId: 2, onRequest });
    await changeValue("review-reply-input-2", "답글");
    await clickTestId("review-reply-submit-2");
    expect(readTestId("review-card-error-2")).toBe(MESSAGES.en["rule.review_not_participant"]);
    expect(findTestId<HTMLTextAreaElement>("review-reply-input-2").value).toBe("답글");

    isRefused = false;
    await clickTestId("review-reply-submit-2");
    expect(onRequest).toHaveBeenLastCalledWith(THREADS[1], { type: "reply", body: "답글" });
    expect(hasTestId("review-card-error-2")).toBe(false);
    expect(findTestId<HTMLTextAreaElement>("review-reply-input-2").value).toBe("");
  });

  it("finds half-written replies again after the whole panel was taken down", async () => {
    function Host() {
      const [isShown, setIsShown] = useState(true);
      return (
        <>
          <button type="button" data-testid="toggle" onClick={() => setIsShown((shown) => !shown)} />
          {isShown ? (
            <Panel
              threads={THREADS}
              error={null}
              selectedId={2}
              revealKey={null}
              focusBlockId={null}
              canWrite
              onSelect={() => undefined}
              onRequest={async () => undefined}
            />
          ) : null}
        </>
      );
    }
    await renderUi(<Host />);
    await changeValue("review-reply-input-2", "쓰던 답글");
    await clickTestId("toggle");
    expect(hasTestId("review-panel")).toBe(false);
    await clickTestId("toggle");
    expect(findTestId<HTMLTextAreaElement>("review-reply-input-2").value).toBe("쓰던 답글");
  });

  it("waits for the comments without calling them empty", async () => {
    await mountPanel(null);
    expect(hasTestId("review-threads-loading")).toBe(true);
    expect(hasTestId("review-empty")).toBe(false);
  });
});
