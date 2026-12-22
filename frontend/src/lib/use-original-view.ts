// 원래 Word를 받아 그리는 훅 — 칸이 보일 때 처음 한 번만. 그린 것은 이 모듈이 하나 들고 있어, 언어를 바꾸거나 칸을 닫아 편집기가 새로 떠도 다시 받거나 그리지 않는다(200쪽이면 그리는 데 몇 초다).
"use client";

import { useEffect, useState } from "react";

import { fetchOriginalView } from "./api-original";
import { drawOriginal, type DrawnOriginal } from "./original-render";

let kept: { importId: number; drawing: Promise<DrawnOriginal> } | null = null; // 하나만 — 그린 문서는 수십 MB다. 다른 문서를 열면 놓는다

function loadDrawing(importId: number): Promise<DrawnOriginal> {
  if (kept?.importId === importId) return kept.drawing;
  const drawing = fetchOriginalView(importId).then(drawOriginal);
  kept = { importId, drawing };
  drawing.catch(() => {
    if (kept?.drawing === drawing) kept = null; // 다음에 열 때 다시 — 까닭은 기다리던 화면이 보인다
  });
  return drawing;
}

/** 시험이 문서 하나를 다시 처음부터 열 때 */
export function forgetOriginal(): void {
  kept = null;
}

export interface OriginalView {
  original: DrawnOriginal | null;
  error: unknown; // 받지 못했거나 그리지 못한 까닭
}

interface SettledView extends OriginalView {
  importId: number;
}

/** isActive일 때 읽는다. 실패한 뒤에는 칸을 다시 열 때 다시 한다 */
export function useOriginalView(importId: number, isActive: boolean): OriginalView {
  const [settled, setSettled] = useState<SettledView | null>(null);
  const [wasActive, setWasActive] = useState(isActive);
  if (wasActive !== isActive) {
    setWasActive(isActive);
    if (isActive && settled !== null && settled.original === null) setSettled(null);
  }
  const current = settled?.importId === importId ? settled : null;
  const isSettled = current !== null;

  useEffect(() => {
    if (!isActive || isSettled) return;
    let isCurrent = true;
    loadDrawing(importId).then(
      (original) => {
        if (isCurrent) setSettled({ importId, original, error: null });
      },
      (error: unknown) => {
        if (isCurrent) setSettled({ importId, original: null, error });
      },
    );
    return () => {
      isCurrent = false;
    };
  }, [importId, isActive, isSettled]);

  return { original: current?.original ?? null, error: current?.error ?? null };
}
