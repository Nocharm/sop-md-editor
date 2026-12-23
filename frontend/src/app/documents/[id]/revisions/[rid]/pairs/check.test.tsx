// 짝 보기의 번역 확인 시험 — 진짜 화면에 가짜 서버를 물려 안 본 짝 묻기(둘씩 · 멈춤 · 판이 얼어 멈춤), 의심만 행에 달리는지(안 본 짝 · 문제없는 짝에는 아무 표시도 없음), 화면 언어의 까닭, 문제없음과 되돌리기, 살펴볼 행에 듦, 뺀 짝의 까닭, AI가 꺼진 서버 · 읽기만 하는 사람.
import { act } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { AiState } from "@/lib/api-ai";
import type { PairRow, PairSuspect } from "@/lib/api-pairs";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";
import { createPairServer, makeAiState, makePairRow, type PairServer } from "@/test-utils/pair-fixtures";
import { makeRevision } from "@/test-utils/review-page";

import PairsPage from "./page";

const navigation = vi.hoisted(() => ({ push: vi.fn<(href: string) => void>(), search: "" }));
vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "9", rid: "5" }),
  useRouter: () => ({ push: navigation.push }),
  useSearchParams: () => new URLSearchParams(navigation.search),
}));

installDomHarness();

const CLOSER = {"login_id":"kim.qa","name":"Kim QA","korean_name":"김큐에이","department":"QA","korean_dept":"품질"};
const READ_PAIRS = "GET /api/revisions/5/pairs";

interface PendingCheck {
  blockIds: string[];
  signal: AbortSignal;
  answer: (suspects?: Record<string, Partial<PairSuspect>>) => void;
  refuse: (status: number, code: string) => void;
}

interface CheckServer {
  pairs: PairServer;
  unseen: Set<string>;
  seen: number;
  isOn: boolean;
  canCheck: boolean;
  skipped: Record<string, number>;
  pending: PendingCheck[];
  dismissStatus: number;
}

let nextId = 1;

/** 번역 확인이 있는 판 5 — 안 본 짝은 2개씩 묶어 주고, 답에 적은 짝만 의심이 된다 */
function createCheckServer(rows: PairRow[], unseen: string[]): CheckServer {
  const pairs = createPairServer(rows);
  const server: CheckServer = { pairs, unseen: new Set(unseen), seen: 0, isOn: true, canCheck: true, skipped: {}, pending: [], dismissStatus: 200 };

  function buildState(): AiState {
    const open = pairs.rows.filter((row) => row.suspect && row.suspect.dismissed_by === null).length;
    const list = [...server.unseen];
    const batches = server.canCheck ? Array.from({ length: Math.ceil(list.length / 2) }, (_, index) => list.slice(index * 2, index * 2 + 2)) : [];
    return makeAiState([], { is_on: server.isOn, can_check: server.canCheck, drafts: [], check: { seen: server.seen, suspects: open, unseen: list.length, skipped: server.skipped, batches } });
  }

  function handleCheck(init: RequestInit | undefined): Promise<Response> {
    const { block_ids: blockIds } = JSON.parse(String(init?.body)) as { block_ids: string[] };
    const signal = init?.signal;
    if (!signal) throw new Error("a check request must be able to be cut");
    return new Promise<Response>((resolve, reject) => {
      const end = () => {
        server.pending = server.pending.filter((each) => each !== request);
      };
      const request: PendingCheck = {
        blockIds,
        signal,
        answer: (suspects = {}) => {
          end();
          for (const blockId of blockIds) {
            server.unseen.delete(blockId);
            server.seen += 1;
            const found = suspects[blockId];
            if (found) pairs.setRow({ ...pairs.rows.find((row) => row.block_id === blockId)!, suspect: makeSuspect(found) });
          }
          resolve(json(200, { rows: pairs.rows.filter((row) => blockIds.includes(row.block_id)), failed: [], state: buildState() }));
        },
        refuse: (status, code) => {
          end();
          resolve(json(status, { detail: { code } }));
        },
      };
      server.pending = [...server.pending, request];
      signal.addEventListener("abort", () => {
        end();
        reject(new DOMException("aborted", "AbortError"));
      });
    });
  }

  function handleDismiss(id: number, init: RequestInit | undefined): Response {
    if (server.dismissStatus !== 200) return json(server.dismissStatus, { detail: { code: "pair_check_not_found" } });
    const { dismissed } = JSON.parse(String(init?.body)) as { dismissed: boolean };
    const changed = pairs.rows.filter((row) => row.suspect?.id === id).map((row) => ({ ...row, suspect: { ...row.suspect!, dismissed_by: dismissed ? CLOSER : null, dismissed_at: dismissed ? "2026-12-22T10:30:00+09:00" : null } }));
    for (const row of changed) pairs.setRow(row);
    return json(200, { rows: changed, state: buildState() });
  }

  pairs.routes = {
    ...pairs.routes,
    "GET /api/ai/revisions/5": () => json(200, buildState()),
    "POST /api/ai/revisions/5/check": handleCheck,
  };
  for (let id = 1; id <= 20; id += 1) pairs.routes[`PATCH /api/ai/pair-checks/${id}`] = (init) => handleDismiss(id, init);
  return server;
}

function makeSuspect(extra: Partial<PairSuspect> = {}): PairSuspect {
  nextId += 1;
  return { id: nextId, verdict: "meaning", en: "", ko: "", note_en: "", note_ko: "", dismissed_by: null, dismissed_at: null, ...extra };
}

const ROWS = (): PairRow[] => ["b-1", "b-2", "b-3", "b-4"].map((id) => makePairRow(id));

async function openPage(server: CheckServer) {
  const fetchMock = stubApi({ "GET /api/revisions/5": () => json(200, makeRevision(["en", "ko"])), ...server.pairs.routes });
  await renderUi(<PairsPage />);
  return { countReads: () => listCalls(fetchMock).filter((call) => call === READ_PAIRS).length };
}

async function answer(run: () => void): Promise<void> {
  await act(async () => run());
  await settle();
}

beforeEach(() => {
  nextId = 0;
  navigation.push.mockReset();
  navigation.search = "";
  window.history.replaceState(null, "", "/");
  Element.prototype.scrollIntoView = vi.fn();
});

describe("asking for the translation check", () => {
  it("sends the pairs nobody has looked at two batches at a time, and marks only the suspects", async () => {
    const server = createCheckServer(ROWS(), ["b-1", "b-2", "b-3", "b-4"]);
    await openPage(server);
    expect(readTestId("pairs-ai-check")).toBe("Check translations 4");
    expect(readTestId("pairs-ai-check-summary")).toBe("Look again 0 · Checked 0 · Not checked 4"); // 본 것이 없어도 안 본 수는 머리에 보인다

    await clickTestId("pairs-ai-check");
    expect(server.pending.map((request) => request.blockIds.join("+"))).toEqual(["b-1+b-2", "b-3+b-4"]);
    expect(readTestId("pairs-ai-progress")).toBe("Checked 0 / 4");
    expect(findTestId<HTMLButtonElement>("pairs-ai-check").disabled).toBe(true); // 초안 만들기와 같은 실행 — 둘이 동시에 돌지 않는다

    await answer(() => server.pending[0].answer({ "b-2": { en: "Do not", ko: "한다", note_en: "The meaning is reversed.", note_ko: "뜻이 반대입니다." } }));
    await answer(() => server.pending[0].answer());
    expect(readTestId("pairs-ai-progress")).toBe("Checked 4 / 4 · Finished.");
    expect(readTestId("pairs-ai-check-summary")).toBe("Look again 1 · Checked 4 · Not checked 0");
    expect(hasTestId("pairs-ai-check")).toBe(false);

    // 의심이 없는 짝에는 아무 표시도 없다 — 본 짝도 안 본 짝처럼
    expect([0, 1, 2, 3].map((index) => findTestId(`pairs-row-${index}`).dataset.suspect)).toEqual(["none", "open", "none", "none"]);
    expect([0, 2, 3].some((index) => hasTestId(`pairs-suspect-${index}`))).toBe(false);
    expect(readTestId("pairs-suspect-words-1")).toBe("“Do not” ≠ “한다”");
    expect(readTestId("pairs-suspect-note-1")).toBe("The meaning is reversed.");
    expect(findTestId("pairs-suspect-1").textContent).toContain("Look again: the meaning may differ");
    expect(findTestId("pairs-row-1").className).toContain("[border-left-style:dotted]");
    expect(readTestId("pairs-ai-check-note")).toBe("A pair without a mark is not confirmed correct."); // 표시가 없는 짝이 맞다는 뜻이 아니다 — 요약 곁에 늘
    expect(findTestId("pairs-ai-check-summary").getAttribute("role")).toBe("status"); // 화면 낭독기가 수를 듣는다
  });

  it("writes the reason in the language of the screen", async () => {
    window.localStorage.setItem("smde.lang", "ko");
    const server = createCheckServer([makePairRow("b-1", { suspect: makeSuspect({ en: "Do not", ko: "한다", note_en: "Reversed.", note_ko: "뜻이 반대입니다." }) })], []);
    server.seen = 1;
    await openPage(server);
    expect(readTestId("pairs-suspect-note-0")).toBe("뜻이 반대입니다.");
    expect(readTestId("pairs-suspect-dismiss-0")).toBe("문제없음");
    expect(readTestId("pairs-ai-check-summary")).toBe("다시 볼 곳 1 · 점검 완료 1 · 미점검 0");
  });

  it("stops and cuts the requests, and the pairs not asked stay unseen", async () => {
    const server = createCheckServer(ROWS(), ["b-1", "b-2", "b-3", "b-4"]);
    await openPage(server);
    await clickTestId("pairs-ai-check");
    const signals = server.pending.map((request) => request.signal);
    await clickTestId("pairs-ai-stop");
    expect(signals.every((signal) => signal.aborted)).toBe(true);
    expect(readTestId("pairs-ai-progress")).toContain("Stopped");
    expect(readTestId("pairs-ai-check")).toBe("Check translations 4");
  });

  it("does not end as if everything was seen when the revision froze meanwhile", async () => {
    const server = createCheckServer(ROWS(), ["b-1", "b-2", "b-3", "b-4"]);
    await openPage(server);
    await clickTestId("pairs-ai-check");
    await answer(() => server.pending[0].refuse(409, "revision_not_draft"));
    expect(readTestId("pairs-ai-error")).toBe("Only a draft can be changed.");
    expect(readTestId("pairs-ai-progress") ?? "").not.toContain("Finished");
    await answer(() => server.pending[0].answer());
    expect(readTestId("pairs-ai-check-summary")).toBe("Look again 0 · Checked 2 · Not checked 2");
  });

  it("says that pairs which cannot be asked were left out, and why", async () => {
    const server = createCheckServer(ROWS(), []);
    server.seen = 2;
    server.skipped = { same_text: 3, draft: 1 };
    await openPage(server);
    expect(readTestId("pairs-ai-skipped")).toBe("Pairs that cannot be asked were left out (4)");
    await clickTestId("pairs-ai-skipped");
    expect(readTestId("pairs-ai-skipped-same_text")).toBe("Both languages have the same text3");
    expect(readTestId("pairs-ai-skipped-draft")).toBe("A suggested translation nobody has confirmed1");
  });
});

describe("what the head says", () => {
  it("tells the pairs not seen to someone who cannot ask, even when none was seen", async () => {
    const server = createCheckServer(ROWS(), ["b-1", "b-2"]);
    server.canCheck = false;
    await openPage(server);
    expect(readTestId("pairs-ai-check-summary")).toBe("Look again 0 · Checked 0 · Not checked 2");
    expect(hasTestId("pairs-ai-check-note")).toBe(true);
  });

  it("counts the pairs left unseen by the server's number when a run ends, and words a stop for the check", async () => {
    const server = createCheckServer(ROWS(), ["b-1", "b-2", "b-3", "b-4"]);
    await openPage(server);
    await clickTestId("pairs-ai-check");
    await answer(() => server.pending[0].answer());
    await answer(() => server.pending[0].refuse(409, "revision_not_draft"));
    expect(readTestId("pairs-ai-check-summary")).toBe("Look again 0 · Checked 2 · Not checked 2");
    await clickTestId("pairs-ai-check");
    await clickTestId("pairs-ai-stop");
    expect(readTestId("pairs-ai-progress")).toBe("Stopped. The pairs already checked stay.");
  });
});

describe("closing a suspicion", () => {
  const withSuspect = () => {
    const server = createCheckServer([makePairRow("b-1"), makePairRow("b-2", { suspect: makeSuspect({ en: "Do not", ko: "한다", note_en: "Reversed." }) })], []);
    server.seen = 2;
    return server;
  };

  it("closes it with one press, shows who and when on that row, and undoes it there", async () => {
    const server = withSuspect();
    await openPage(server);
    expect(readTestId("pairs-count")).toBe("1 rows need a look");

    await clickTestId("pairs-suspect-dismiss-1");
    expect(findTestId("pairs-row-1").dataset.suspect).toBe("dismissed");
    expect(findTestId("pairs-suspect-1").textContent).toContain("Closed as no problem by Kim QA");
    expect(findTestId("pairs-suspect-1").textContent).toContain("2026");
    expect(hasTestId("pairs-suspect-words-1")).toBe(false);
    expect(readTestId("pairs-count")).toBe("0 rows need a look");
    expect(readTestId("pairs-ai-check-summary")).toBe("Look again 0 · Checked 2 · Not checked 0");
    expect(document.activeElement).toBe(findTestId("pairs-row-1")); // 누른 단추가 바뀌어도 글쇠가 그 행에서 이어진다

    await clickTestId("pairs-suspect-undo-1");
    expect(findTestId("pairs-row-1").dataset.suspect).toBe("open");
    expect(readTestId("pairs-count")).toBe("1 rows need a look");
  });

  it("sends two closings one after the other, so that an old count never lands on a new one", async () => {
    const server = createCheckServer([makePairRow("b-1", { suspect: makeSuspect() }), makePairRow("b-2", { suspect: makeSuspect() })], []);
    server.seen = 2;
    const gates: (() => void)[] = [];
    const sent: string[] = [];
    for (const id of [1, 2]) {
      const route = server.pairs.routes[`PATCH /api/ai/pair-checks/${id}`];
      server.pairs.routes[`PATCH /api/ai/pair-checks/${id}`] = (init) =>
        new Promise<Response>((resolve) => {
          sent.push(String(id));
          gates.push(() => resolve(route(init) as Response));
        });
    }
    await openPage(server);
    await clickTestId("pairs-suspect-dismiss-0");
    await clickTestId("pairs-suspect-dismiss-1");
    expect(sent).toEqual(["1"]);
    await answer(() => gates[0]());
    await settle();
    expect(sent).toEqual(["1", "2"]);
    await answer(() => gates[1]());
    expect(readTestId("pairs-ai-check-summary")).toBe("Look again 0 · Checked 2 · Not checked 0");
  });

  it("goes to the suspect rows with Previous and Next", async () => {
    const server = withSuspect();
    await openPage(server);
    await clickTestId("pairs-next");
    expect(findTestId("pairs-row-1").dataset.selected).toBe("true");
    expect(findTestId<HTMLButtonElement>("pairs-next").disabled).toBe(true);
  });

  it("reads the rows again and says so when the text changed before it was closed", async () => {
    const server = withSuspect();
    server.dismissStatus = 404;
    const { countReads } = await openPage(server);
    await clickTestId("pairs-suspect-dismiss-1");
    expect(readTestId("pairs-ai-dismiss-error")).toContain("no longer there");
    expect(countReads()).toBe(2);
  });
});

describe("when AI is off, or the person can only read", () => {
  it("shows the suspicion and lets it be closed, but has no button to ask", async () => {
    const server = createCheckServer([makePairRow("b-1", { suspect: makeSuspect({ note_en: "Reversed." }) })], ["b-2"]);
    server.isOn = false;
    server.seen = 1;
    await openPage(server);
    expect(hasTestId("pairs-ai-check")).toBe(false);
    expect(readTestId("pairs-ai-check-summary")).toBe("Look again 1 · Not checked 1");
    await clickTestId("pairs-suspect-dismiss-0");
    expect(findTestId("pairs-row-0").dataset.suspect).toBe("dismissed");
  });

  it("shows it to someone who cannot close it, without the buttons", async () => {
    const server = createCheckServer([makePairRow("b-1", { suspect: makeSuspect({ note_en: "Reversed." }) })], ["b-2"]);
    server.canCheck = false;
    server.seen = 1;
    await openPage(server);
    expect(findTestId("pairs-row-0").dataset.suspect).toBe("open");
    expect(hasTestId("pairs-suspect-dismiss-0")).toBe(false);
    expect(hasTestId("pairs-ai-check")).toBe(false);
    expect(readTestId("pairs-ai-check-summary")).toBe("Look again 1 · Checked 1 · Not checked 1"); // 안 본 짝은 권한과 상관없이 센 수
  });
});
