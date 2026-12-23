// 그림 칸을 받지 못한 그리기 창 시험 — 배포 뒤 옛 조각이 사라져도 화면이 깨지지 않고, 오른쪽 칸만으로 고쳐 적용할 수 있다.
import { describe, expect, it, vi } from "vitest";

import { MESSAGES } from "@/lib/i18n-messages";
import { NO_PLACES } from "@/lib/link-model";
import { changeValue, clickTestId, hasTestId, installDomHarness, json, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";
import { drawGraph, makeSampleGraph } from "@/test-utils/flow-fixtures";
import { readBody } from "@/test-utils/review-page";

import { FlowDialog } from "./flow-dialog";

vi.mock("./flow-canvas", () => {
  throw new Error("the chunk is gone");
});

installDomHarness();

describe("FlowDialog — the drawing area cannot be loaded", () => {
  it("says so in its place and still edits and applies from the right side", async () => {
    const warned = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const graph = makeSampleGraph();
    const fetchMock = stubApi({
      "POST /api/dialect/flowcharts/draw": (init) => json(200, { drawing: drawGraph(JSON.parse(String(init?.body)).graph), issues: [] }),
      "POST /api/dialect/flowcharts/format": () => json(200, { markdown: "written" }),
    });
    const onApply = vi.fn(() => true);
    await renderUi(
      <FlowDialog
        lang="ko"
        source={{ id: null, markdown: "old", parsed: { graph, drawing: drawGraph(graph), issues: [] } }}
        kept={null}
        keeper={{ keep: () => true, drop: () => undefined }}
        places={NO_PLACES}
        onListPlaces={() => undefined}
        onSignIn={null}
        onApply={onApply}
        onClose={() => undefined}
      />,
    );
    await vi.waitFor(() => expect(hasTestId("flow-canvas-missing")).toBe(true));
    await settle();
    expect(readTestId("flow-canvas-missing")).toBe(MESSAGES.en["flow.canvas-missing"]);
    expect(warned).toHaveBeenCalledTimes(1);

    await clickTestId("flow-box-list-n4");
    await changeValue("flow-box-text", "격리한다");
    await clickTestId("flow-apply");
    expect(readBody(fetchMock, "POST /api/dialect/flowcharts/format")).toMatchObject({ graph: { boxes: [{}, {}, {}, { id: "n4", text: "격리한다" }] } });
    expect(onApply).toHaveBeenCalledWith("written");
  });
});
