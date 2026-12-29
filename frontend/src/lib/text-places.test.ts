// 미리보기 글자 ↔ 원문 글자 — 표시(** · 링크 · 줄 머리 · 표지) 곁에서 어느 글자로 가는지.
import { Text } from "@codemirror/state";
import { describe, expect, it } from "vitest";

import type { TextPlace } from "./api-preview";
import { findSourcePos, findTextSpot, findWordAt } from "./text-places";

const LINES = ["# 배출 {#b-aaaa}", "", "**배출 밸브**를 연다&amp;닫는다 {#b-bbbb}", ""]; // 둘째 문단은 17에서 시작한다
const DOC = Text.of(LINES);
const PLACES: TextPlace[] = [
  { line: 0, length: 2, spans: [[0, 2, 2, 4]] },
  { line: 2, length: 13, spans: [[0, 5, 19, 24], [5, 4, 26, 30], [9, 1, 30, 35], [10, 3, 35, 38]] },
];
const at = (line: number, offset: number, length = PLACES.find((place) => place.line === line)?.length ?? 0) => findSourcePos(PLACES, { line, offset, length });
const spot = (pos: number) => {
  const found = findTextSpot(PLACES, DOC, pos);
  return found && [found.line, found.offset];
};

describe("findSourcePos", () => {
  it("goes to the pressed character, before the marks that follow it", () => {
    expect([at(2, 0), at(2, 3), at(2, 5), at(2, 6)]).toEqual([19, 22, 24, 27]);
  });

  it("goes to an end of what is drawn as another character", () => {
    expect([at(2, 9), at(2, 10), at(2, 13)]).toEqual([30, 35, 38]);
  });

  it("knows nothing of a block the server left out or that is drawn with another text", () => {
    expect([at(5, 0), at(2, 3, 14)]).toEqual([null, null]);
  });
});

describe("findTextSpot", () => {
  it("finds the drawn character, or the nearest one where the source shows none", () => {
    expect([spot(22), spot(25), spot(27)]).toEqual([[2, 3], [2, 5], [2, 6]]);
    expect([spot(0), spot(17), spot(DOC.line(3).to)]).toEqual([[0, 0], [2, 0], [2, 13]]);
  });

  it("finds nothing on a line without text", () => {
    expect([spot(DOC.line(2).from), spot(DOC.length)]).toEqual([null, null]);
  });
});

describe("findWordAt", () => {
  it("takes the word the place touches, without its punctuation", () => {
    const text = "밸브를 연다. (끝)";
    expect([0, 3, 5, 7, 8].map((offset) => findWordAt(text, offset))).toEqual([{ start: 0, end: 3 }, { start: 0, end: 3 }, { start: 4, end: 6 }, null, null]);
  });

  it("keeps numbers and equipment tags whole", () => {
    expect([findWordAt("P-101을 멈춘다", 3), findWordAt("0.5 bar", 3), findWordAt("연다.닫는다", 1)]).toEqual([{ start: 0, end: 6 }, { start: 0, end: 3 }, { start: 0, end: 2 }]);
  });
});
