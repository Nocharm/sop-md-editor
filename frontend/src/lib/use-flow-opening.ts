// 흐름도 창 열기 — 보인 미리보기의 흐름도 줄(서버 판정)을 지금 글로 옮겨 서버에 읽히고, 읽힌 것만 창에 넘긴다. 너무 크거나 읽지 못하면 열지 않고 까닭을 남긴다.
// 표 창과 같은 흐름이다 — 여는 동안과 창이 열린 동안 바뀐 글은 EditTracker가 따라간다. 여는 사이 그 흐름도를 고쳤으면 열지 않는다(낡은 그림을 고치게 된다).
"use client";

import type { EditorView } from "@codemirror/view";
import { useRef, useState } from "react";

import { parseFlowchart, type ParseFlowchartOut } from "./api-flowchart";
import type { Issue } from "./api-preview";
import { findBlockRange } from "./table-grid-model";
import type { EditTracker, UsePreviewResult } from "./use-preview";

/** 고칠 흐름도 — 범위는 연 때의 글 기준, tracker가 그 뒤 고침을 따라가 지금 글로 옮긴다 */
export interface FlowTarget {
  from: number;
  to: number;
  markdown: string;
  tracker: EditTracker;
  parsed: ParseFlowchartOut;
}

export type FlowOpenNote =
  | { kind: "opening" }
  | { kind: "changed" } // 여는 사이 그 글이 바뀌었거나, 누른 그림이 이제 글에 없다
  | { kind: "too-big"; issue: Issue }
  | { kind: "failed"; error: unknown };

interface FlowOpeningOptions {
  preview: Pick<UsePreviewResult, "readBlocks" | "findLinePos" | "trackEdits">;
  onOpen: (target: FlowTarget | null) => void; // null = 새 흐름도
}

export interface FlowOpening {
  note: FlowOpenNote | null;
  open: (view: EditorView) => void; // 커서가 흐름도 안이면 그것을, 아니면 새 흐름도를
  openLine: (view: EditorView, line: number) => void; // 보인 미리보기의 그 줄(0부터)에서 시작하는 흐름도
  cancel: () => void; // 여는 중인 것을 버리고 까닭도 지운다
}

/** 돌려준 함수는 낡은 렌더의 것이어도 된다(편집기 확장이 처음 것을 든다) — preview의 함수 · ref · onOpen만 쓴다 */
export function useFlowOpening({ preview, onOpen }: FlowOpeningOptions): FlowOpening {
  const [note, setNote] = useState<FlowOpenNote | null>(null);
  const turn = useRef(0); // 마지막으로 연 차례 — 늦게 온 앞 답이 다른 창 위에 뜨지 않게

  function cancel() {
    turn.current += 1;
    setNote(null);
  }

  function findRange(view: EditorView, pos: number) {
    return findBlockRange(preview.readBlocks(), "fence", pos, preview.findLinePos, view.state.doc);
  }

  async function openBlock(view: EditorView, range: { from: number; to: number }) {
    cancel();
    const mine = turn.current;
    const tracker = preview.trackEdits();
    if (!tracker) return;
    const markdown = view.state.sliceDoc(range.from, range.to);
    setNote({ kind: "opening" });
    let refusal: FlowOpenNote | null = null;
    try {
      const parsed = await parseFlowchart(markdown);
      const tooBig = parsed.issues.find(({ code }) => code === "flowchart_too_big");
      if (tooBig) refusal = { kind: "too-big", issue: tooBig }; // 읽힌 그래프가 비었거나 모자라다 — 적용하면 원문을 잃는다(계약)
      else if (!tracker.mapRange(range.from, range.to)) refusal = { kind: "changed" };
      else if (mine === turn.current && !view.state.readOnly) {
        setNote(null);
        onOpen({ ...range, markdown, tracker, parsed });
        return;
      }
    } catch (error) {
      refusal = { kind: "failed", error };
    }
    tracker.stop();
    if (mine === turn.current) setNote(refusal);
  }

  return {
    note,
    cancel,
    open(view) {
      const range = findRange(view, view.state.selection.main.head);
      if (range) {
        void openBlock(view, range);
        return;
      }
      cancel();
      onOpen(null);
    },
    openLine(view, line) {
      const pos = preview.findLinePos(line);
      const range = pos === null ? null : findRange(view, pos);
      if (range) void openBlock(view, range);
      else setNote({ kind: "changed" });
    },
  };
}
