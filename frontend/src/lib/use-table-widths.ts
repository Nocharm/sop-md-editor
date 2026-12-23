// 미리보기에서 정한 표의 폭을 원문에 적기(설계 S28) — 서버가 고쳐 쓴 구분 줄 하나만 갈아 끼운다. 표의 나머지 줄은 건드리지 않아 목록 · 인용 · 상자 안의 표에도 된다.
// 그 줄이 그사이 바뀌었으면 아무것도 하지 않는다. 잇달아 옮기면 앞의 것이 들어간 뒤에 다음 것을 보낸다 — 함께 보내면 늦은 답이 앞의 글을 본 것이라 버려진다.
"use client";

import type { ChangeSpec } from "@codemirror/state";
import { useRef, useState } from "react";

import { writeDelimiter, type TableWidths } from "./api-preview";
import type { LineNow, UsePreviewResult } from "./use-preview";

const TABLE_WIDTHS_EVENT = "table.width"; // input이 아니라 줄 끝 표지 옮기기(cm-markers)가 건드리지 않고, 타자와 한 되돌리기로 묶이지 않는다

interface TableWidthsOptions {
  preview: Pick<UsePreviewResult, "readLine" | "trackEdits">;
  applyEdits: (changes: ChangeSpec[], userEvent: string) => boolean; // 쓸 수 없으면 거짓
}

export interface TableWidthsWriter {
  failure: unknown; // 마지막 것을 적지 못한 까닭 — 다음 것을 적기 시작하면 null
  /** 이 표의 폭(null이면 자동)을 적는다 — 원문이 바뀌었으면 참이고 곧 새 미리보기가 온다. table은 보인 미리보기의 것 */
  write: (table: TableWidths, shares: readonly number[] | null) => Promise<boolean>;
}

export function useTableWidths({ preview, applyEdits }: TableWidthsOptions): TableWidthsWriter {
  const [failure, setFailure] = useState<unknown>(null);
  const lastTurn = useRef<Promise<unknown>>(Promise.resolve());
  const ownLines = useRef(new Set<string>()); // 여기서 적은 구분 줄 — 새 미리보기가 오기 전에 또 옮기면 그 줄은 보인 글과 다르지만 사람이 고친 것은 아니다

  function isKept({ text, sentText }: LineNow): boolean {
    return text === sentText || ownLines.current.has(text);
  }

  async function write(table: TableWidths, shares: readonly number[] | null): Promise<boolean> {
    const shown = preview.readLine(table.line);
    const tracker = shown && isKept(shown) ? preview.trackEdits() : null;
    if (!shown || !tracker) return false;

    async function rewriteLine(follow: (line: number) => LineNow, line: number): Promise<boolean> {
      const before = follow(line);
      if (!isKept(before)) return false;
      const insert = await writeDelimiter(before.text, shares);
      const { from, to, text } = follow(line);
      if (text !== before.text || insert === text || !applyEdits([{ from, to, insert }], TABLE_WIDTHS_EVENT)) return false;
      ownLines.current.add(insert);
      return true;
    }

    setFailure(null);
    const turn = lastTurn.current.then(() => rewriteLine(tracker.readLine, shown.line));
    lastTurn.current = turn.catch(() => undefined);
    try {
      return await turn;
    } catch (error) {
      setFailure(error);
      return false;
    } finally {
      tracker.stop();
    }
  }

  return { failure, write };
}
