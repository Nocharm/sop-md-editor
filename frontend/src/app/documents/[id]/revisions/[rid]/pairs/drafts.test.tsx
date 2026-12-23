// 짝 보기의 AI 초안 시험 — 진짜 화면에 가짜 서버(test-utils/pair-fixtures)를 물려 만들기(둘씩 · 멈춤 · 자리 없음 · 답 없음 · 떠남 · 못 만든 것), 확인 · 버리기 · 장 확인, 그사이 바뀐 글 · 다른 탭, AI가 꺼진 판 · 쓸 수 없는 사람, ?block과 글쇠를 본다.
import { act, useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { PairRow } from "@/lib/api-pairs";
import { LAST_SAVE_WAIT_MS } from "@/lib/autosave-model";
import { waitForLastSaves } from "@/lib/last-saves";
import { CUT_WRITE_MS } from "@/lib/use-pair-work";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";
import { createPairServer, makeCopiedRow, makeDraftRow, makeMissingRow, makePairRow, makeSide, type PairServer } from "@/test-utils/pair-fixtures";
import { makeRevision, pressKey, returnToTab } from "@/test-utils/review-page";

import PairsPage from "./page";

const navigation = vi.hoisted(() => ({ push: vi.fn<(href: string) => void>(), search: "" }));
vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "9", rid: "5" }),
  useRouter: () => ({ push: navigation.push }),
  useSearchParams: () => new URLSearchParams(navigation.search),
}));

// 진짜 미리보기를 그리면서 센다 — 행이 다시 그려질 때마다 칸마다 하나
const drawn = vi.hoisted(() => ({ cells: 0 }));
vi.mock("@/components/preview-html", async (importOriginal) => {
  const { PreviewHtml } = await importOriginal<typeof import("@/components/preview-html")>();
  return {
    PreviewHtml: (props: { html: string }) => {
      drawn.cells += 1;
      return <PreviewHtml {...props} />;
    },
  };
});

installDomHarness();

const READ_PAIRS = "GET /api/revisions/5/pairs";

beforeEach(() => {
  navigation.push.mockReset();
  navigation.search = "";
  window.history.replaceState(null, "", "/");
  Element.prototype.scrollIntoView = vi.fn();
});

afterEach(() => {
  vi.useRealTimers();
});

async function openPage(server: PairServer, routes: PairServer["routes"] = {}) {
  const fetchMock = stubApi({ "GET /api/revisions/5": () => json(200, makeRevision(["en", "ko"])), ...server.routes, ...routes });
  await renderUi(<PairsPage />);
  return { fetchMock, countReads: () => listCalls(fetchMock).filter((call) => call === READ_PAIRS).length };
}

/** 서버가 답하고 화면이 그 답을 그릴 때까지 */
async function answer(run: () => void): Promise<void> {
  await act(async () => run());
  await settle();
}

/** 지금부터 after ms 뒤에 일어난 일로 */
async function fireLater(target: Element | null, event: Event, after: number): Promise<void> {
  Object.defineProperty(event, "timeStamp", { value: event.timeStamp + after });
  await act(async () => {
    target?.dispatchEvent(event);
  });
  await settle();
}

/** 포커스가 온 뒤 after ms에 친 Enter — 넉넉하면 읽고 친 것, 짧으면 잇달아 친 것 */
function pressEnter(target: Element | null = document.activeElement, after = 1000): Promise<void> {
  return fireLater(target, new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }), after);
}

function clickLater(id: string, after: number): Promise<void> {
  return fireLater(findTestId(id), new MouseEvent("click", { bubbles: true, cancelable: true, detail: 1 }), after);
}

/** 마우스로 한 번 — element.click()은 글쇠로 누른 것과 같다(detail 0) */
async function clickByMouse(id: string): Promise<void> {
  await act(async () => {
    findTestId(id).dispatchEvent(new MouseEvent("click", { bubbles: true, detail: 1 }));
  });
  await settle();
}

/** jsdom은 자리를 모두 0으로 잰다 — 이 행만 화면의 그 높이에 있는 것으로 */
function placeRow(id: string, top: number, height = 40): void {
  findTestId(id).getBoundingClientRect = () => new DOMRect(0, top, 800, height);
}

const listSent = (server: PairServer) => server.pending.map(({ blockIds }) => blockIds.join("+"));
const copies = (count: number): PairRow[] => Array.from({ length: count }, (_, index) => makeCopiedRow(`b-${index + 1}`));
const isDraft = (index: number) => hasTestId(`pairs-draft-${index}-en`);
/** makeDraftRow의 두 글을 나란히 본 것 */
const seen = (blockId: string) => ({ block_id: blockId, hash: `hash of ${blockId} by AI`, partner_hash: `hash of ${blockId} 한국어` });

describe("making drafts", () => {
  it("sends the server's batches two at a time and puts each answer in its own rows", async () => {
    const server = createPairServer([makePairRow("b-0"), ...copies(5)], { batchSize: 2 });
    const { countReads } = await openPage(server);
    expect(readTestId("pairs-ai-draft-en")).toBe("Suggest EN 5");

    await clickTestId("pairs-ai-draft-en");
    expect(listSent(server)).toEqual(["b-1+b-2", "b-3+b-4"]);
    expect(readTestId("pairs-ai-progress")).toBe("Suggested 0 / 5");
    expect(findTestId("pairs-ai-progress").getAttribute("role")).toBe("status");
    expect(readTestId("pairs-making-1")).toBe("Making…");
    expect(findTestId<HTMLButtonElement>("pairs-make-5").disabled).toBe(true); // 아직 차례가 아닌 행
    const other = findTestId("pairs-cell-0-en").firstChild?.firstChild;

    const { run } = server.pending[0];
    await answer(() => server.pending[1].answer());
    expect([1, 2, 3, 4, 5].map(isDraft)).toEqual([false, false, true, true, false]);
    expect(findTestId("pairs-cell-3-en").textContent).toContain("b-3 by AI");
    expect(readTestId("pairs-ai-progress")).toBe("Suggested 2 / 5");
    expect(listSent(server)).toEqual(["b-1+b-2", "b-5"]);
    expect(server.pending.map((request) => [request.lang, request.run])).toEqual([["en", run], ["en", run]]); // 저장 기록이 하나만 남게 한 이름으로
    expect(findTestId("pairs-cell-0-en").firstChild?.firstChild).toBe(other);
    expect(countReads()).toBe(1); // 묶음마다 모두 다시 읽지 않는다

    await answer(() => server.pending[0].answer());
    await answer(() => server.pending[0].answer());
    expect(readTestId("pairs-ai-progress")).toBe("Suggested 5 / 5 · Finished.");
    expect(hasTestId("pairs-ai-draft-en")).toBe(false);
    expect(hasTestId("pairs-ai-stop")).toBe(false);
    expect(findTestId("pairs-look-draft").dataset.count).toBe("5");
    expect(countReads()).toBe(2); // 다 돈 뒤 한 번 — 넣은 만큼 밀린 줄 번호
  });

  it("redraws only the rows that came, also when everything is read again at the end", async () => {
    const server = createPairServer([...copies(10), ...Array.from({ length: 30 }, (_, index) => makePairRow(`b-done-${index}`))], { batchSize: 5 });
    const { countReads } = await openPage(server);
    await clickTestId("pairs-ai-draft-en");
    drawn.cells = 0;
    await answer(() => server.pending[0].answer());
    expect(drawn.cells).toBe(5 * 2);
    drawn.cells = 0;
    await answer(() => server.pending[0].answer());
    expect(countReads()).toBe(2);
    expect(drawn.cells).toBe(5 * 2);
  });

  it("stops: cuts both requests, keeps what came, and shows what the server still put in", async () => {
    const server = createPairServer(copies(4));
    const { countReads } = await openPage(server);
    await clickTestId("pairs-ai-draft-en");
    await answer(() => server.pending[0].answer());
    const { signal } = server.pending[0];
    const cutBlock = server.pending[0].blockIds[0];

    vi.useFakeTimers();
    await act(async () => findTestId("pairs-ai-stop").click());
    expect(signal.aborted).toBe(true);
    expect(server.pending).toEqual([]);
    expect(readTestId("pairs-ai-progress")).toBe("Stopped. What is already put in stays."); // 수는 다시 읽은 뒤의 단추에
    expect(isDraft(0)).toBe(true);
    expect(hasTestId("pairs-ai-error")).toBe(false);

    await act(async () => vi.advanceTimersByTimeAsync(CUT_WRITE_MS - 1));
    expect(countReads()).toBe(1);
    server.setRow(makeDraftRow(cutBlock)); // 끊었을 때 이미 넣고 있던 묶음이 이제 들어간다
    await act(async () => vi.advanceTimersByTimeAsync(1));
    expect(countReads()).toBe(2);
    expect(isDraft(1)).toBe(true);
    expect(readTestId("pairs-ai-draft-en")).toBe("Suggest EN 2"); // 다시 누르면 남은 것부터
  });

  it("cuts the requests when the page is left", async () => {
    const server = createPairServer(copies(3));
    stubApi({ "GET /api/revisions/5": () => json(200, makeRevision(["en", "ko"])), ...server.routes });
    let leave = () => undefined as void;
    function Shell() {
      const [isOpen, setIsOpen] = useState(true);
      leave = () => setIsOpen(false);
      return isOpen ? <PairsPage /> : null;
    }
    await renderUi(<Shell />);
    await clickTestId("pairs-ai-draft-en");
    const signals = server.pending.map(({ signal }) => signal);
    vi.useFakeTimers();
    await act(async () => leave());
    expect(signals.map((signal) => signal.aborted)).toEqual([true, true]);

    const opened = vi.fn();
    void waitForLastSaves(5, ["en"]).then(opened); // 편집 화면은 이것을 기다린 뒤에 원문을 연다 — 넣던 초안과 첫 저장이 부딪치지 않게
    await vi.advanceTimersByTimeAsync(CUT_WRITE_MS - 1);
    expect(opened).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(1);
    expect(opened).toHaveBeenCalledOnce();
  });

  it("waits when the server has no room, says so, and sends the same batch again after ten seconds", async () => {
    const server = createPairServer(copies(1));
    await openPage(server);
    vi.useFakeTimers();
    await act(async () => findTestId("pairs-ai-draft-en").click());
    await act(async () => server.pending[0].refuse(503, "ai_busy"));
    expect(readTestId("pairs-ai-progress")).toContain("The translator is busy with other requests");
    expect(hasTestId("pairs-ai-error")).toBe(false);
    await act(async () => vi.advanceTimersByTimeAsync(9_999));
    expect(server.pending).toEqual([]);
    await act(async () => vi.advanceTimersByTimeAsync(1));
    expect(listSent(server)).toEqual(["b-1"]);
    await act(async () => server.pending[0].answer());
    expect(isDraft(0)).toBe(true);
  });

  it("stops and says why when the model does not answer — the page works on, and the other answer still comes in", async () => {
    const server = createPairServer([...copies(4), makeDraftRow("b-old")]);
    await openPage(server);
    await clickTestId("pairs-ai-draft-en");
    await answer(() => server.pending[0].refuse(503, "ai_unavailable", { reason: "timeout" }));
    expect(readTestId("pairs-ai-error")).toBe("The in-house translator took too long to answer. Try again later.");
    expect(listSent(server)).toEqual(["b-2"]); // 셋째는 보내지 않는다
    await answer(() => server.pending[0].answer());
    expect(isDraft(1)).toBe(true);
    expect(server.pending).toEqual([]);
    expect(readTestId("pairs-ai-draft-en")).toBe("Suggest EN 3");

    await clickTestId("pairs-confirm-4-en");
    expect(isDraft(4)).toBe(false);
  });

  it("reads everything again when an answer is lost, because the draft may be in already", async () => {
    const server = createPairServer(copies(1));
    const { countReads } = await openPage(server);
    await clickTestId("pairs-ai-draft-en");
    vi.useFakeTimers();
    await act(async () => server.pending[0].drop());
    expect(readTestId("pairs-ai-error")).toContain("No answer came from the server");
    server.setRow(makeDraftRow("b-1"));
    await act(async () => vi.advanceTimersByTimeAsync(CUT_WRITE_MS));
    expect(countReads()).toBe(2);
    expect(isDraft(0)).toBe(true);
  });

  it("lists what could not be made with the reason, goes to that row, and tries just that one again", async () => {
    const server = createPairServer(copies(2), { batchSize: 2 });
    await openPage(server);
    await clickTestId("pairs-ai-draft-en");
    await answer(() => server.pending[0].answer({ "b-2": "language" }));
    expect(readTestId("pairs-ai-progress")).toBe("Suggested 1 / 2 · Finished.");
    expect(readTestId("pairs-failure-1")).toBe("No translation was suggested. The answer is not in this language.");

    await clickTestId("pairs-ai-failed");
    const item = findTestId("pairs-ai-failed-b-2");
    expect(item.textContent).toContain("b-2 한국어"); // 옮길 글로 알아본다
    expect(item.textContent).toContain("The answer is not in this language.");
    await clickTestId("pairs-ai-failed-b-2");
    expect(document.activeElement).toBe(findTestId("pairs-row-1"));
    expect(findTestId("pairs-row-1").dataset.selected).toBe("true");

    await clickTestId("pairs-make-1");
    expect(listSent(server)).toEqual(["b-2"]);
    expect(readTestId("pairs-ai-progress")).toBe("Suggested 0 / 1");
    expect(hasTestId("pairs-failure-1")).toBe(false);
    await answer(() => server.pending[0].answer());
    expect(readTestId("pairs-ai-progress")).toBe("Suggested 1 / 1 · Finished.");
    expect(document.activeElement).toBe(findTestId("pairs-row-1")); // 단추가 사라져도 그 행에서 Enter로 확인한다
  });

  it("makes one draft for an empty cell", async () => {
    const server = createPairServer([makePairRow("b-1"), makeMissingRow("b-2"), makeCopiedRow("b-3")]);
    await openPage(server);
    await clickTestId("pairs-make-1");
    expect(listSent(server)).toEqual(["b-2"]);
    expect(findTestId<HTMLButtonElement>("pairs-make-2").disabled).toBe(true);
    await answer(() => server.pending[0].answer());
    expect(hasTestId("pairs-missing-1-en")).toBe(false);
    expect(findTestId("pairs-cell-1-en").textContent).toContain("b-2 by AI");
  });
});

describe("confirming and discarding", () => {
  const threeDrafts = () => createPairServer([makeDraftRow("b-1"), makePairRow("b-2"), makeDraftRow("b-3"), makeDraftRow("b-4")]);

  it("confirms with Enter what was on the screen and goes to the next draft", async () => {
    const server = threeDrafts();
    await openPage(server);
    expect(readTestId("pairs-count")).toContain("3"); // 확인하지 않은 초안도 살펴볼 행이다
    await clickTestId("pairs-look-draft");
    expect(document.activeElement).toBe(findTestId("pairs-row-0"));

    await pressEnter();
    expect(server.settled).toEqual([{ lang: "en", action: "confirm", blocks: [seen("b-1")] }]);
    expect(isDraft(0)).toBe(false);
    expect(document.activeElement).toBe(findTestId("pairs-row-2"));
    expect(findTestId("pairs-row-2").dataset.selected).toBe("true");
    expect(findTestId("pairs-look-draft").dataset.count).toBe("2");

    await pressEnter();
    await pressEnter();
    expect(server.settled).toHaveLength(3);
    expect(document.activeElement).toBe(findTestId("pairs-row-3")); // 아래에 더 없으면 머문다
    expect(findTestId("pairs-look-draft").dataset.count).toBe("0");
    expect(readTestId("pairs-count")).toContain("0");
    expect([0, 2, 3].map((index) => readTestId(`pairs-confirmed-${index}-en`))).toEqual(["Confirmed", "Confirmed", "Confirmed"]); // 초안의 자리에 남는다 — 글이 다시 흐르지 않게
  });

  it("stays on the row when the button is clicked", async () => {
    const server = threeDrafts();
    await openPage(server);
    await clickTestId("pairs-confirm-0-en");
    expect(isDraft(0)).toBe(false);
    expect(document.activeElement).toBe(findTestId("pairs-row-0"));
    expect(findTestId("pairs-row-2").dataset.selected).toBe("false");
  });

  it("does not open the editor when a button is pressed twice", async () => {
    await openPage(threeDrafts());
    await act(async () => {
      findTestId("pairs-confirm-0-en").dispatchEvent(new MouseEvent("dblclick", { bubbles: true }));
    });
    expect(navigation.push).not.toHaveBeenCalled();
  });

  it("asks before a draft is thrown away, and starts on Cancel", async () => {
    const server = threeDrafts();
    const { countReads } = await openPage(server);
    await clickTestId("pairs-discard-0-en");
    expect(readTestId("pairs-ask-0")).toContain("Discard this suggestion?");
    expect(document.activeElement).toBe(findTestId("pairs-ask-no-0"));
    await pressKey(findTestId("pairs-ask-no-0"), "Escape");
    expect(hasTestId("pairs-ask-0")).toBe(false);
    expect(document.activeElement).toBe(findTestId("pairs-discard-0-en")); // 물은 단추로 — 이어 친 Enter가 이 초안을 확인하지 않게
    await pressEnter();
    expect(server.settled).toEqual([]);

    await clickTestId("pairs-discard-0-en");
    await clickTestId("pairs-ask-yes-0");
    expect(server.settled).toEqual([{ lang: "en", action: "discard", blocks: [seen("b-1")] }]);
    expect(isDraft(0)).toBe(false);
    expect(findTestId("pairs-cell-0-en").querySelector(".md-doc")?.textContent).toBe("b-1 한국어"); // 다른 언어의 사본으로 — 다시 만들 수 있다
    expect(hasTestId("pairs-make-0")).toBe(true);
    expect(readTestId("pairs-ai-draft-en")).toBe("Suggest EN 1");
    expect(countReads()).toBe(2); // 줄을 더해 둔 초안이었으면 그 아래 행들의 줄이 밀렸다
  });

  it("puts the pictures into the row it swaps in", async () => {
    const withIcon = makeSide("", { html: '<p><img class="md-icon" data-icon-key="goggles" alt="보안경"> 착용한다.</p>' });
    const server = createPairServer([makeDraftRow("b-1", { ko: withIcon })]);
    await openPage(server, { "GET /api/icons/goggles/image": () => new Response("<svg/>", { headers: { "Content-Type": "image/svg+xml" } }) });
    const readPicture = (lang: string) => findTestId(`pairs-cell-0-${lang}`).querySelector("img")?.getAttribute("src");
    await vi.waitFor(() => expect(readPicture("ko")).toMatch(/^data:/));
    await clickTestId("pairs-discard-0-en");
    await clickTestId("pairs-ask-yes-0");
    expect(readPicture("en")).toBe(readPicture("ko"));
  });

  it("confirms a chapter after asking once — only the drafts that were there when it asked", async () => {
    const inChapter = { chapter: "b-h1" };
    const server = createPairServer([
      makePairRow("b-h1", inChapter),
      makeDraftRow("b-1", inChapter),
      makeDraftRow("b-2", inChapter),
      makeCopiedRow("b-3", inChapter),
      makePairRow("b-h2", { chapter: "b-h2" }),
      makeDraftRow("b-4", { chapter: "b-h2" }),
    ]);
    await openPage(server);
    expect(readTestId("pairs-chapter-0")).toBe("Confirm chapter (2)");
    expect(readTestId("pairs-chapter-4")).toBe("Confirm chapter (1)");
    await clickTestId("pairs-make-3");
    await clickTestId("pairs-chapter-0");
    expect(readTestId("pairs-ask-0")).toContain("Have you read all 2 suggestions");
    expect(server.settled).toEqual([]);

    await answer(() => server.pending[0].answer()); // 묻는 사이 하나가 더 들어온다
    expect(readTestId("pairs-chapter-0")).toBe("Confirm chapter (3)");
    await clickTestId("pairs-ask-no-0");
    expect(document.activeElement).toBe(findTestId("pairs-chapter-0"));
    await pressEnter();
    expect(server.settled).toEqual([]);
    await clickTestId("pairs-chapter-0");
    expect(readTestId("pairs-ask-0")).toContain("Have you read all 3 suggestions"); // 다시 물으면 지금 있는 것으로
    await clickTestId("pairs-ask-yes-0");
    expect(server.settled.map(({ blocks }) => blocks.map((block) => block.block_id))).toEqual([["b-1", "b-2", "b-3"]]);
    expect([1, 2, 3, 5].map(isDraft)).toEqual([false, false, false, true]);
    expect(document.activeElement).toBe(findTestId("pairs-row-0"));
  });

  it("confirms only the texts that were there when it asked — not a draft that came in, nor a row where either text changed since", async () => {
    const inChapter = { chapter: "b-h1" };
    const drafts = ["b-1", "b-2", "b-3"].map((blockId) => makeDraftRow(blockId, inChapter));
    const server = createPairServer([makePairRow("b-h1", inChapter), ...drafts, makeCopiedRow("b-4", inChapter)]);
    await openPage(server);
    await clickTestId("pairs-make-4");
    await clickTestId("pairs-chapter-0");
    await answer(() => server.pending[0].answer());
    server.setRow(makeDraftRow("b-2", { ...inChapter, en: makeSide("fixed in another tab", { is_draft: true }) }));
    server.setRow(makeDraftRow("b-3", { ...inChapter, ko: makeSide("끄지 않는다") }));
    await returnToTab(); // 화면은 이미 새 글을 보인다 — 그래도 물을 때 나란히 본 두 글로만 확인한다
    expect(findTestId("pairs-cell-2-en").textContent).toContain("fixed in another tab");
    expect(findTestId("pairs-cell-3-ko").textContent).toContain("끄지 않는다");
    await clickTestId("pairs-ask-yes-0");
    expect(server.settled).toEqual([{ lang: "en", action: "confirm", blocks: [seen("b-1"), seen("b-2"), seen("b-3")] }]);
    expect([1, 2, 3, 4].map(isDraft)).toEqual([false, true, true, true]);
    expect(readTestId("pairs-changed-2")).toContain("The English text changed");
    expect(readTestId("pairs-changed-3")).toContain("The Korean text changed");
    expect(readTestId("pairs-ai-changed")).toBe("Look again 2");

    await clickTestId("pairs-confirm-4-en"); // 다른 행을 확인해도 다시 읽을 두 행의 알림은 남는다
    expect([2, 3, 4].map((index) => hasTestId(`pairs-changed-${index}`))).toEqual([true, true, false]);
  });

  it("confirms both languages of a chapter when the person writes both", async () => {
    const server = createPairServer([
      makePairRow("b-h1", { chapter: "b-h1" }),
      makeDraftRow("b-1", { chapter: "b-h1" }),
      makePairRow("b-2", { chapter: "b-h1", ko: makeSide("AI가 쓴 글", { is_draft: true }) }),
    ]);
    server.writable = ["en", "ko"];
    await openPage(server);
    await clickTestId("pairs-chapter-0");
    await clickTestId("pairs-ask-yes-0");
    expect(server.settled.map(({ lang, blocks }) => [lang, blocks[0].block_id])).toEqual([["en", "b-1"], ["ko", "b-2"]]);
    expect(findTestId("pairs-look-draft").dataset.count).toBe("0");
  });

  it("throws away only the language that was asked about", async () => {
    const server = createPairServer([makeDraftRow("b-1", { ko: makeSide("AI가 쓴 한국어", { is_draft: true }) })]);
    server.writable = ["en", "ko"];
    await openPage(server);
    await clickTestId("pairs-discard-0-ko");
    await clickTestId("pairs-ask-yes-0");
    expect(server.settled).toEqual([{ lang: "ko", action: "discard", blocks: [{ block_id: "b-1", hash: "hash of AI가 쓴 한국어", partner_hash: "hash of b-1 by AI" }] }]);
    expect(isDraft(0)).toBe(true);
  });

  it("drops the question when the person goes to another row", async () => {
    await openPage(threeDrafts());
    await clickTestId("pairs-discard-0-en");
    await clickTestId("pairs-row-1");
    expect(hasTestId("pairs-ask-0")).toBe(false);
  });

  it("leaves a text that changed in the meantime alone, reads that row again and says so", async () => {
    const server = threeDrafts();
    const { countReads } = await openPage(server);
    const other = findTestId("pairs-cell-2-en").firstChild?.firstChild;
    server.setRow(makeDraftRow("b-1", { en: makeSide("fixed in another tab", { is_draft: true }) }));

    await pressEnter(findTestId("pairs-row-0"));
    expect(countReads()).toBe(1); // 그 행의 지금 글은 답에 있다
    expect(findTestId("pairs-cell-0-en").textContent).toContain("fixed in another tab");
    expect(isDraft(0)).toBe(true);
    expect(readTestId("pairs-changed-0")).toBe("The English text changed in the meantime. Read both texts again, then confirm.");
    expect(readTestId("pairs-ai-changed")).toBe("Look again 1");
    expect(findTestId("pairs-ai-changed").getAttribute("role")).toBe("status");
    expect(findTestId("pairs-cell-2-en").firstChild?.firstChild).toBe(other);

    await clickTestId("pairs-ai-changed-show");
    expect(document.activeElement).toBe(findTestId("pairs-row-0"));
    await clickLater("pairs-confirm-0-en", 1000); // 알림을 봤다
    expect(hasTestId("pairs-changed-0")).toBe(false);
    expect(readTestId("pairs-ai-changed")).toBe("");
    expect(isDraft(0)).toBe(true);
    await clickLater("pairs-confirm-0-en", 2000); // 다시 읽은 글로
    expect(isDraft(0)).toBe(false);
  });

  it("does not confirm a draft whose original changed while it was read, and names the language to read again", async () => {
    const server = threeDrafts();
    await openPage(server);
    server.setRow(makeDraftRow("b-1", { ko: makeSide("끄지 않는다") }));

    await pressEnter(findTestId("pairs-row-0"));
    expect(isDraft(0)).toBe(true);
    expect(findTestId("pairs-cell-0-ko").textContent).toBe("끄지 않는다"); // 초안은 그대로라, 바뀐 쪽을 말하지 않으면 다시 봐도 모른다
    expect(readTestId("pairs-changed-0")).toBe("The Korean text changed in the meantime. Read both texts again, then confirm.");

    await clickLater("pairs-confirm-0-en", 1000);
    await clickLater("pairs-confirm-0-en", 2000);
    expect(server.settled.map(({ blocks }) => blocks[0].partner_hash)).toEqual(["hash of b-1 한국어", "hash of 끄지 않는다"]);
    expect(isDraft(0)).toBe(false);
    expect(hasTestId("pairs-changed-0")).toBe(false);
  });

  it("does not ask to read again when nothing changed — the other language has no text to go back to", async () => {
    const server = createPairServer([makeDraftRow("b-1", { ko: null })]);
    await openPage(server);
    await clickTestId("pairs-discard-0-en");
    await clickTestId("pairs-ask-yes-0");
    expect(isDraft(0)).toBe(true);
    expect(readTestId("pairs-changed-0")).toContain("could not be done here");
    await clickLater("pairs-confirm-0-en", 1000); // 읽은 글 그대로라 한 번에
    expect(isDraft(0)).toBe(false);
    expect(server.settled.map(({ action, blocks }) => [action, blocks[0].partner_hash])).toEqual([["discard", null], ["confirm", null]]);
  });

  it("does not throw away a draft that was confirmed in another tab, and says so until the next thing is done", async () => {
    const server = threeDrafts();
    await openPage(server);
    server.setRow(makePairRow("b-1", { en: makeSide("b-1 by AI") })); // 글은 그대로, 표시만 지워졌다
    await clickTestId("pairs-discard-0-en");
    await clickTestId("pairs-ask-yes-0");
    expect(findTestId("pairs-cell-0-en").textContent).toBe("b-1 by AI");
    expect(readTestId("pairs-changed-0")).toBe("This text was confirmed in the meantime, so it was not discarded.");
    await clickTestId("pairs-confirm-2-en");
    expect(hasTestId("pairs-changed-0")).toBe(false);
  });

  it("takes a row away when its block was deleted in the meantime", async () => {
    const server = threeDrafts();
    const { countReads } = await openPage(server);
    server.rows = server.rows.filter((row) => row.block_id !== "b-1");
    await clickTestId("pairs-confirm-0-en");
    expect(countReads()).toBe(2);
    expect(findTestId("pairs-row-0").textContent).toContain("b-2");
  });

  it("says why a confirmation was refused, and shows the revision as it is now", async () => {
    const server = threeDrafts();
    const refused = vi.fn(() => json(409, { detail: { code: "revision_not_draft" } }));
    await openPage(server, { "POST /api/revisions/5/sources/en/drafts": refused });
    server.writable = []; // 다른 탭에서 얼렸다
    await clickTestId("pairs-confirm-0-en");
    expect(readTestId("pairs-ai-settle-error")).toBe("Not confirmed. Only a draft can be changed.");
    expect(isDraft(0)).toBe(true);
    expect(hasTestId("pairs-confirm-0-en")).toBe(false);
  });

  it("does not claim it failed when the answer was lost", async () => {
    const server = threeDrafts();
    await openPage(server, {
      "POST /api/revisions/5/sources/en/drafts": () => {
        throw new TypeError("Failed to fetch");
      },
    });
    vi.useFakeTimers();
    await act(async () => findTestId("pairs-confirm-0-en").click());
    expect(readTestId("pairs-ai-settle-error")).toContain("It may be done already");
    server.setRow(makePairRow("b-1"));
    await act(async () => vi.advanceTimersByTimeAsync(CUT_WRITE_MS));
    expect(isDraft(0)).toBe(false); // 다시 읽어 보인다
  });

  it("lets the editor open the source only after the confirmation is in", async () => {
    let finish: (response: Response) => void = () => undefined;
    const server = threeDrafts();
    await openPage(server, { "POST /api/revisions/5/sources/en/drafts": () => new Promise<Response>((resolve) => (finish = resolve)) });
    await clickTestId("pairs-confirm-0-en");
    expect(findTestId<HTMLButtonElement>("pairs-confirm-0-en").disabled).toBe(true);
    const opened = vi.fn();
    void waitForLastSaves(5, ["en"]).then(opened);
    await settle();
    expect(opened).not.toHaveBeenCalled();
    await answer(() => finish(json(200, { rows: [makePairRow("b-1")], changed: [], state: server.buildState() })));
    expect(opened).toHaveBeenCalledOnce();
    expect(isDraft(0)).toBe(false);
  });

  it("drops the question about a draft that is confirmed after all", async () => {
    const server = threeDrafts();
    await openPage(server);
    await clickTestId("pairs-discard-3-en");
    await pressEnter(findTestId("pairs-row-3"));
    expect(hasTestId("pairs-ask-3")).toBe(false);
    expect(server.settled.map(({ action }) => action)).toEqual(["confirm"]);
  });
});

describe("Enter only confirms what was read", () => {
  const drafts = (count: number) => createPairServer(Array.from({ length: count }, (_, index) => makeDraftRow(`b-${index + 1}`)));

  it("takes a second Enter right after the first for the same one, wherever the page moved the focus", async () => {
    const server = drafts(3);
    await openPage(server);
    await clickTestId("pairs-look-draft");
    await pressEnter(document.activeElement, 100);
    expect(server.settled).toEqual([]); // 단추에서 두 번 친 Enter
    await pressEnter();
    await pressEnter(document.activeElement, 300);
    expect(server.settled).toHaveLength(1);
    expect(document.activeElement).toBe(findTestId("pairs-row-1"));
    await pressEnter(document.activeElement, 500);
    expect(server.settled).toHaveLength(2);
  });

  it("does not confirm the block the page has just gone to", async () => {
    navigation.search = "block=b-2";
    const server = drafts(2);
    await openPage(server);
    expect(document.activeElement).toBe(findTestId("pairs-row-1"));
    await pressEnter(document.activeElement, 50);
    expect(server.settled).toEqual([]);
  });

  it("does not hold back someone who goes from row to row with the arrows", async () => {
    const server = drafts(2);
    await openPage(server);
    await pressKey(findTestId("pairs-row-0"), "ArrowDown");
    await pressEnter(document.activeElement, 50);
    expect(server.settled.map(({ blocks }) => blocks[0].block_id)).toEqual(["b-2"]);
  });

  it("only shows a row that was scrolled out of sight, and confirms with the Enter after that", async () => {
    const server = drafts(2);
    await openPage(server);
    findTestId("pairs-row-0").focus();
    placeRow("pairs-row-0", -300);
    vi.mocked(Element.prototype.scrollIntoView).mockClear();
    await pressEnter();
    expect(server.settled).toEqual([]);
    expect(vi.mocked(Element.prototype.scrollIntoView).mock.instances).toEqual([findTestId("pairs-row-0")]);
    placeRow("pairs-row-0", 200);
    await pressEnter(document.activeElement, 1100);
    expect(server.settled).toEqual([]);
    await pressEnter(document.activeElement, 2000);
    expect(server.settled).toHaveLength(1);
  });

  it("puts the focus on the row a mouse stepped to, and leaves it on the button for someone stepping with the keyboard", async () => {
    await openPage(drafts(3));
    await clickByMouse("pairs-next");
    expect(document.activeElement).toBe(findTestId("pairs-row-0"));
    findTestId("pairs-next").focus();
    await clickTestId("pairs-next");
    expect(findTestId("pairs-row-1").dataset.selected).toBe("true");
    expect(document.activeElement).toBe(findTestId("pairs-next"));
  });
});

describe("a draft whose text changed while the page was open", () => {
  /** 다른 사람이 한국어를 고쳤다 */
  const changeKorean = (server: PairServer, blockId: string, text = "끄지 않는다") => server.setRow({ ...findRow(server, blockId), ko: makeSide(text) });
  const findRow = (server: PairServer, blockId: string): PairRow => server.rows.find((row) => row.block_id === blockId) ?? makePairRow(blockId);
  const listNotices = () => Array.from(document.querySelectorAll<HTMLElement>('[data-testid^="pairs-changed-"]')).map((element) => element.dataset.testid);

  it("says so when the page reads again by itself, and takes the first Enter only for having seen it", async () => {
    const server = createPairServer([makeDraftRow("b-1"), makeDraftRow("b-2")]);
    await openPage(server);
    findTestId("pairs-row-0").focus();
    changeKorean(server, "b-1");
    await returnToTab();
    expect(findTestId("pairs-cell-0-ko").textContent).toBe("끄지 않는다");
    expect(readTestId("pairs-changed-0")).toBe("The Korean text changed in the meantime. Read both texts again, then confirm.");
    expect(readTestId("pairs-ai-changed")).toBe("Look again 1"); // 보던 자리가 아니어도, 화면을 읽어 주는 프로그램에도

    await pressEnter(document.activeElement, 1000);
    expect(server.settled).toEqual([]);
    expect(listNotices()).toEqual([]);
    expect(document.activeElement).toBe(findTestId("pairs-row-0"));

    await pressEnter(document.activeElement, 2000);
    expect(server.settled).toEqual([{ lang: "en", action: "confirm", blocks: [{ ...seen("b-1"), partner_hash: "hash of 끄지 않는다" }] }]);
    expect(isDraft(0)).toBe(false);
    expect(document.activeElement).toBe(findTestId("pairs-row-1"));
  });

  it("takes the first press of the button the same way, and a double click for one press", async () => {
    const server = createPairServer([makeDraftRow("b-1")]);
    await openPage(server);
    changeKorean(server, "b-1");
    await returnToTab();
    await clickLater("pairs-confirm-0-en", 1000);
    await clickLater("pairs-confirm-0-en", 1200);
    expect(server.settled).toEqual([]);
    expect(listNotices()).toEqual([]);
    await clickLater("pairs-confirm-0-en", 2000);
    expect(server.settled).toHaveLength(1);
  });

  it("leaves the notice where it is for a press that came together with the change", async () => {
    const server = createPairServer([makeDraftRow("b-1")]);
    await openPage(server);
    changeKorean(server, "b-1");
    await returnToTab();
    await clickLater("pairs-confirm-0-en", 100); // 앞의 글을 읽고 누른 것 — 알림을 보지 못했다
    expect(server.settled).toEqual([]);
    expect(listNotices()).toEqual(["pairs-changed-0"]);
  });

  it("does not take the second of two quick presses for the text the answer has just brought", async () => {
    const server = createPairServer([makeDraftRow("b-1")]);
    await openPage(server);
    changeKorean(server, "b-1");
    await clickLater("pairs-confirm-0-en", 0);
    await clickLater("pairs-confirm-0-en", 200);
    expect(server.settled.map(({ blocks }) => blocks[0].partner_hash)).toEqual(["hash of b-1 한국어"]);
    expect(isDraft(0)).toBe(true);
    expect(listNotices()).toEqual(["pairs-changed-0"]);
  });

  it("marks every draft that changed, picked before or not — and nothing else", async () => {
    const moved = makeSide("b-5 by AI", { is_draft: true, line: 40 });
    const server = createPairServer([makeDraftRow("b-1"), makeDraftRow("b-2"), makePairRow("b-3"), makeCopiedRow("b-4"), makeDraftRow("b-5")]);
    await openPage(server);
    for (const blockId of ["b-2", "b-3", "b-4"]) changeKorean(server, blockId);
    server.setRow(makeDraftRow("b-5", { en: moved })); // 위에 줄이 늘었을 뿐이다
    server.rows = [...server.rows, makeDraftRow("b-6")]; // 처음 보는 초안
    drawn.cells = 0;
    await returnToTab();
    expect(listNotices()).toEqual(["pairs-changed-1"]);
    expect(drawn.cells).toBe(5 * 2); // 바뀐 넷과 새 행만
    await pressEnter(findTestId("pairs-row-0"));
    expect(server.settled).toHaveLength(1); // 그대로인 행은 한 번에
  });

  it("keeps quiet about what was done here", async () => {
    const bothDrafts = makeDraftRow("b-2", { ko: makeSide("AI가 쓴 한국어", { is_draft: true }) });
    const server = createPairServer([makeCopiedRow("b-1"), bothDrafts, makeDraftRow("b-3")]);
    server.writable = ["en", "ko"];
    const { countReads } = await openPage(server);
    await clickTestId("pairs-make-0");
    await answer(() => server.pending[0].answer());
    await clickTestId("pairs-discard-1-en"); // 이 행은 한국어 초안이 남아 그대로 초안이다
    await clickTestId("pairs-ask-yes-1");
    await clickTestId("pairs-confirm-2-en");
    await returnToTab();
    expect(countReads()).toBe(4);
    expect([hasTestId("pairs-draft-0-en"), hasTestId("pairs-draft-1-ko")]).toEqual([true, true]);
    expect(listNotices()).toEqual([]);
  });

  it("keeps quiet about a discard of one of two drafts, also when its answer is so slow that the page reads again first", async () => {
    const server = createPairServer([makeDraftRow("b-1", { ko: makeSide("AI가 쓴 한국어", { is_draft: true }) })]);
    server.writable = ["en", "ko"];
    let finish = () => undefined as void;
    const discard = server.routes["POST /api/revisions/5/sources/en/drafts"];
    await openPage(server, {
      "POST /api/revisions/5/sources/en/drafts": async (init) => {
        const response = await discard(init); // 서버는 이미 버렸고 답만 늦다
        await new Promise<void>((resolve) => (finish = resolve));
        return response;
      },
    });
    await clickTestId("pairs-discard-0-en");
    vi.useFakeTimers();
    await act(async () => findTestId("pairs-ask-yes-0").click());
    await act(async () => void document.dispatchEvent(new Event("visibilitychange")));
    await act(async () => vi.advanceTimersByTimeAsync(LAST_SAVE_WAIT_MS)); // 다시 읽기는 보낸 쓰기를 여기까지만 기다린다
    expect(findTestId("pairs-cell-0-en").querySelector(".md-doc")?.textContent).toBe("AI가 쓴 한국어");
    expect(listNotices()).toEqual([]);
    await act(async () => finish());
    expect(hasTestId("pairs-draft-0-ko")).toBe(true);
    expect(listNotices()).toEqual([]);
  });

  it("names both languages when the other one changes too before anyone has looked, and only the new one after", async () => {
    const server = createPairServer([makeDraftRow("b-1")]);
    await openPage(server);
    changeKorean(server, "b-1");
    await returnToTab();
    server.setRow({ ...findRow(server, "b-1"), en: makeSide("fixed in another tab", { is_draft: true }) });
    await returnToTab();
    expect(readTestId("pairs-changed-0")).toBe("Both texts changed in the meantime. Read them again, then confirm.");
    await clickLater("pairs-confirm-0-en", 1000);
    changeKorean(server, "b-1", "켜지 않는다");
    await returnToTab();
    expect(readTestId("pairs-changed-0")).toContain("The Korean text changed");
    expect(server.settled).toEqual([]);
  });

  it("takes the notice away when somebody else confirmed the draft", async () => {
    const server = createPairServer([makeDraftRow("b-1")]);
    await openPage(server);
    changeKorean(server, "b-1");
    await returnToTab();
    server.setRow(makePairRow("b-1"));
    await returnToTab();
    expect(listNotices()).toEqual([]);
    expect(readTestId("pairs-ai-changed")).toBe("");
  });

  it("does not tell someone to confirm what is not theirs to confirm", async () => {
    const server = createPairServer([makeDraftRow("b-1")]);
    server.writable = ["ko"];
    await openPage(server);
    changeKorean(server, "b-1");
    await returnToTab();
    expect(isDraft(0)).toBe(true);
    expect(listNotices()).toEqual([]);
    expect(readTestId("pairs-ai-changed")).toBe("");
  });

  it("says how many of a chapter have just changed when it asks, and confirms them as they are now", async () => {
    const inChapter = { chapter: "b-h1" };
    const server = createPairServer([makePairRow("b-h1", inChapter), makeDraftRow("b-1", inChapter), makeDraftRow("b-2", inChapter)]);
    await openPage(server);
    await clickTestId("pairs-chapter-0");
    expect(readTestId("pairs-ask-0")).not.toContain("Just changed");
    await clickTestId("pairs-ask-no-0");

    changeKorean(server, "b-2");
    await returnToTab();
    await clickTestId("pairs-chapter-0");
    expect(readTestId("pairs-ask-0")).toContain("Have you read all 2 suggestions of this chapter next to the other language? Just changed: 1");
    await clickTestId("pairs-ask-yes-0");
    expect(server.settled).toEqual([{ lang: "en", action: "confirm", blocks: [seen("b-1"), { ...seen("b-2"), partner_hash: "hash of 끄지 않는다" }] }]);
    expect([1, 2].map(isDraft)).toEqual([false, false]);
    expect(listNotices()).toEqual([]);
  });
});

describe("who can do what", () => {
  it("still confirms and discards when AI is off", async () => {
    const server = createPairServer([makeCopiedRow("b-1"), makeDraftRow("b-2")]);
    server.isOn = false;
    await openPage(server);
    expect(hasTestId("pairs-ai-draft-en")).toBe(false);
    expect(hasTestId("pairs-make-0")).toBe(false);
    expect(findTestId("pairs-look-draft").dataset.count).toBe("1");
    await clickTestId("pairs-confirm-1-en");
    expect(isDraft(1)).toBe(false);
  });

  it("shows a reader the drafts and nothing to press", async () => {
    const server = createPairServer([makeCopiedRow("b-1", { en: makeSide("b-1 한국어") }), makeDraftRow("b-2")]);
    server.writable = [];
    await openPage(server);
    expect(isDraft(1)).toBe(true);
    expect(findTestId("pairs-table").querySelectorAll("button")).toHaveLength(0);
    await pressEnter(findTestId("pairs-row-1"));
    expect(server.settled).toEqual([]);
  });

  it("does not send what another tab finished, and stops when the revision was frozen there", async () => {
    const server = createPairServer(copies(5));
    await openPage(server);
    await clickTestId("pairs-ai-draft-en");
    server.setRow(makeDraftRow("b-3")); // 다른 탭의 돌리기가 먼저 만들었다
    await answer(() => server.pending[0].answer());
    expect(listSent(server)).toEqual(["b-2", "b-4"]);

    server.writable = [];
    await answer(() => server.pending[0].refuse(409, "revision_not_draft"));
    await answer(() => server.pending[0].refuse(409, "revision_not_draft"));
    expect(readTestId("pairs-ai-error")).toBe("Only a draft can be changed.");
    expect(server.pending).toEqual([]);
    expect(hasTestId("pairs-ai-draft-en")).toBe(false);
    expect(isDraft(2)).toBe(true);
  });

  it("reads again when the person comes back to the tab", async () => {
    const server = createPairServer(copies(2));
    await openPage(server);
    server.setRow(makePairRow("b-1"));
    await returnToTab();
    expect(findTestId("pairs-cell-0-en").textContent).toBe("b-1 in English");
    expect(readTestId("pairs-ai-draft-en")).toBe("Suggest EN 1");
  });

  it("shows the rows even if what is left to translate and check cannot be read", async () => {
    await openPage(createPairServer(copies(1)), { "GET /api/ai/revisions/5": () => json(500, {}) });
    expect(hasTestId("pairs-row-0")).toBe(true);
    expect(readTestId("pairs-ai-state-error")).toContain("Could not read what is left to translate and check");
  });
});

describe("going to a row", () => {
  it("goes to the block in the address and marks it", async () => {
    navigation.search = "block=b-3";
    await openPage(createPairServer(copies(4)));
    const row = findTestId("pairs-row-2");
    expect(row.dataset.selected).toBe("true");
    expect(document.activeElement).toBe(row);
    expect(vi.mocked(Element.prototype.scrollIntoView).mock.instances[0]).toBe(row);
    expect(hasTestId("pairs-block-gone")).toBe(false);
  });

  it("says so when that block is not there any more", async () => {
    navigation.search = 'block=b-"]gone';
    await openPage(createPairServer(copies(2)));
    expect(readTestId("pairs-block-gone")).toContain("not in this revision any more");
    expect(hasTestId("pairs-row-1")).toBe(true);
  });

  it("moves with the arrow keys", async () => {
    await openPage(createPairServer(copies(3)));
    await pressKey(findTestId("pairs-row-0"), "ArrowDown");
    expect(document.activeElement).toBe(findTestId("pairs-row-1"));
    expect(findTestId("pairs-row-1").dataset.selected).toBe("true");
    await pressKey(findTestId("pairs-row-1"), "ArrowUp");
    expect(document.activeElement).toBe(findTestId("pairs-row-0"));
  });

  it("keeps the picked row when rows are added above it", async () => {
    const server = createPairServer([makePairRow("b-1"), makePairRow("b-2")]);
    await openPage(server);
    await clickTestId("pairs-row-1");
    server.rows = [makePairRow("b-0"), ...server.rows];
    await returnToTab();
    expect(findTestId("pairs-row-2").dataset.selected).toBe("true");
    expect(findTestId("pairs-row-2").textContent).toContain("b-2");
  });

  it("remembers the row in the address when it opens the editor, so Back comes to it", async () => {
    await openPage(createPairServer([makePairRow("b-1", { ko: makeSide("글", { line: 8 }) })]));
    await act(async () => {
      findTestId("pairs-cell-0-ko").dispatchEvent(new MouseEvent("dblclick", { bubbles: true }));
    });
    expect(window.location.search).toBe("?block=b-1");
    expect(navigation.push).toHaveBeenLastCalledWith("/documents/9/revisions/5?lang=ko&line=8");
  });

  it("asks for the line again while drafts are being put in above it", async () => {
    const server = createPairServer([makeMissingRow("b-1"), makePairRow("b-2", { en: makeSide("x", { line: 5 }), ko: makeSide("엑스", { line: 7 }) })]);
    const { fetchMock } = await openPage(server, { "GET /api/revisions/5/pair-line?from=ko&to=en&line=7": () => json(200, { line: 9, found: true }) });
    await clickTestId("pairs-ai-draft-en");
    const open = (cell: string) => act(async () => void findTestId(cell).dispatchEvent(new MouseEvent("dblclick", { bubbles: true })));
    await open("pairs-cell-1-ko");
    expect(navigation.push).toHaveBeenLastCalledWith("/documents/9/revisions/5?lang=ko&line=7"); // 한국어 줄은 그대로다
    await open("pairs-cell-1-en");
    await settle();
    expect(navigation.push).toHaveBeenLastCalledWith("/documents/9/revisions/5?lang=en&line=9");
    expect(listCalls(fetchMock).filter((call) => call.includes("pair-line"))).toHaveLength(1);
  });

  it.each([
    ["the page was left", "leave"],
    ["a link was pressed", "link"],
    ["something else was opened", "other"],
  ])("does not pull the person to the editor when the line comes after %s", async (_, how) => {
    let finish: (response: Response) => void = () => undefined;
    const server = createPairServer([makeMissingRow("b-1"), makePairRow("b-2", { en: makeSide("x", { line: 5 }), ko: makeSide("엑스", { line: 7 }) })]);
    stubApi({
      "GET /api/revisions/5": () => json(200, makeRevision(["en", "ko"])),
      ...server.routes,
      "GET /api/revisions/5/pair-line?from=ko&to=en&line=7": () => new Promise<Response>((resolve) => (finish = resolve)),
    });
    let leave = () => undefined as void;
    function Shell() {
      const [isOpen, setIsOpen] = useState(true);
      leave = () => setIsOpen(false);
      return isOpen ? <PairsPage /> : null;
    }
    await renderUi(<Shell />);
    await clickTestId("pairs-ai-draft-en");
    const open = (cell: string) => act(async () => void findTestId(cell).dispatchEvent(new MouseEvent("dblclick", { bubbles: true })));
    await open("pairs-cell-1-en");
    expect(navigation.push).not.toHaveBeenCalled();
    if (how === "leave") await act(async () => leave());
    if (how === "link") {
      findTestId("pairs-back").addEventListener("click", (event) => event.preventDefault()); // jsdom은 주소로 옮겨 가지 못한다
      await clickTestId("pairs-back");
    }
    if (how === "other") await open("pairs-cell-1-ko");
    await answer(() => finish(json(200, { line: 9, found: true })));
    expect(navigation.push.mock.calls).toEqual(how === "other" ? [["/documents/9/revisions/5?lang=ko&line=7"]] : []);
  });
});
