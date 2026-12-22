// 표 · 흐름도 창 열기 — 커서(또는 두 번 누른 그림)를 품은 블록을 보인 미리보기(서버 판정)에서 찾아 지금 글의 줄로 넘기고, 블록 밖이면 새것으로 연다.
// 첫 미리보기가 오기 전에는 기다렸다가 판단한다 — 모르는 채 "밖"으로 보면 흐름도 안에 흐름도를, 표 안에 표를 넣는다.
// 흐름도는 서버가 읽은 것만 연다: 너무 크거나 읽지 못하면 까닭을 남기고, 여는 사이 그 글을 고쳤으면 열지 않는다(낡은 그림을 고치게 된다). 열린 동안 바뀐 글은 EditTracker가 따라간다.
"use client";

import type { EditorView } from "@codemirror/view";
import { useRef, useState } from "react";

import { parseFlowchart, type ParseFlowchartOut } from "./api-flowchart";
import type { BlockInfo, Issue } from "./api-preview";
import { findBlockRange, type BlockRange } from "./table-grid-model";
import type { EditTracker, UsePreviewResult } from "./use-preview";

/** 고칠 블록 — 범위는 연 때의 글 기준, tracker가 그 뒤 고침을 따라가 지금 글로 옮긴다 */
export interface BlockTarget extends BlockRange {
  markdown: string;
  tracker: EditTracker;
}

export interface FlowTarget extends BlockTarget {
  parsed: ParseFlowchartOut;
}

type BlockTool = "table" | "flow";

const BLOCK_KINDS: Readonly<Record<BlockTool, BlockInfo["kind"]>> = { table: "table", flow: "fence" };

export type OpenNote = { tool: BlockTool } & (
  | { kind: "waiting" } // 첫 미리보기를 기다린다
  | { kind: "no-preview"; error: unknown } // 그 미리보기를 받지 못했다
  | { kind: "opening" }
  | { kind: "changed" } // 여는 사이 그 글이 바뀌었거나, 누른 그림이 이제 글에 없다
  | { kind: "too-big"; issue: Issue }
  | { kind: "failed"; error: unknown }
);

interface BlockOpeningOptions {
  preview: Pick<UsePreviewResult, "readBlocks" | "findLinePos" | "trackEdits" | "waitForShown">;
  onOpenTable: (target: BlockTarget | null) => void; // null = 새 표
  onOpenFlowchart: (target: FlowTarget | null, view: EditorView) => void; // null = 새 흐름도
}

export interface BlockOpening {
  note: OpenNote | null;
  openTable: (view: EditorView) => void; // 커서가 표 안이면 그것을, 아니면 새 표를
  openFlowchart: (view: EditorView) => void; // 커서가 흐름도 안이면 그것을, 아니면 새 흐름도를
  openFlowchartAt: (view: EditorView, line: number) => void; // 보인 미리보기의 그 줄(0부터)에서 시작하는 흐름도
  cancel: () => void; // 여는 중인 것을 버리고 까닭도 지운다
}

/** 돌려준 함수는 낡은 렌더의 것이어도 된다(편집기 확장이 처음 것을 든다) — preview의 함수 · ref · 넘겨받은 처리기만 쓴다 */
export function useBlockOpening({ preview, onOpenTable, onOpenFlowchart }: BlockOpeningOptions): BlockOpening {
  const [note, setNote] = useState<OpenNote | null>(null);
  const turn = useRef(0); // 마지막으로 연 차례 — 늦게 온 앞 답이 다른 창 위에 뜨지 않게

  function cancel() {
    turn.current += 1;
    setNote(null);
  }

  function takeBlock(view: EditorView, tool: BlockTool, pos: number): BlockTarget | null {
    const range = findBlockRange(preview.readBlocks(), BLOCK_KINDS[tool], pos, preview.findLinePos, view.state.doc);
    const tracker = range && preview.trackEdits();
    return range && tracker && { ...range, markdown: view.state.sliceDoc(range.from, range.to), tracker };
  }

  /** 커서를 품은 블록을 넘긴다(밖이면 null) — 그사이 다른 것을 넣었거나 원문이 잠겼으면 부르지 않는다 */
  async function withCursorBlock(view: EditorView, tool: BlockTool, onFound: (block: BlockTarget | null) => void) {
    cancel();
    const mine = turn.current;
    if (preview.findLinePos(0) === null) {
      setNote({ tool, kind: "waiting" });
      try {
        const isShown = await preview.waitForShown();
        if (mine !== turn.current) return;
        setNote(null);
        if (!isShown || view.state.readOnly) return;
      } catch (error) {
        if (mine === turn.current) setNote({ tool, kind: "no-preview", error });
        return;
      }
    }
    onFound(takeBlock(view, tool, view.state.selection.main.head));
  }

  async function readFlowchart(view: EditorView, block: BlockTarget) {
    const { tracker } = block;
    const mine = turn.current;
    setNote({ tool: "flow", kind: "opening" });
    let refusal: OpenNote | null = null;
    try {
      const parsed = await parseFlowchart(block.markdown);
      const tooBig = parsed.issues.find(({ code }) => code === "flowchart_too_big");
      if (tooBig) refusal = { tool: "flow", kind: "too-big", issue: tooBig }; // 읽힌 그래프가 비었거나 모자라다 — 적용하면 원문을 잃는다(계약)
      else if (!tracker.mapRange(block.from, block.to)) refusal = { tool: "flow", kind: "changed" };
      else if (mine === turn.current && !view.state.readOnly) {
        setNote(null);
        onOpenFlowchart({ ...block, parsed }, view);
        return;
      }
    } catch (error) {
      refusal = { tool: "flow", kind: "failed", error };
    }
    tracker.stop();
    if (mine === turn.current) setNote(refusal);
  }

  return {
    note,
    cancel,
    openTable: (view) => void withCursorBlock(view, "table", onOpenTable),
    openFlowchart(view) {
      void withCursorBlock(view, "flow", (block) => {
        if (block) void readFlowchart(view, block);
        else onOpenFlowchart(null, view);
      });
    },
    openFlowchartAt(view, line) {
      cancel();
      const pos = preview.findLinePos(line);
      const block = pos === null ? null : takeBlock(view, "flow", pos);
      if (block) void readFlowchart(view, block);
      else setNote({ tool: "flow", kind: "changed" });
    },
  };
}
