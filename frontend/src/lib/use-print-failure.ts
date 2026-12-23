// Word와 함께 고른 출력물 PDF를 올리지 못한 까닭 — 올리기 창에서 들여오기 화면으로 넘어가며 한 번 말한다. Word는 읽었으니 들여오기는 그대로 이어진다. 이 탭의 메모리에만 둔다.
"use client";

import { useEffect, useState } from "react";

let last: { importId: number; error: unknown } | null = null;

export function keepPrintFailure(importId: number, error: unknown): void {
  last = { importId, error };
}

/** 그 들여오기의 화면이 보일 까닭 — 없으면 null. 떠났다 돌아오면 다시 말하지 않는다 */
export function usePrintFailure(importId: number): unknown {
  const [error] = useState<unknown>(() => (last?.importId === importId ? last.error : null));
  useEffect(
    () => () => {
      last = null;
    },
    [],
  );
  return error;
}
