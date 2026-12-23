// 흐름도를 글로 푸는 시험 — 상자와 화살표가 빠짐없이, 줄바꿈 · 빈 글 · 같은 글의 상자도 가려 읽힌다.
import { describe, expect, it } from "vitest";

import { makeArrow, makeBox, makeGraph, makeSampleGraph } from "@/test-utils/flow-fixtures";

import { describeFlowchart } from "./flow-outline";
import { interpolateMessage } from "./i18n";
import { MESSAGES } from "./i18n-messages";

const t = (key: string, args?: Record<string, string | number>) => interpolateMessage(MESSAGES.ko[key] ?? key, args);

describe("describeFlowchart", () => {
  it("lists the boxes with the arrows that leave them", () => {
    expect(describeFlowchart(makeSampleGraph(), t).split("\n")).toEqual([
      "1. 시작/끝: 시작",
      "   → 2. 기준에 맞나?",
      "2. 판단: 기준에 맞나?",
      "   → 3. 끝 (예)",
      "   → 4. 격리 (아니오)",
      "3. 시작/끝: 끝",
      "4. 처리: 격리",
    ]);
  });

  it("keeps line breaks visible and tells boxes without text, or with the same text, apart", () => {
    const graph = makeGraph([makeBox("a", { text: "칭량\n기록" }), makeBox("b", { text: "" }), makeBox("c", { text: "칭량\n기록" })], [makeArrow("a", "c", "다시\n한 번"), makeArrow("c", "b")]);
    expect(describeFlowchart(graph, t).split("\n")).toEqual(["1. 처리: 칭량 / 기록", "   → 3. 칭량 / 기록 (다시 / 한 번)", "2. 처리: (텍스트 없음)", "3. 처리: 칭량 / 기록", "   → 2. (텍스트 없음)"]);
  });
});
