// 출력물(PDF)을 받아 여는 훅 — 칸이 보일 때 처음 한 번만. 연 것은 이 모듈이 하나 들고 있어, 언어를 바꿔 편집기가 새로 떠도 다시 받지 않는다(원본 Word 칸과 같다).
// 종이를 먼저 보이고, 문단의 자리는 뒤따라 온다: 종이의 글을 다 읽고 원본 Word의 글과 맞추는 데 몇 초가 걸린다. 자리를 못 구해도 종이는 그대로 본다.
"use client";

import { useEffect, useState } from "react";

import { fetchOriginalView, fetchPrint } from "./api-original";
import { readOriginalText } from "./original-text";
import { matchPrint, measureFit, type PaperPlaces, type WordParagraph } from "./print-match";
import type { PrintZoom } from "./print-model";
import { openPrint, type PrintDocument } from "./print-render";

/** 원본 Word의 문단과 종이의 자리 */
export interface PrintTrace {
  paragraphs: readonly WordParagraph[];
  places: PaperPlaces;
  fit: number; // 원본의 글 가운데 종이에서 찾은 몫 — 낮으면 다른 문서의 PDF다
}

interface KeptPrint {
  importId: number;
  opening: Promise<PrintDocument>;
  tracing: Promise<PrintTrace> | null; // 실패하면 비운다 — 다음에 열 때 자리만 다시 구한다
}

let kept: KeptPrint | null = null; // 하나만 — 일꾼과 PDF가 메모리를 쥔다. 다른 문서를 열거나 갈아 끼우면 놓는다

async function tracePrint(importId: number, opening: Promise<PrintDocument>): Promise<PrintTrace> {
  const print = await opening;
  const [pages, { paragraphs, margins }] = await Promise.all([print.readPages(), fetchOriginalView(importId).then(readOriginalText)]);
  const places = matchPrint(paragraphs, pages, margins);
  return { paragraphs, places, fit: measureFit(places, paragraphs) };
}

/** 든 것을 놓는다 — 출력물을 바꾸거나 지웠을 때(다음에 열면 새것을 받는다), 시험이 처음부터 다시 열 때 */
export function forgetPrint(): void {
  void kept?.opening.then(({ close }) => close()).catch(() => undefined); // 열리지 않은 것은 놓을 것이 없다 — 까닭은 기다리던 화면이 보였다
  kept = null;
}

function loadPrint(importId: number): { opening: Promise<PrintDocument>; tracing: Promise<PrintTrace> } {
  if (kept?.importId !== importId) {
    forgetPrint();
    const opened: KeptPrint = { importId, opening: fetchPrint(importId).then(openPrint), tracing: null };
    kept = opened;
    opened.opening.catch(() => {
      if (kept === opened) kept = null; // 다음에 열 때 다시 — 까닭은 기다리던 화면이 보인다
    });
  }
  const mine = kept as KeptPrint;
  const tracing = mine.tracing ?? tracePrint(importId, mine.opening);
  mine.tracing = tracing;
  tracing.catch(() => {
    if (mine.tracing === tracing) mine.tracing = null;
  });
  return { opening: mine.opening, tracing };
}

export interface PrintView {
  print: PrintDocument | null;
  error: unknown; // 받지 못했거나(ApiError) 열지 못한(UnreadablePrintError) 까닭
  trace: PrintTrace | null;
  traceError: unknown; // 종이는 보이지만 문단을 짚지 못하는 까닭
}

const NOTHING: PrintView = { print: null, error: null, trace: null, traceError: null };

/** isActive일 때 읽는다. 실패한 뒤에는 칸을 다시 열거나 retry를 부를 때 다시 한다 */
export function usePrintView(importId: number, isActive: boolean): PrintView & { retry: () => void } {
  const [view, setView] = useState<PrintView>(NOTHING);
  const [turn, setTurn] = useState(0);
  const [wasActive, setWasActive] = useState(isActive);
  if (wasActive !== isActive) {
    setWasActive(isActive);
    if (isActive) setView((before) => ({ ...before, error: null, traceError: null })); // 앞의 까닭을 걷고 다시 해 본다
  }

  useEffect(() => {
    if (!isActive) return;
    let isCurrent = true;
    const update = (next: Partial<PrintView>) => {
      if (isCurrent) setView((before) => ({ ...before, ...next }));
    };
    const { opening, tracing } = loadPrint(importId);
    opening.then(
      (print) => {
        update({ print });
        tracing.then(
          (trace) => update({ trace }),
          (traceError: unknown) => update({ traceError }),
        );
      },
      (error: unknown) => update({ error }),
    );
    return () => {
      isCurrent = false;
    };
  }, [importId, isActive, turn]);

  function retry() {
    setView(NOTHING);
    setTurn((count) => count + 1);
  }

  return { ...view, retry };
}

let lastZoom: PrintZoom = "fit"; // 이 탭에서 마지막으로 고른 배율 — 편집기가 새로 떠도 그대로

export function usePrintZoom(): [PrintZoom, (zoom: PrintZoom) => void] {
  const [zoom, setZoom] = useState(() => lastZoom);
  return [
    zoom,
    (next) => {
      lastZoom = next;
      setZoom(next);
    },
  ];
}
