// 흐름도 API 시험 — 계약(docs/architecture/flowchart-api.md)의 길과 본문.
import { afterEach, describe, expect, it, vi } from "vitest";

import { makeSampleGraph } from "@/test-utils/flow-fixtures";

import { drawFlowchart, formatFlowchart, parseFlowchart } from "./api-flowchart";

function stubFetch(body: unknown) {
  const fetchMock = vi.fn<typeof fetch>(async () => new Response(JSON.stringify(body), { status: 200 }));
  vi.stubGlobal("fetch", fetchMock);
  return () => fetchMock.mock.calls.map(([path, init]) => [init?.method, String(path), JSON.parse(String(init?.body))]);
}

afterEach(() => vi.unstubAllGlobals());

describe("flowchart API", () => {
  const graph = makeSampleGraph();

  it("sends the lines of the block as they are to be read", async () => {
    const listCalls = stubFetch({ graph, drawing: null, issues: [] });
    expect((await parseFlowchart("   ```mermaid\n   x\n   ```")).graph).toEqual(graph);
    expect(listCalls()).toEqual([["POST", "/api/dialect/flowcharts/parse", { markdown: "   ```mermaid\n   x\n   ```" }]]);
  });

  it("sends the chart to be drawn, and with the block it came from to be written", async () => {
    const listCalls = stubFetch({ drawing: null, issues: [], markdown: "```mermaid" });
    await drawFlowchart(graph);
    expect(await formatFlowchart(graph, null)).toBe("```mermaid");
    await formatFlowchart(graph, "old");
    expect(listCalls()).toEqual([
      ["POST", "/api/dialect/flowcharts/draw", { graph }],
      ["POST", "/api/dialect/flowcharts/format", { graph, markdown: null }],
      ["POST", "/api/dialect/flowcharts/format", { graph, markdown: "old" }],
    ]);
  });
});
