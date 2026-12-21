// editor-sync 단위 시험 — 서버가 단 표지를 저장 중 친 글 위로 옮기기(UTF-16), 친 글과 닿은 고침 버리기, 거래 꼴.
import { ChangeSet, EditorState, Text, Transaction, type ChangeSpec } from "@codemirror/state";
import { describe, expect, it } from "vitest";

import { buildServerEditSpec, mapServerEdits, serverEditAnnotation } from "./editor-sync";

function applyChanges(doc: string, changes: ChangeSpec[]): string {
  return ChangeSet.of(changes, doc.length).apply(Text.of(doc.split("\n"))).toString();
}

describe("mapServerEdits", () => {
  it("maps server markers after text typed while saving", () => {
    const sent = "가\n\n나\n";
    const typed = ChangeSet.of([{ from: 0, insert: "앞 " }], sent.length);
    const out = mapServerEdits([{ start: 1, end: 1, text: " {#b-aaaa}" }], sent.length, typed);
    expect(applyChanges("앞 " + sent, out)).toBe("앞 가 {#b-aaaa}\n\n나\n");
  });

  it("drops a server edit that the user's later typing touched", () => {
    const typed = ChangeSet.of([{ from: 1, insert: "!" }], 5);
    expect(mapServerEdits([{ start: 1, end: 1, text: " {#b-aaaa}" }], 5, typed)).toEqual([]);
  });

  it("maps through UTF-16 positions with emoji", () => {
    const sent = "😀 가\n"; // 😀는 UTF-16 두 칸 — "가" 끝은 4
    const typed = ChangeSet.of([{ from: 0, insert: "🙂" }], sent.length);
    const out = mapServerEdits([{ start: 4, end: 4, text: " {#b-aaaa}" }], sent.length, typed);
    expect(out).toEqual([{ from: 6, to: 6, insert: " {#b-aaaa}" }]);
    expect(applyChanges("🙂" + sent, out)).toBe("🙂😀 가 {#b-aaaa}\n");
  });

  it("keeps the edits as they are when nothing was typed", () => {
    const sent = "# 제목\n\n본문\n";
    const edits = [
      { start: 4, end: 4, text: " {#b-aaaa}" },
      { start: 8, end: 8, text: " {#b-bbbb}" },
    ];
    const out = mapServerEdits(edits, sent.length, ChangeSet.empty(sent.length));
    expect(applyChanges(sent, out)).toBe("# 제목 {#b-aaaa}\n\n본문 {#b-bbbb}\n");
  });

  it("moves a renewed id, keeps the order and drops only the touched insert", () => {
    const sent = "가 {#b-dupe}\n\n나 {#b-dupe}\n\n다\n";
    const renewAt = sent.lastIndexOf("b-dupe");
    const endOfLast = sent.length - 1;
    const typed = ChangeSet.of(
      [
        { from: 0, insert: "앞" },
        { from: endOfLast, insert: "!" },
      ],
      sent.length,
    );
    const out = mapServerEdits(
      [
        { start: renewAt, end: renewAt + 6, text: "b-cccc" },
        { start: endOfLast, end: endOfLast, text: " {#b-dddd}" },
      ],
      sent.length,
      typed,
    );
    expect(out).toEqual([{ from: renewAt + 1, to: renewAt + 7, insert: "b-cccc" }]);
    expect(applyChanges("앞가 {#b-dupe}\n\n나 {#b-dupe}\n\n다!\n", out)).toBe("앞가 {#b-dupe}\n\n나 {#b-cccc}\n\n다!\n");
  });

  it("moves a stray marker removal through text typed before it", () => {
    const sent = "가 {#b-aaaa} 나\n";
    const typed = ChangeSet.of([{ from: 0, insert: "앞 " }], sent.length);
    const out = mapServerEdits(
      [
        { start: 1, end: 11, text: "" },
        { start: 13, end: 13, text: " {#b-bbbb}" },
      ],
      sent.length,
      typed,
    );
    expect(applyChanges("앞 " + sent, out)).toBe("앞 가 나 {#b-bbbb}\n");
  });

  it("refuses typing that does not start from the sent text", () => {
    expect(() => mapServerEdits([], 5, ChangeSet.empty(4))).toThrow(RangeError);
  });
});

describe("buildServerEditSpec", () => {
  it("keeps the cursor before a marker added at the cursor and stays out of the undo history", () => {
    const state = EditorState.create({ doc: "가\n", selection: { anchor: 1 } });
    const tr = state.update(buildServerEditSpec([{ from: 1, to: 1, insert: " {#b-aaaa}" }]));
    expect(tr.newDoc.toString()).toBe("가 {#b-aaaa}\n");
    expect(tr.newSelection.main.head).toBe(1);
    expect(tr.annotation(serverEditAnnotation)).toBe(true);
    expect(tr.annotation(Transaction.addToHistory)).toBe(false);
  });
});
