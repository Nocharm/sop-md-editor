// 원래 Word를 받아 그리는 훅 — 칸이 보일 때 처음 한 번만. 그린 것은 이 모듈이 하나 들고 있어, 언어를 바꾸거나 칸을 닫아 편집기가 새로 떠도 다시 받거나 그리지 않는다(200쪽이면 그리는 데 몇 초다).
"use client";

import { useEffect, useState } from "react";

import { fetchOriginalView } from "./api-original";
import { drawOriginal, type DrawnOriginal } from "./original-render";

interface KeptDrawing {
  original: DrawnOriginal;
  isPlain: boolean; // 그대로는 그리지 못해 덜 꾸민 사본을 그린 것
}

let kept: { importId: number; drawing: Promise<KeptDrawing> } | null = null; // 하나만 — 그린 문서는 수십 MB다. 다른 문서를 열면 놓는다

/** 그리다 멈추면 덜 꾸민 사본으로 한 번 더 — 수식 하나 때문에 문서 전체가 안 보이지 않게. 받지 못한 것은 다시 받아도 같으니 까닭을 그대로 낸다 */
async function drawOnceOrPlainly(importId: number): Promise<KeptDrawing> {
  const file = await fetchOriginalView(importId);
  try {
    return { original: await drawOriginal(file), isPlain: false };
  } catch {
    return { original: await drawOriginal(await fetchOriginalView(importId, { isPlain: true })), isPlain: true };
  }
}

function loadDrawing(importId: number): Promise<KeptDrawing> {
  if (kept?.importId === importId) return kept.drawing;
  const drawing = drawOnceOrPlainly(importId);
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
  isPlain: boolean; // 덜 꾸민 사본이다 — 화면이 그렇다고 말한다
  error: unknown; // 받지 못했거나 그리지 못한 까닭
}

interface SettledView extends OriginalView {
  importId: number;
}

/** isActive일 때 읽는다. 실패한 뒤에는 칸을 다시 열거나 retry를 부를 때 다시 한다 */
export function useOriginalView(importId: number, isActive: boolean): OriginalView & { retry: () => void } {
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
      (drawing) => {
        if (isCurrent) setSettled({ importId, ...drawing, error: null });
      },
      (error: unknown) => {
        if (isCurrent) setSettled({ importId, original: null, isPlain: false, error });
      },
    );
    return () => {
      isCurrent = false;
    };
  }, [importId, isActive, isSettled]);

  return { original: current?.original ?? null, isPlain: current?.isPlain ?? false, error: current?.error ?? null, retry: () => setSettled(null) };
}
