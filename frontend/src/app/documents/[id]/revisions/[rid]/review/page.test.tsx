// 검토 화면 시험 — 글 고르기(jsdom의 진짜 Selection) → 도구 → 의견 · 고침 제안 POST가 계약과 같음, 422에서 쓰던 글 유지, 문서가 바뀐 띠, 탭으로 돌아와 다시 읽기, 참여자가 아닐 때, 검토 끝, 칠한 글 ↔ 카드, 흐름도의 상자나 흐름도 전체를 누르거나 글쇠로 고르기.
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { CreateThreadInput, ReviewOverview, ThreadView } from "@/lib/api-review";
import { MESSAGES } from "@/lib/i18n-messages";
import { changeValue, clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, settle } from "@/test-utils/dom-harness";
import { GENERAL_ANCHOR, makeAnchor, makeMessage, makeRound, makeThread, WRITER } from "@/test-utils/review-fixtures";
import {
  COMMENT,
  CREATE,
  FLOW_HTML,
  HTML,
  installRangeBoxes,
  makeOverview,
  makeRevision,
  makeSource,
  makeThreads,
  OVERVIEW,
  pressKey,
  pressOn,
  PREVIEW,
  readBody,
  returnToTab,
  REVISION,
  selectText,
  SOURCE,
  stubPage,
  stubTwoLangs,
  SUGGESTION,
  THREADS,
} from "@/test-utils/review-page";

import ReviewPage from "./page";

const navigation = vi.hoisted(() => ({ query: "lang=ko", push: vi.fn<(href: string) => void>() }));
vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "9", rid: "5" }),
  useSearchParams: () => new URLSearchParams(navigation.query),
  useRouter: () => ({ push: navigation.push }),
}));

installDomHarness();

async function pressAt(element: Element): Promise<void> {
  await act(async () => {
    document.getSelection()?.removeAllRanges();
    element.dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: 10, clientY: 10 }));
  });
  await settle();
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] }); // 날짜만 — 마감 글이 시험하는 날에 따라 바뀌지 않게
  vi.setSystemTime(new Date("2026-12-22T15:00:00+09:00"));
  navigation.query = "lang=ko";
  navigation.push.mockReset(); // vi.restoreAllMocks는 vi.fn의 기록을 비우지 않는다
  installRangeBoxes();
});

afterEach(() => {
  vi.useRealTimers();
});

describe("ReviewPage — leaving a comment", () => {
  it("anchors the selected text and sends exactly what the contract asks for", async () => {
    const created = makeThread(3, { anchor: makeAnchor(4, 8), quote: "0.5% 이내로" });
    const list = [SUGGESTION, COMMENT];
    const fetchMock = stubPage({
      [THREADS]: () => json(200, makeThreads(list)),
      [CREATE]: () => {
        list.push(created);
        return json(201, created);
      },
    });
    await renderUi(<ReviewPage />);
    expect(hasTestId("review-toolbar")).toBe(false);
    await selectText("0.5%", " 이내로"); // 굵은 글씨를 가로질러, 뒤 빈칸 없이
    expect(hasTestId("review-toolbar-comment")).toBe(true);
    await clickTestId("review-toolbar-comment");

    expect(hasTestId("review-toolbar")).toBe(false);
    expect(readTestId("review-compose-quote")).toBe("0.5% 이내로");
    expect(document.activeElement).toBe(findTestId("review-compose-body"));
    await changeValue("review-compose-body", " 저울마다 다릅니다. ");
    await clickTestId("review-compose-submit");

    const input: CreateThreadInput = {
      lang: "ko",
      kind: "comment",
      anchor: { block_id: "b-aaaa", quote: "0.5% 이내로", prefix: "칭량은 ", suffix: " 한다.", start: 4 },
      suggestion_text: null,
      body: "저울마다 다릅니다.",
    };
    expect(readBody(fetchMock, CREATE)).toEqual(input);
    expect(hasTestId("review-compose")).toBe(false);
    expect(findTestId("review-card-3").dataset.selected).toBe("true");
    expect(document.activeElement).toBe(findTestId("review-card-3")); // 쓰기 칸이 사라진 뒤에도 글쇠로 이어 갈 자리
    expect(readTestId("review-count")).toBe("3");
  });

  it("suggests a change with the reason left out", async () => {
    const fetchMock = stubPage({ [CREATE]: () => json(201, SUGGESTION) });
    await renderUi(<ReviewPage />);
    await selectText("닦는다");
    await clickTestId("review-toolbar-suggest");
    await changeValue("review-compose-suggestion", "70% 에탄올로 닦는다");
    await clickTestId("review-compose-submit");
    expect(readBody(fetchMock, CREATE)).toEqual({
      lang: "ko",
      kind: "suggestion",
      anchor: { block_id: "b-bbbb", quote: "닦는다", prefix: "저울을 ", suffix: ".", start: 4 },
      suggestion_text: "70% 에탄올로 닦는다",
      body: "",
    });
  });

  it("comments on the whole document without a place", async () => {
    const fetchMock = stubPage({ [CREATE]: () => json(201, makeThread(3, { anchor: GENERAL_ANCHOR, quote: "" })) });
    await renderUi(<ReviewPage />);
    await clickTestId("review-general-add");
    await changeValue("review-compose-body", "약어 목록이 필요합니다.");
    await clickTestId("review-compose-submit");
    expect(readBody(fetchMock, CREATE)).toEqual({ lang: "ko", kind: "comment", anchor: null, suggestion_text: null, body: "약어 목록이 필요합니다." });
  });

  it("closes the tools when the selection goes away and on Escape", async () => {
    stubPage();
    await renderUi(<ReviewPage />);
    await selectText("닦는다");
    expect(hasTestId("review-toolbar")).toBe(true);
    await act(async () => {
      document.getSelection()?.removeAllRanges(); // 다른 곳에 포커스가 가면 브라우저가 푼다
    });
    await settle();
    expect(hasTestId("review-toolbar")).toBe(false);

    await selectText("닦는다");
    await act(async () => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
    });
    expect(hasTestId("review-toolbar")).toBe(false);
  });

  it("keeps the words when the text is no longer there, tells why and offers the new document", async () => {
    let version = 3;
    stubPage({
      [SOURCE]: () => json(200, makeSource(version)),
      [THREADS]: () => json(200, makeThreads([SUGGESTION, COMMENT], version)),
      [PREVIEW]: () => json(200, { html: version === 3 ? HTML : HTML.replace("0.5%", "0.6%"), checks: [], numbers: [], targets: [], guides: [], blocks: [] }),
      [CREATE]: () => {
        version = 4; // 작성자가 그 사이 저장했다
        return json(422, { detail: { code: "review_anchor_not_found" } });
      },
    });
    await renderUi(<ReviewPage />);
    await selectText("0.5%");
    await clickTestId("review-toolbar-comment");
    await changeValue("review-compose-body", "근거를 적어 주세요.");
    await clickTestId("review-compose-submit");

    expect(readTestId("review-compose-error")).toBe(MESSAGES.en["rule.review_anchor_not_found"]);
    expect(findTestId<HTMLTextAreaElement>("review-compose-body").value).toBe("근거를 적어 주세요.");
    expect(readTestId("review-stale-bar")).toContain(MESSAGES.en["review.changed"]);

    await clickTestId("review-refresh");
    expect(hasTestId("review-stale-bar")).toBe(false);
    expect(readTestId("review-doc")).toContain("0.6%");
    await selectText("0.6%"); // 다시 고르면 쓰던 글을 이어받는다
    await clickTestId("review-toolbar-comment");
    expect(readTestId("review-compose-quote")).toBe("0.6%");
    expect(findTestId<HTMLTextAreaElement>("review-compose-body").value).toBe("근거를 적어 주세요.");
    expect(hasTestId("review-compose-error")).toBe(false);
  });
});

describe("ReviewPage — my own comments", () => {
  const mine = { ...SUGGESTION, messages: [makeMessage(20, "", { actions: ["edit", "delete"] })] };

  it("replies, edits and deletes, and shows what the server answers", async () => {
    let list: ThreadView[] = [mine, COMMENT];
    const answer = (thread: ThreadView) => {
      list = list.map((current) => (current.id === thread.id ? thread : current));
      return json(200, thread);
    };
    const fetchMock = stubPage({
      [THREADS]: () => json(200, makeThreads(list)),
      "POST /api/review/threads/1/messages": () => answer({ ...COMMENT, messages: [...COMMENT.messages, makeMessage(11, "저울 천으로")] }),
      "PATCH /api/review/messages/20": () => answer({ ...mine, suggestion_text: "0.2%", messages: [makeMessage(20, "새 기준", { actions: ["edit", "delete"] })] }),
      "DELETE /api/review/messages/20": () => {
        list = [COMMENT];
        return json(200, { thread: null });
      },
    });
    await renderUi(<ReviewPage />);

    await clickTestId("review-card-1");
    await changeValue("review-reply-input-1", "저울 천으로");
    await clickTestId("review-reply-submit-1");
    expect(readBody(fetchMock, "POST /api/review/threads/1/messages")).toEqual({ body: "저울 천으로" });
    expect(readTestId("review-message-11")).toContain("저울 천으로");

    await clickTestId("review-message-edit-20");
    await changeValue("review-message-form-20-suggestion", "0.2%");
    await changeValue("review-message-form-20-body", "새 기준");
    await clickTestId("review-message-form-20-submit");
    expect(readBody(fetchMock, "PATCH /api/review/messages/20")).toEqual({ body: "새 기준", suggestion_text: "0.2%" });
    expect(findTestId("review-card-suggestion-2").querySelector("ins")?.textContent).toBe("0.2%");

    await clickTestId("review-message-delete-20");
    await clickTestId("review-message-delete-confirm-20");
    expect(hasTestId("review-card-2")).toBe(false);
    expect(hasTestId("review-card-1")).toBe(true);
  });
});

describe("ReviewPage — while someone else is working", () => {
  it("reads comments and rounds again on returning to the tab, without touching the text being written", async () => {
    let version = 3;
    const fetchMock = stubPage({ [THREADS]: () => json(200, makeThreads(version === 3 ? [COMMENT] : [SUGGESTION, COMMENT], version)) });
    await renderUi(<ReviewPage />);
    await clickTestId("review-general-add");
    await changeValue("review-compose-body", "쓰던 글");
    await clickTestId("review-card-1");
    await changeValue("review-reply-input-1", "쓰던 답글");
    const before = listCalls(fetchMock).length;

    version = 4;
    await returnToTab();

    expect(listCalls(fetchMock).slice(before).sort()).toEqual([REVISION, OVERVIEW, THREADS].sort()); // 문서는 사람이 새로 볼 때만
    expect(hasTestId("review-card-2")).toBe(true);
    expect(hasTestId("review-stale-bar")).toBe(true);
    expect(findTestId<HTMLTextAreaElement>("review-compose-body").value).toBe("쓰던 글");
    expect(findTestId<HTMLTextAreaElement>("review-reply-input-1").value).toBe("쓰던 답글");
  });

  it("keeps the comments it has when reading them again fails", async () => {
    let isDown = false;
    stubPage({ [THREADS]: () => (isDown ? json(503, { detail: "down" }) : json(200, makeThreads([COMMENT]))) });
    await renderUi(<ReviewPage />);
    isDown = true;
    await returnToTab();
    expect(readTestId("review-threads-error")).toContain(MESSAGES.en["status.503"]);
    expect(hasTestId("review-card-1")).toBe(true);
  });

  it("keeps a reply being written when someone else closes that comment", async () => {
    let state: ThreadView["state"] = "open";
    stubPage({ [THREADS]: () => json(200, makeThreads([{ ...COMMENT, state }, SUGGESTION])) });
    await renderUi(<ReviewPage />);
    await clickTestId("review-card-1");
    await changeValue("review-reply-input-1", "쓰던 답글");
    await clickTestId("review-card-2"); // 다른 카드를 골라도 남는다
    state = "resolved";
    await returnToTab();
    expect(findTestId("review-card-1").dataset.state).toBe("resolved");
    expect(findTestId<HTMLTextAreaElement>("review-reply-input-1").value).toBe("쓰던 답글");
  });
});

describe("ReviewPage — who can do what", () => {
  it("offers no new comment, and says why, to someone who is not in the round", async () => {
    stubPage({ [OVERVIEW]: () => json(200, makeOverview({ actions: [], rounds: [makeRound()] })) });
    await renderUi(<ReviewPage />);
    expect(readTestId("review-readonly-reason")).toBe(MESSAGES.en["review.readonly.not-participant"]);
    expect(readTestId("review-round-chip")).toBe("Review R1 · due 12-30");
    expect(hasTestId("review-general-add")).toBe(false);
    expect(hasTestId("review-done")).toBe(false);
    await selectText("닦는다");
    expect(hasTestId("review-toolbar")).toBe(false);
  });

  it("says that no round is open", async () => {
    stubPage({ [OVERVIEW]: () => json(200, makeOverview({ actions: [], rounds: [] })), [THREADS]: () => json(200, makeThreads([])) });
    await renderUi(<ReviewPage />);
    expect(readTestId("review-readonly-reason")).toBe(MESSAGES.en["review.readonly.no-round"]);
    expect(readTestId("review-empty")).toBe(MESSAGES.en["review.empty"]);
    expect(hasTestId("review-round-chip")).toBe(false);
  });

  it("lets the author comment but not suggest, and sends them to the editor to accept", async () => {
    stubPage({
      [OVERVIEW]: () => json(200, makeOverview({ actions: ["comment"], rounds: [makeRound({ actions: ["edit", "close"] })] })),
      [SOURCE]: () => json(200, makeSource(3, { can_write: true })),
      [THREADS]: () => json(200, makeThreads([{ ...SUGGESTION, actions: ["accept", "reject", "resolve", "reply"] }])),
    });
    await renderUi(<ReviewPage />);
    await selectText("닦는다");
    expect(hasTestId("review-toolbar-comment")).toBe(true);
    expect(hasTestId("review-toolbar-suggest")).toBe(false);
    expect(findTestId("review-open-editor").getAttribute("href")).toBe("/documents/9/revisions/5?lang=ko");
    expect(hasTestId("review-action-accept-2")).toBe(false);
    expect(findTestId("review-open-in-editor-2").getAttribute("href")).toBe("/documents/9/revisions/5?lang=ko&thread=2");
  });

  it("lets the author reopen here, too, a comment whose accepted text is gone", async () => {
    const lost: ThreadView = { ...SUGGESTION, state: "accepted", actions: ["reopen", "reply"], closed_by: WRITER, closed_at: "2026-12-22T14:30:00+09:00" };
    const fetchMock = stubPage({ [THREADS]: () => json(200, makeThreads([lost])), "POST /api/review/threads/2/reopen": () => json(200, SUGGESTION) });
    navigation.query = "lang=ko&thread=2";
    await renderUi(<ReviewPage />);
    expect(readTestId("review-card-accept-lost-2")).toBe(MESSAGES.en["review.accept-lost"]);
    await clickTestId("review-action-reopen-2");
    expect(listCalls(fetchMock)).toContain("POST /api/review/threads/2/reopen");
  });

  it("finishes the review and takes it back", async () => {
    const fetchMock = stubPage({
      "POST /api/review/rounds/31/done": (init) => {
        const { done } = JSON.parse(String(init?.body)) as { done: boolean };
        return json(200, makeRound({ actions: [done ? "undo_done" : "done"] }));
      },
      [OVERVIEW]: () => json(200, makeOverview({ rounds: [makeRound({ actions: [listCalls(fetchMock).filter((key) => key.includes("/done")).length % 2 ? "undo_done" : "done"] })] })),
    });
    await renderUi(<ReviewPage />);
    await clickTestId("review-done");
    expect(readBody(fetchMock, "POST /api/review/rounds/31/done")).toEqual({ done: true });
    expect(hasTestId("review-done")).toBe(false);
    await clickTestId("review-undo-done");
    expect(readBody(fetchMock, "POST /api/review/rounds/31/done")).toEqual({ done: false });
    expect(hasTestId("review-done")).toBe(true);
  });

  it("marks a published revision as reference only", async () => {
    stubPage({ [REVISION]: () => json(200, makeRevision(["ko"], "published")), [OVERVIEW]: () => json(200, makeOverview({ actions: [], rounds: [] })) });
    await renderUi(<ReviewPage />);
    expect(findTestId("review-header").parentElement?.textContent).toContain(MESSAGES.en["published.banner"]);
  });
});

describe("ReviewPage — text and cards point at each other", () => {
  it("outlines the paragraph of the chosen card where the browser cannot paint text", async () => {
    stubPage();
    navigation.query = "lang=ko&thread=1"; // 메일 · 편집 화면에서 온 고리
    await renderUi(<ReviewPage />);
    expect(findTestId("review-card-1").dataset.selected).toBe("true");
    const block = (id: string) => findTestId("review-doc").querySelector(`[data-block-id="${id}"]`);
    expect(block("b-bbbb")?.hasAttribute("data-review-current")).toBe(true);
    await clickTestId("review-card-2");
    expect(block("b-bbbb")?.hasAttribute("data-review-current")).toBe(false);
    expect(block("b-aaaa")?.hasAttribute("data-review-current")).toBe(true);
  });

  it("opens the card of the painted text that was pressed", async () => {
    stubPage();
    await renderUi(<ReviewPage />);
    vi.spyOn(Range.prototype, "getClientRects").mockImplementation(function (this: Range) {
      return (this.toString() === "닦는다" ? [new DOMRect(0, 0, 50, 20)] : []) as unknown as DOMRectList;
    });
    const paragraph = findTestId("review-doc").querySelector('[data-block-id="b-bbbb"]') as Element;
    await pressAt(paragraph);
    expect(findTestId("review-card-1").dataset.selected).toBe("true");
    await clickTestId("review-filter-block"); // "이 문단만" — 방금 누른 문단
    expect(hasTestId("review-card-1")).toBe(true);
    expect(hasTestId("review-card-2")).toBe(false);
  });

  it("paints the text an accepted suggestion put in, not the one it replaced", async () => {
    class FakeHighlight extends Set<Range> {
      priority = 0;
      constructor(...ranges: Range[]) {
        super(ranges);
      }
    }
    const registry = new Map<string, FakeHighlight>();
    vi.stubGlobal("Highlight", FakeHighlight);
    vi.stubGlobal("CSS", { highlights: registry });
    const accepted: ThreadView = { ...SUGGESTION, state: "accepted", closed_by: WRITER, closed_at: "2026-12-22T14:30:00+09:00" };
    stubPage({ [THREADS]: () => json(200, makeThreads([accepted])), [PREVIEW]: () => json(200, { html: HTML.replace("0.5%", "0.3%"), checks: [], numbers: [], targets: [], guides: [], blocks: [] }) });
    navigation.query = "lang=ko&thread=2";
    await renderUi(<ReviewPage />);
    expect([...(registry.get("review-selected") ?? [])].map(String)).toEqual(["0.3%"]);
  });

  it("keeps a comment in sight after closing it, so that it can be opened again", async () => {
    let state: ThreadView["state"] = "open";
    const answer = () => ({ ...COMMENT, state, actions: state === "open" ? ["resolve"] : ["reopen"] }) as ThreadView;
    const fetchMock = stubPage({
      [THREADS]: () => json(200, makeThreads([SUGGESTION, answer()])),
      "POST /api/review/threads/1/resolve": () => {
        state = "resolved";
        return json(200, answer());
      },
    });
    await renderUi(<ReviewPage />);
    await clickTestId("review-action-resolve-1");
    expect(readBody(fetchMock, "POST /api/review/threads/1/resolve")).toEqual({ applied: false });
    expect(findTestId("review-card-1").dataset).toMatchObject({ state: "resolved", selected: "true" });
    expect(document.activeElement).toBe(findTestId("review-card-1")); // 누른 "닫기"는 사라졌다
    expect(hasTestId("review-action-reopen-1")).toBe(true);
    expect(readTestId("review-count")).toBe("1");
    await clickTestId("review-card-2"); // 다른 카드로 가면 "열린 것"에서 빠진다
    expect(hasTestId("review-card-1")).toBe(false);
  });
});

describe("ReviewPage — a flowchart", () => {
  const preview = () => json(200, { html: HTML + FLOW_HTML, checks: [], numbers: [], targets: [], guides: [], blocks: [] });
  const ON_BOX = makeThread(4, { anchor: makeAnchor(15, 2, { block_id: "b-flow", block_line: 8 }), quote: "확인" }); // 똑같은 상자 둘 가운데 둘째
  const boxOf = (index: number) => findTestId("review-doc").querySelectorAll<SVGElement>("g")[index];

  it("suggests a change on the box that was pressed, not on the other one with the same text", async () => {
    const fetchMock = stubPage({ [PREVIEW]: preview, [CREATE]: () => json(201, ON_BOX) });
    await renderUi(<ReviewPage />);
    expect(findTestId("review-guide").getAttribute("title")).toBe(MESSAGES.en["review.guide-flow"]);
    await pressOn(boxOf(2).querySelector("rect") as Element); // 글 밖을 눌러도 상자다
    expect(boxOf(2).hasAttribute("data-review-picked")).toBe(true);
    await clickTestId("review-toolbar-suggest");
    expect(readTestId("review-compose-quote")).toBe("확인");
    expect(boxOf(2).hasAttribute("data-review-current")).toBe(true); // 쓰는 동안 어느 상자인지
    await changeValue("review-compose-suggestion", "점검");
    await clickTestId("review-compose-submit");
    expect(readBody(fetchMock, CREATE)).toEqual({
      lang: "ko",
      kind: "suggestion",
      anchor: { block_id: "b-flow", quote: "확인", prefix: "칭량실의 온도를 잰다\n확인\n", suffix: "\n예", start: 15 },
      suggestion_text: "점검",
      body: "",
    });
  });

  it("picks a linked box like any other and goes to its place from the tools, or at once for someone who cannot comment", async () => {
    const shown: Element[] = [];
    Element.prototype.scrollIntoView = function scrollIntoView(this: Element) {
      shown.push(this);
    };
    const linked = () => json(200, { html: HTML + FLOW_HTML.replace('data-box-id="n3"', 'data-box-id="n3" data-ref="b-bbbb"'), checks: [], numbers: [], targets: [], guides: [], blocks: [] });
    const paragraph = () => findTestId("review-doc").querySelector('[data-block-id="b-bbbb"]');
    let actions: ReviewOverview["actions"] = ["comment", "suggest"];
    stubPage({ [PREVIEW]: linked, [OVERVIEW]: () => json(200, makeOverview({ actions })) });
    await renderUi(<ReviewPage />);
    await pressOn(boxOf(1).querySelector("text") as Element);
    expect([hasTestId("review-toolbar-comment"), hasTestId("review-toolbar-follow")]).toEqual([true, false]);
    await pressOn(boxOf(2).querySelector("text") as Element);
    expect(hasTestId("review-toolbar-comment")).toBe(true);
    await clickTestId("review-toolbar-follow");
    expect([shown, hasTestId("review-toolbar")]).toEqual([[paragraph()], false]);

    actions = [];
    await returnToTab();
    await pressOn(boxOf(2).querySelector("text") as Element);
    expect(shown).toEqual([paragraph(), paragraph()]);
    expect(hasTestId("review-toolbar")).toBe(false);
  });

  it("picks the text of an arrow, and all the lines of a box as one", async () => {
    stubPage({ [PREVIEW]: preview });
    await renderUi(<ReviewPage />);
    await pressOn(boxOf(3).querySelector("text") as Element);
    await clickTestId("review-toolbar-comment");
    expect(readTestId("review-compose-quote")).toBe("예");
    await pressOn(boxOf(0).querySelector("text") as Element);
    await clickTestId("review-toolbar-comment");
    expect(readTestId("review-compose-quote")).toBe("칭량실의 온도를 잰다");
  });

  it("keeps a part of a box that was dragged over, and picks the whole again when pressed", async () => {
    stubPage({ [PREVIEW]: preview });
    await renderUi(<ReviewPage />);
    await selectText("온도를 ", "잰다");
    await clickTestId("review-toolbar-comment");
    expect(readTestId("review-compose-quote")).toBe("온도를 잰다");
    await pressOn(boxOf(0));
    await pressOn(boxOf(0)); // 이미 골라 둔 상자를 또 눌러도 그대로 골라져 있다
    expect(hasTestId("review-toolbar")).toBe(true);
    await clickTestId("review-toolbar-comment");
    expect(readTestId("review-compose-quote")).toBe("칭량실의 온도를 잰다");
  });

  it("comments on the whole flowchart from an empty spot of the drawing, or on an arrow line", async () => {
    const whole = makeThread(5, { anchor: makeAnchor(0, 0, { block_id: "b-flow", block_line: 8, text_start: null, text_end: null }), quote: "" });
    const fetchMock = stubPage({ [PREVIEW]: preview, [CREATE]: () => json(201, whole) });
    await renderUi(<ReviewPage />);
    const drawing = boxOf(0).closest("svg") as SVGElement;
    await pressOn(drawing.querySelector("path.md-flow-line") as Element);
    expect([hasTestId("review-toolbar-comment"), hasTestId("review-toolbar-suggest")]).toEqual([true, false]);
    await pressOn(findTestId("review-doc").querySelector("p") as Element); // 다른 곳을 누르면 풀린다
    expect(hasTestId("review-toolbar")).toBe(false);

    await pressOn(drawing);
    await clickTestId("review-toolbar-comment");
    expect(readTestId("review-compose")).toContain(MESSAGES.en["review.whole-flowchart"]);
    expect(drawing.closest("figure")?.hasAttribute("data-review-current")).toBe(true); // 쓰는 동안 무엇에 다는지
    await changeValue("review-compose-body", "순서를 바꾸세요");
    await clickTestId("review-compose-submit");
    expect(readBody(fetchMock, CREATE)).toEqual({
      lang: "ko",
      kind: "comment",
      anchor: { block_id: "b-flow", quote: "", prefix: "", suffix: "", start: 0 },
      suggestion_text: null,
      body: "순서를 바꾸세요",
    });
  });

  it("opens the card of a box with a comment and still lets me add another", async () => {
    stubPage({ [PREVIEW]: preview, [THREADS]: () => json(200, makeThreads([SUGGESTION, COMMENT, ON_BOX])) });
    await renderUi(<ReviewPage />);
    expect([1, 2].map((index) => boxOf(index).hasAttribute("data-review-open"))).toEqual([false, true]);
    await pressOn(boxOf(1));
    expect(findTestId("review-card-4").dataset.selected).not.toBe("true");
    await pressOn(boxOf(2));
    expect(findTestId("review-card-4").dataset.selected).toBe("true");
    expect(boxOf(2).hasAttribute("data-review-current")).toBe(true);
    expect(hasTestId("review-toolbar")).toBe(true);
  });

  it("works without a mouse: Enter picks the box and goes to the tools, Escape comes back", async () => {
    stubPage({ [PREVIEW]: preview });
    await renderUi(<ReviewPage />);
    const drawing = boxOf(0).closest("svg") as SVGElement;
    await act(async () => drawing.focus());
    await pressKey(drawing, "Enter"); // 상자로 옮기기 전에는 흐름도 전체
    expect(document.activeElement).toBe(findTestId("review-toolbar-comment"));
    expect(hasTestId("review-toolbar-suggest")).toBe(false);
    await pressKey(findTestId("review-toolbar-comment"), "Escape");
    expect(document.activeElement).toBe(drawing);
    await pressKey(drawing, "ArrowDown");
    await pressKey(boxOf(0), "ArrowDown");
    await pressKey(boxOf(1), "Enter");
    expect(document.activeElement).toBe(findTestId("review-toolbar-comment"));
    await pressKey(findTestId("review-toolbar-comment"), "Escape");
    expect(hasTestId("review-toolbar")).toBe(false);
    expect(document.activeElement).toBe(boxOf(1));

    await pressKey(boxOf(1), "Enter");
    await clickTestId("review-toolbar-comment");
    expect(readTestId("review-compose-quote")).toBe("확인");
    expect(document.activeElement).toBe(findTestId("review-compose-body"));
  });

  it("is only a drawing to someone who cannot comment, but its comments can be opened", async () => {
    stubPage({ [PREVIEW]: preview, [OVERVIEW]: () => json(200, makeOverview({ actions: [] })), [THREADS]: () => json(200, makeThreads([ON_BOX])) });
    await renderUi(<ReviewPage />);
    expect(boxOf(2).hasAttribute("tabindex")).toBe(false);
    await pressOn(boxOf(2));
    expect(findTestId("review-card-4").dataset.selected).toBe("true");
    await pressOn(boxOf(2).closest("svg") as Element);
    expect(hasTestId("review-toolbar")).toBe(false);
    expect(document.getSelection()?.toString()).toBe("");
  });
});

describe("ReviewPage — two languages", () => {
  beforeEach(() => {
    navigation.push.mockImplementation((href) => {
      navigation.query = href.split("?")[1];
    });
  });

  it("moves by the tabs, without the side-by-side view, and keeps the paragraph being read at the same height", async () => {
    const tops: Record<string, number> = { "b-head": -300, "b-aaaa": -100, "b-bbbb": -10 }; // 굴려서 셋째 블록이 맨 위에 걸쳤다
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
      const { blockId } = this instanceof HTMLElement ? this.dataset : {};
      if (blockId === undefined) return new DOMRect(0, 0, 600, 400);
      return new DOMRect(0, this.textContent?.includes("balance") ? 900 : tops[blockId], 600, 50);
    });
    stubTwoLangs();
    await renderUi(<ReviewPage />);
    expect(hasTestId("lang-tab-pairs")).toBe(false);
    await clickTestId("lang-tab-en");
    expect(navigation.push).toHaveBeenCalledWith("/documents/9/revisions/5/review?lang=en");
    await returnToTab(); // 시험의 주소는 스스로 다시 그리지 않는다
    expect(readTestId("review-doc")).toContain("Wipe the balance.");
    expect(findTestId("review-doc").scrollTop).toBe(900 + 10); // 영어의 그 블록(900)도 칸 위로 10만큼 지나간 자리에
  });

  it("keeps the comment being written in each language", async () => {
    stubTwoLangs();
    await renderUi(<ReviewPage />);
    await selectText("닦는다");
    await clickTestId("review-toolbar-comment");
    await changeValue("review-compose-body", "쓰던 글");
    await clickTestId("lang-tab-en");
    await returnToTab();
    expect(hasTestId("review-compose")).toBe(false); // 한국어 글에 단 것이다
    await selectText("balance");
    await clickTestId("review-toolbar-comment");
    await changeValue("review-compose-body", "Which one?");
    await clickTestId("lang-tab-ko");
    await returnToTab();
    expect(readTestId("review-compose-quote")).toBe("닦는다");
    expect(findTestId<HTMLTextAreaElement>("review-compose-body").value).toBe("쓰던 글");
    await clickTestId("lang-tab-en");
    await returnToTab();
    expect(readTestId("review-compose-quote")).toBe("balance");
    expect(findTestId<HTMLTextAreaElement>("review-compose-body").value).toBe("Which one?");
  });

  it("comes back to the paragraph being read when the other language had not even loaded", async () => {
    let shift = 0; // 다시 그린 문서는 맨 위부터 — 블록이 310 아래에서 시작한다
    const tops: Record<string, number> = { "b-head": -300, "b-aaaa": -100, "b-bbbb": -10 };
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(function (this: Element) {
      const { blockId } = this instanceof HTMLElement ? this.dataset : {};
      return blockId === undefined ? new DOMRect(0, 0, 600, 400) : new DOMRect(0, tops[blockId] + shift, 600, 50);
    });
    stubTwoLangs({ "GET /api/revisions/5/sources/en": () => new Promise(() => undefined) });
    await renderUi(<ReviewPage />);
    await clickTestId("lang-tab-en");
    await returnToTab();
    expect(hasTestId("review-doc-loading")).toBe(true);
    shift = 310;
    await clickTestId("lang-tab-ko");
    await returnToTab();
    expect(findTestId("review-doc").scrollTop).toBe(310);
  });
});
