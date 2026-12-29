// 새 미리보기의 바뀐 곳 — 고침 · 더함 · 지움이 어느 블록의 어느 글로 잡히는지, 바뀌지 않은 것(나눈 문단 · 밀린 번호)은 잡히지 않는지.
import { describe, expect, it } from "vitest";

import { clipPieces, diffBlocks, listSpots, type BlockText } from "./preview-changes";
import { diffWords } from "./review-model";

const block = (text: string, id: string | null = null, key = text): BlockText => ({ id, text, key });
const A = block("목적", "b-a");
const B = block("밸브를 천천히 연다.", "b-b");
const C = block("배출이 끝나면 닫는다.", "b-c");
const read = (before: BlockText[], after: BlockText[]) => diffBlocks(before, after).map(({ index, isRemoved, pieces }) => [index, isRemoved, pieces.filter(({ op }) => op !== "same").map(({ op, text }) => op + ":" + text).join(" ")]);

describe("diffBlocks", () => {
  it("finds the block that was edited, and nothing when nothing was", () => {
    expect(read([A, B, C], [A, B, C])).toEqual([]);
    expect(read([A, B, C], [A, block("밸브를 빨리 연다.", "b-b"), C])).toEqual([[1, false, "del:천천히 ins:빨리"]]);
  });

  it("finds new and removed blocks where they are", () => {
    expect(read([A, C], [A, block("새 문단"), C])).toEqual([[1, false, "ins:새 문단"]]);
    expect(read([A, B, C], [A, C])).toEqual([[1, true, "del:밸브를 천천히 연다."]]);
    expect(read([A, B], [A])).toEqual([[1, true, "del:밸브를 천천히 연다."]]);
  });

  it("keeps a block with its own mark when one is written before it", () => {
    expect(read([A, B, C], [A, block("먼저 잠근다."), block("밸브를 천천히 연다. 그리고", "b-b"), C])).toEqual([[1, false, "ins:먼저 잠근다."], [2, false, "ins: 그리고"]]);
  });

  it("does not call a split or joined paragraph a change", () => {
    expect(read([A, B, C], [A, block("밸브를"), block("천천히 연다.", "b-b"), C])).toEqual([]);
    expect(read([A, B, C], [A, block("밸브를 천천히 연다.배출이 끝나면 닫는다.", "b-c")])).toEqual([]);
  });

  it("looks past the numbers the app rewrites", () => {
    expect(read([A, block("5.1 참조", "b-r", " 참조")], [A, block("5.2 참조", "b-r", " 참조")])).toEqual([]);
  });

  it("still answers when the whole document was replaced", () => {
    const many = (mark: string) => Array.from({ length: 600 }, (_, i) => block(mark + i));
    expect(diffBlocks(many("가"), many("나"))).toHaveLength(600);
  });
});

describe("listSpots", () => {
  const spots = (before: string, after: string) => listSpots(diffWords(before, after)).map((spot) => (spot.kind === "ink" ? after.slice(spot.start, spot.end) : `-${spot.text}@${spot.at}`));

  it("marks the new words, without the spaces around them", () => {
    expect([spots("연다.", "연다. 닫는다."), spots("밸브를 연다", "밸브를 천천히 연다"), spots("천천히 연다", "빨리 연다")]).toEqual([["닫는다."], ["천천히"], ["빨리"]]);
  });

  it("marks where words or letters were only taken out", () => {
    expect([spots("밸브를 천천히 연다", "밸브를 연다"), spots("천천히 연다", "천천 연다"), spots("가나다라", "가라")]).toEqual([["-천천히 @4"], ["-히@2"], ["-나다@1"]]);
  });

  it("says nothing of spaces", () => {
    expect([spots("가 나", "가  나"), spots("가 나 ", "가 나")]).toEqual([[], []]);
  });
});

describe("clipPieces", () => {
  it("keeps only the text beside the change", () => {
    const [before, changed, after] = clipPieces([{ op: "same", text: "가".repeat(200) }, { op: "ins", text: "새 글" }, { op: "same", text: "나".repeat(200) }]);
    expect([before.text, changed.text, after.text]).toEqual(["…" + "가".repeat(48), "새 글", "나".repeat(48) + "…"]);
  });

  it("keeps only the changed line of a table", () => {
    const pieces = clipPieces(diffWords("항목\t기준\n압력\t0.5 bar\n온도\t25", "항목\t기준\n압력\t0.3 bar\n온도\t25"));
    expect(pieces.map(({ text }) => text).join("|")).toBe("…압력 · |0.5|0.3| bar…");
  });
});
