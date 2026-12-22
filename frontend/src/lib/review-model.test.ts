// 검토 화면의 순수 판단 시험 — 거르기 · 자리 · 낱말 비교 · 쓰던 의견 이어받기 · 마감까지 남은 날 · 이름과 때.
import { describe, expect, it } from "vitest";

import type { AnchorInput } from "./api-review";
import {
  buildDraft,
  buildReviewHref,
  canSubmitDraft,
  clearSentWork,
  countDaysLeft,
  countOpen,
  describeDaysLeft,
  diffWords,
  displayDepartmentForLang,
  filterThreads,
  formatShortDate,
  formatThreadTime,
  hasTypedDraft,
  hasUnsentText,
  isCardInUse,
  listThreadPeople,
  NO_WORK,
  pickActiveRound,
  pickNextThread,
  pickReviewLang,
  placeThread,
  readUnsentText,
  toKstDate,
  toSelectedMark,
  toSingleLine,
  toTextMark,
} from "./review-model";
import { GENERAL_ANCHOR, makeAnchor, makeMessage, makeRound, makeThread, REVIEWER, STALE_ANCHOR, WRITER } from "@/test-utils/review-fixtures";

const NONE: ReadonlySet<number> = new Set();
const ALL = { state: "all", personId: null, blockId: null } as const;

function anchorOf(quote: string): AnchorInput {
  return { block_id: "b-aaaa", quote, prefix: "", suffix: "", start: 0 };
}

describe("the comment list", () => {
  const threads = [
    makeThread(1, { anchor: GENERAL_ANCHOR, quote: "" }),
    makeThread(2, { created_by: WRITER }),
    makeThread(3, { state: "resolved", anchor: makeAnchor(4, 4, { block_id: "b-bbbb" }) }),
  ];

  it("shows open comments, by person and by paragraph, in the server's order", () => {
    expect(filterThreads(threads, { ...ALL, state: "open" }, NONE).map(({ id }) => id)).toEqual([1, 2]);
    expect(filterThreads(threads, ALL, NONE).map(({ id }) => id)).toEqual([1, 2, 3]);
    expect(filterThreads(threads, { ...ALL, personId: REVIEWER.login_id }, NONE).map(({ id }) => id)).toEqual([1, 3]);
    expect(filterThreads(threads, { ...ALL, blockId: "b-aaaa" }, NONE).map(({ id }) => id)).toEqual([2]);
  });

  it("keeps the selected card and one with a half-written reply even when the filters leave them out", () => {
    expect(filterThreads(threads, { ...ALL, state: "open" }, new Set([3])).map(({ id }) => id)).toEqual([1, 2, 3]);
  });

  it("counts open comments and lists each person once", () => {
    expect(countOpen(threads)).toBe(2);
    expect(listThreadPeople(threads).map((person) => person.login_id)).toEqual(["qc.lee", "qa.jung"]);
  });

  it("puts a new comment where the document has it and replaces a known one in place", () => {
    const list = [
      makeThread(1, { anchor: GENERAL_ANCHOR }),
      makeThread(2, { anchor: makeAnchor(0, 2) }),
      makeThread(3, { anchor: makeAnchor(0, 2, { block_id: "b-cccc", block_line: 9 }) }),
      makeThread(4, { anchor: STALE_ANCHOR }),
    ];
    expect(placeThread(list, makeThread(5, { anchor: makeAnchor(7, 2) })).map(({ id }) => id)).toEqual([1, 2, 5, 3, 4]);
    expect(placeThread(list, makeThread(6, { anchor: GENERAL_ANCHOR })).map(({ id }) => id)).toEqual([1, 6, 2, 3, 4]);
    const missing = makeThread(7, { anchor: { ...STALE_ANCHOR, reason: "block_missing", block_line: null } });
    expect(placeThread(list, missing).map(({ id }) => id)).toEqual([1, 2, 3, 4, 7]); // 문단이 사라진 의견은 서버도 맨 끝에 둔다
    expect(placeThread(list, makeThread(3, { state: "resolved" })).map(({ id, state }) => `${id} ${state}`)).toEqual(["1 open", "2 open", "3 resolved", "4 open"]);
  });

  it("goes through overlapping comments one by one, shortest first", () => {
    const long = makeThread(1, { quote: "0.5% 이내로" });
    const short = makeThread(2, { quote: "0.5%" });
    expect(pickNextThread([long, short], null)?.id).toBe(2);
    expect(pickNextThread([long, short], 2)?.id).toBe(1);
    expect(pickNextThread([long, short], 1)?.id).toBe(2);
    expect(pickNextThread([], 1)).toBeNull();
  });
});

describe("marks on the preview", () => {
  it("paints only text the server still found, and points at the paragraph for the rest", () => {
    expect(toTextMark(makeThread(1))).toEqual({ block_id: "b-aaaa", start: 4, quote: "0.5%" });
    expect(toTextMark(makeThread(1, { state: "accepted", suggestion_text: "0.3%" }))).toEqual({ block_id: "b-aaaa", start: 4, quote: "0.3%" }); // 그 자리에는 넣은 글이 있다
    expect(toTextMark(makeThread(1, { anchor: STALE_ANCHOR }))).toBeNull();
    expect(toTextMark(makeThread(1, { anchor: GENERAL_ANCHOR, quote: "" }))).toBeNull();
    expect(toSelectedMark(makeThread(1, { anchor: STALE_ANCHOR }))).toEqual({ block_id: "b-aaaa", start: null, quote: "0.5%" });
    expect(toSelectedMark(makeThread(1, { anchor: GENERAL_ANCHOR, quote: "" }))).toBeNull();
  });
});

describe("what a card still holds", () => {
  const thread = makeThread(1, { messages: [makeMessage(10, "본문"), makeMessage(11, "답글")] });
  const edit = { messageId: 11, body: "고친 답글", suggestion: "", isTouched: true };

  it("lets go of the text that went along, and of everything once the comment itself is deleted", () => {
    expect(clearSentWork(thread, { type: "reply", body: "답" })).toEqual({ reply: "" });
    expect(clearSentWork(thread, { type: "reject", body: "까닭" })).toEqual({ reply: "" });
    expect(clearSentWork(thread, { type: "resolve", applied: true, body: "" })).toEqual({});
    expect(clearSentWork(thread, { type: "edit", messageId: 11, body: "고친 답글", suggestionText: null })).toEqual({ edit: null });
    expect(clearSentWork(thread, { type: "delete", messageId: 11 })).toEqual({});
    expect(clearSentWork(thread, { type: "delete", messageId: 10 })).toEqual({ reply: "", edit: null });
    expect(clearSentWork(thread, { type: "accept" })).toEqual({});
  });

  it("knows words that would be lost from a box that was only opened", () => {
    const opened = { ...NO_WORK, edit: { ...edit, isTouched: false } };
    expect([hasUnsentText(opened), isCardInUse(opened)]).toEqual([false, true]);
    expect(hasUnsentText({ ...NO_WORK, edit })).toBe(true);
    expect(hasUnsentText({ ...NO_WORK, reply: "  " })).toBe(false);
    expect(isCardInUse({ ...NO_WORK, isBusy: true })).toBe(true);
    expect(readUnsentText({ ...NO_WORK, reply: "쓰던 답글", edit })).toBe("쓰던 답글\n고친 답글");
  });
});

describe("diffWords", () => {
  it("strikes the changed word and adds the new one", () => {
    expect(diffWords("칭량은 ±0.5% 이내로", "칭량은 ±0.3% 이내로")).toEqual([
      { op: "same", text: "칭량은 " },
      { op: "del", text: "±0.5%" },
      { op: "ins", text: "±0.3%" },
      { op: "same", text: " 이내로" },
    ]);
  });

  it("joins neighbouring changes, with the spaces between them", () => {
    expect(diffWords("저울을 매일 닦는다", "바닥을 자주 닦는다")).toEqual([
      { op: "del", text: "저울을 매일" },
      { op: "ins", text: "바닥을 자주" },
      { op: "same", text: " 닦는다" },
    ]);
  });

  it("shows an empty suggestion as deleting the whole text and an equal one as no change", () => {
    expect(diffWords("닦는다", "")).toEqual([{ op: "del", text: "닦는다" }]);
    expect(diffWords("닦는다", "닦는다")).toEqual([{ op: "same", text: "닦는다" }]);
  });

  it("always rebuilds both texts from its pieces", () => {
    const words = ["칭량", "저울", "±0.5%", "이내", "한다", " ", "  ", "\n", "\t"];
    let seed = 7;
    const pick = () => {
      seed = (seed * 48271) % 2147483647; // 되풀이되는 무작위 — 실패하면 같은 글로 다시 볼 수 있게
      return words[seed % words.length];
    };
    for (let round = 0; round < 300; round += 1) {
      const before = Array.from({ length: round % 12 }, pick).join("");
      const after = Array.from({ length: (round * 5) % 11 }, pick).join("");
      const pieces = diffWords(before, after);
      expect(pieces.flatMap(({ op, text }) => (op === "ins" ? [] : text)).join("")).toBe(before);
      expect(pieces.flatMap(({ op, text }) => (op === "del" ? [] : text)).join("")).toBe(after);
      for (let index = 1; index < pieces.length; index += 1) expect(pieces[index].op).not.toBe(pieces[index - 1].op);
    }
  });

  it.each<[string, number, number]>([
    ["at the most words it still compares one by one", 499, 499], // 낱말과 사이 빈칸 — 997 × 997칸
    ["for the longest texts the server takes", 1000, 2000],
  ])("stays quick %s", (_, oldWords, newWords) => {
    const before = Array.from({ length: oldWords }, (_word, index) => String.fromCharCode(97 + (index % 7))).join(" ");
    const after = Array.from({ length: newWords }, (_word, index) => String.fromCharCode(100 + (index % 5))).join(" ");
    const started = performance.now();
    const pieces = diffWords(before, after);
    expect(performance.now() - started).toBeLessThan(200); // 카드를 그릴 때마다 — 느린 시험 기계에서도 넉넉히
    expect(pieces.length).toBeGreaterThan(1);
  });
});

describe("the comment being written", () => {
  it("fills the suggestion with the selected text on one line", () => {
    expect(buildDraft(null, "suggestion", anchorOf("온도\t20 ℃\n시간"))).toMatchObject({ body: "", suggestion: "온도 20 ℃ 시간" });
    expect(toSingleLine("가\r\n나\n다\t라")).toBe("가 나 다 라");
  });

  it("starts anew each time, even at the same place, so that the box takes the cursor again", () => {
    const first = buildDraft(null, "comment", anchorOf("0.5%"));
    expect(buildDraft(first, "comment", anchorOf("0.5%")).turn).not.toBe(first.turn);
  });

  it("has words to lose only once something was typed", () => {
    const picked = buildDraft(null, "suggestion", anchorOf("온도\t시간"));
    expect(hasTypedDraft(picked)).toBe(false);
    expect(hasTypedDraft({ ...picked, suggestion: "" })).toBe(true); // 지우자는 제안도 쓴 것이다
    expect(hasTypedDraft({ ...picked, body: "까닭" })).toBe(true);
  });

  it("carries what was typed over to a new selection", () => {
    const typed = { ...buildDraft(null, "suggestion", anchorOf("0.5%")), body: "새 저울", suggestion: "0.3%" };
    expect(buildDraft(typed, "suggestion", anchorOf("0.6%"))).toMatchObject({ body: "새 저울", suggestion: "0.3%", anchor: { quote: "0.6%" } });
    expect(buildDraft(typed, "comment", anchorOf("0.6%"))).toMatchObject({ kind: "comment", body: "새 저울" });
  });

  it("refills an untouched suggestion with the new selection", () => {
    const untouched = buildDraft(null, "suggestion", anchorOf("0.5%"));
    expect(buildDraft(untouched, "suggestion", anchorOf("0.6%")).suggestion).toBe("0.6%");
  });

  it("can be sent once there is something to say", () => {
    expect(canSubmitDraft("comment", "0.5%", "  ", "")).toBe(false);
    expect(canSubmitDraft("comment", "", "확인", "")).toBe(true);
    expect(canSubmitDraft("suggestion", "0.5%", "까닭만", "0.5% ")).toBe(false);
    expect(canSubmitDraft("suggestion", "온도\t시간", "", "온도 시간")).toBe(false); // 칸 구분만 빈칸이 된 것은 고침이 아니다
    expect(canSubmitDraft("suggestion", "0.5%", "", "0.3%")).toBe(true);
    expect(canSubmitDraft("suggestion", "0.5%", "", "")).toBe(true); // 지우자는 제안
  });
});

describe("rounds and due dates", () => {
  it("picks the draft or open round, never a closed one", () => {
    expect(pickActiveRound([makeRound({ id: 2, no: 2 }), makeRound({ id: 1, state: "closed" })])?.no).toBe(2);
    expect(pickActiveRound([makeRound({ state: "closed" })])).toBeNull();
  });

  it("counts days between KST dates whatever the hour", () => {
    expect(toKstDate(Date.parse("2026-12-22T15:30:00Z"))).toBe("2026-12-23"); // KST로는 자정이 지났다
    expect(countDaysLeft("2026-12-30", "2026-12-22")).toBe(8);
    expect(countDaysLeft("2026-12-22", "2026-12-22")).toBe(0);
    expect(countDaysLeft("2027-01-01", "2026-12-31")).toBe(1);
    expect(countDaysLeft("2026-12-20", "2026-12-22")).toBe(-2);
  });

  it("names the days left and shortens dates of this year", () => {
    expect(describeDaysLeft(0).key).toBe("review.due-today");
    expect(describeDaysLeft(1)).toEqual({ key: "review.days-left-1", args: { n: 1 } });
    expect(describeDaysLeft(8)).toEqual({ key: "review.days-left", args: { n: 8 } });
    expect(describeDaysLeft(-1).key).toBe("review.days-over-1");
    expect(describeDaysLeft(-3)).toEqual({ key: "review.days-over", args: { n: 3 } });
    expect(formatShortDate("2026-12-30", "2026-12-22")).toBe("12-30");
    expect(formatShortDate("2027-01-05", "2026-12-22")).toBe("2027-01-05");
  });
});

describe("in the screen's language", () => {
  it("names the department in that language, or in the one there is", () => {
    expect(displayDepartmentForLang(REVIEWER, "ko")).toBe("QC팀");
    expect(displayDepartmentForLang(REVIEWER, "en")).toBe("QC");
    expect(displayDepartmentForLang({ department: "", korean_dept: "생산팀" }, "en")).toBe("생산팀");
  });

  it("shows the time today and the date before that", () => {
    expect(formatThreadTime("2026-12-22T14:20:00+09:00", "ko", "2026-12-22")).toBe("14:20");
    expect(formatThreadTime("2026-12-21T15:20:00Z", "en", "2026-12-22")).toBe("00:20"); // KST로는 오늘
    expect(formatThreadTime("2026-12-21T14:20:00+09:00", "ko", "2026-12-22")).toBe("12-21");
    expect(formatThreadTime("2025-12-21T14:20:00+09:00", "ko", "2026-12-22")).toBe("2025-12-21");
  });

  it("links to the review page, to one language and to one comment", () => {
    expect(buildReviewHref(9, 5)).toBe("/documents/9/revisions/5/review");
    expect(buildReviewHref("9", 5, "ko")).toBe("/documents/9/revisions/5/review?lang=ko");
    expect(buildReviewHref(9, 5, "en", 31)).toBe("/documents/9/revisions/5/review?lang=en&thread=31");
  });

  it("opens the language asked for, then the screen's, then the first one there is", () => {
    expect(pickReviewLang(["en", "ko"], "ko", "en")).toBe("ko");
    expect(pickReviewLang(["en", "ko"], null, "ko")).toBe("ko");
    expect(pickReviewLang(["en"], "ko", "ko")).toBe("en");
    expect(pickReviewLang([], null, "ko")).toBeNull();
  });
});
