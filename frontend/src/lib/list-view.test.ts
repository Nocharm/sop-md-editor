// 목록을 보던 모습 시험 — 다른 사람이 찾던 글과 읽은 답이 다음 사람에게 보이지 않는다.
import { afterEach, expect, it } from "vitest";

import { forgetKeptAnswers, keepAnswer, readKeptAnswer, takeTurn } from "./kept-answers";
import { FIRST_VIEW, forgetListView, keepListView, readListView } from "./list-view";

afterEach(() => {
  forgetListView();
  forgetKeptAnswers();
});

it("keeps what one person looked for to that person", () => {
  const view = { ...FIRST_VIEW, query: "balance" };
  keepListView("writer.one", view);
  keepAnswer("writer.one", "documents", [1], takeTurn());
  expect([readListView("writer.one"), readListView("writer.two")]).toEqual([view, FIRST_VIEW]);
  expect([readKeptAnswer("writer.one", "documents"), readKeptAnswer("writer.two", "documents")]).toEqual([[1], null]);
});

it("does not let a late answer cover a newer one", () => {
  const [slow, quick] = [takeTurn(), takeTurn()];
  keepAnswer("writer.one", "documents", ["new"], quick);
  keepAnswer("writer.one", "documents", ["old"], slow);
  expect(readKeptAnswer("writer.one", "documents")).toEqual(["new"]);
});
