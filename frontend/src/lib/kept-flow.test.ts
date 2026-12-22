// 그리던 흐름도 남기기 시험 — 흐름도마다 하나, 표지(없으면 처음 글)로 다시 찾기, 원문에 없는 것, 그사이 바뀐 원문, 다른 사람이 로그인하면 지워지는 것.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { makeBox, makeGraph } from "@/test-utils/flow-fixtures";

import { buildKeptFlowKey, compareKept, dropFlow, findKeptFlow, findLooseFlow, forgetOthersFlows, hasKeptFlow, keepFlow, readKeptFlows, type KeptFlow } from "./kept-flow";

const KEY = buildKeptFlowKey("qa.member", 7, "ko");
const NEW = { id: null, markdown: null };
const make = (origin: KeptFlow["origin"], text = "상자"): KeptFlow => ({ origin, graph: makeGraph([makeBox("n1", { text })]) });

beforeEach(() => {
  window.sessionStorage.clear();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("kept flowcharts", () => {
  it("have one place per person, revision and language", () => {
    expect(KEY).toBe("smde.keptFlow.1.qa.member.7.ko");
  });

  it("keep the last drawing of each flowchart until it is dropped", () => {
    const [first, second, fresh] = [make({ id: "b-1", markdown: "가" }), make({ id: "b-2", markdown: "나" }), make(NEW)];
    for (const flow of [first, second, fresh]) expect(keepFlow(KEY, flow)).toBe(true);
    const later = make(first.origin, "더 그렸다");
    keepFlow(KEY, later);
    expect(readKeptFlows(KEY)).toEqual([second, fresh, later]);
    dropFlow(KEY, second.origin);
    dropFlow(KEY, { id: "b-1", markdown: "다른 때의 글" }); // 그 글에서 그린 것이 아니다
    expect(readKeptFlows(KEY)).toEqual([fresh, later]);
    dropFlow(KEY, NEW);
    dropFlow(KEY, later.origin);
    expect(Object.keys(window.sessionStorage)).toEqual([]);
  });

  it("say so when the tab cannot keep them, and forget what cannot be read", () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    window.sessionStorage.setItem(KEY, "{깨진 글");
    expect(readKeptFlows(KEY)).toEqual([]);
    expect(window.sessionStorage.getItem(KEY)).toBeNull();
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("full", "QuotaExceededError");
    });
    expect(keepFlow(KEY, make(NEW))).toBe(false);
  });

  it("count for the one who drew them, in whatever revision", () => {
    const other = buildKeptFlowKey("qa.member", 8, "en");
    keepFlow(other, make(NEW));
    expect([hasKeptFlow("qa.member"), hasKeptFlow("member")]).toEqual([true, false]);
    dropFlow(other, NEW);
    expect(hasKeptFlow("qa.member")).toBe(false);
  });

  it("stay for the same person and go when someone else signs in", () => {
    keepFlow(KEY, make(NEW));
    keepFlow(buildKeptFlowKey("member", 7, "ko"), make(NEW)); // 아이디 끝이 같은 다른 사람
    window.sessionStorage.setItem("smde.keptFlow.0.qa.member.7.ko", "옛 꼴");
    forgetOthersFlows("qa.member");
    expect(Object.keys(window.sessionStorage)).toEqual([KEY]);
  });
});

describe("finding what was being drawn", () => {
  const marked = make({ id: "b-1", markdown: "가" });
  const unmarked = make({ id: null, markdown: "나" }); // 저장되기 전에 그렸다
  const fresh = make(NEW);

  it("goes by the marker, or by the text it was drawn from while it had none", () => {
    const flows = [marked, unmarked, fresh];
    expect(findKeptFlow(flows, { id: "b-1", markdown: "그사이 바뀐 글" })).toBe(marked);
    expect(findKeptFlow(flows, { id: "b-9", markdown: "나" })).toBe(unmarked); // 그 뒤 표지가 달렸다
    expect(findKeptFlow(flows, { id: "b-9", markdown: "가" })).toBeNull();
    expect(findKeptFlow(flows, NEW)).toBe(fresh);
  });

  it("offers a new flowchart what is not in the source — the new one first, then one whose flowchart is gone", () => {
    const source = { ids: ["b-1", null], text: "앞\n나\n뒤" };
    expect(findLooseFlow([marked, unmarked, fresh], source)).toBe(fresh);
    expect(findLooseFlow([marked, unmarked], source)).toBeNull(); // 그 흐름도를 열면 된다
    expect(findLooseFlow([marked, unmarked], { ids: [null], text: "나" })).toBe(marked);
    expect(findLooseFlow([marked, unmarked], { ids: ["b-1"], text: "" })).toBe(unmarked);
  });

  it("tells a source that changed meanwhile, and a flowchart that is gone", () => {
    expect(compareKept(marked, { markdown: "가" })).toBe("same");
    expect(compareKept(marked, { markdown: "가!" })).toBe("changed");
    expect(compareKept(marked, null)).toBe("gone");
    expect(compareKept(fresh, null)).toBe("same");
  });
});
