// 그리던 흐름도(kept-flow.ts)를 편집 화면 하나에서 — 열 때 한 번 읽어 막대로 알리고, 그리기 창이 남기고 지운다. 지금 로그인한 사람의 것만.
"use client";

import { useState } from "react";

import type { DocLang } from "./api-documents";
import { buildKeptFlowKey, dropFlow, keepFlow, readKeptFlows, type FlowOrigin, type KeptFlow } from "./kept-flow";
import { useLoginId } from "./signed-in-user";

/** 그리기 창이 그리던 것을 남기는 자리 */
export interface FlowKeeper {
  keep: (flow: KeptFlow) => boolean; // 남기지 못했으면 false
  drop: (origin: FlowOrigin) => void;
}

export interface KeptFlows extends FlowKeeper {
  offered: KeptFlow | null; // 지난번에 그리던 것 — 지금 그리는 것은 담지 않는다(고칠 때마다 편집 화면을 다시 그리지 않게)
  read: () => KeptFlow[]; // 지금 탭에 있는 것 모두 — 창을 열 때 고른다
}

/** 다른 판 · 언어로 바뀌면 부르는 쪽(SourceEditor)이 key로 새로 마운트한다 */
export function useKeptFlows(revisionId: number, lang: DocLang): KeptFlows {
  const key = buildKeptFlowKey(useLoginId(), revisionId, lang);
  const [flows, setFlows] = useState(() => readKeptFlows(key));
  return {
    offered: flows[0] ?? null,
    read: () => readKeptFlows(key),
    keep: (flow) => keepFlow(key, flow),
    drop(origin) {
      dropFlow(key, origin);
      setFlows(readKeptFlows(key));
    },
  };
}
