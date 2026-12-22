// 짝 보기 일의 시험 — 한 요청의 한도(2,000블록)를 넘으면 나눠 보내고, 한 조각이 거절돼도 나머지는 간다. 나머지는 화면 시험(pairs/drafts.test.tsx)이 본다.
import { act } from "react";
import { describe, expect, it } from "vitest";

import { installDomHarness, json, renderUi, settle, stubApi } from "@/test-utils/dom-harness";
import { makeAiState } from "@/test-utils/pair-fixtures";

import { usePairWork, type PairWork } from "./use-pair-work";

installDomHarness();

describe("usePairWork", () => {
  it("cuts what it confirms into requests of at most 2,000 blocks, one after the other", async () => {
    const sent: number[] = [];
    stubApi({
      "GET /api/revisions/5/pairs": () => json(200, { rows: [] }),
      "GET /api/ai/revisions/5": () => json(200, makeAiState()),
      "POST /api/revisions/5/sources/en/drafts": (init) => {
        const { blocks } = JSON.parse(String(init?.body)) as { blocks: unknown[] };
        sent.push(blocks.length);
        return sent.length === 1 ? json(500, {}) : json(200, { rows: [], changed: [], state: makeAiState() });
      },
    });
    let current: PairWork | null = null;
    function Host() {
      current = usePairWork(5);
      return null;
    }
    await renderUi(<Host />);
    const read = () => current as unknown as PairWork;
    const targets = Array.from({ length: 4001 }, (_, index) => ({ lang: "en" as const, block_id: `b-${index}`, hash: "h", partner_hash: null }));
    await act(async () => read().settle("confirm", targets));
    await settle();
    expect(sent).toEqual([2000, 2000, 1]);
    expect(read().settling.size).toBe(0);
    expect(read().settleFailure).toMatchObject({ action: "confirm", error: { status: 500 } });
  });
});
