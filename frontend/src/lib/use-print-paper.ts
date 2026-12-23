// 출력물 종이들이 놓인 굴림 칸 — 칸 폭 재기, 지금 보는 쪽과 그려 둘 쪽, 커서가 선 문단 따라가기, 배율을 바꿔도 보던 곳 지키기, 종이 하나를 캔버스에 그리고 놓기.
// 따라가는 법은 원본 Word 칸(use-original-frame)과 같다: 사람이 굴리거나 누른 뒤 잠깐은 쉬고, 커서가 그대로면 사람이 굴려 둔 곳을 지킨다.
"use client";

import { useCallback, useEffect, useEffectEvent, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";

import type { PaperBox } from "./print-match";
import { CSS_PER_POINT, findNearPages, findPageAt, layOutPages, pickScale, type PaperSize, type PrintZoom } from "./print-model";
import { releaseCanvas, type PrintDocument } from "./print-render";
import { computeReveal, type Box } from "./reveal-model";

export const HAND_PAUSE_MS = 1000; // 사람이 이 칸을 굴리거나 누른 뒤 이만큼은 커서를 따라가지 않는다 — use-original-frame과 같게

/** 칸의 폭을 읽는 함수 — 숨은 동안(폭 0)에는 마지막에 본 폭을 준다. 0을 주면 배율이 100 %로 튀어 보던 곳을 잃는다 */
function createRoomReader(): (scroller: HTMLElement | null) => number {
  let last = 0;
  return (scroller) => (last = scroller?.clientWidth || last);
}

/** 굴림 칸의 안쪽 폭 — 칸이 바뀌면 다시 준다 */
function useRoom(scroller: HTMLElement | null): number {
  const [readRoom] = useState(createRoomReader);
  const subscribe = useCallback(
    (notify: () => void) => {
      if (!scroller || typeof ResizeObserver === "undefined") return () => undefined; // jsdom
      const observer = new ResizeObserver(notify);
      observer.observe(scroller);
      return () => observer.disconnect();
    },
    [scroller],
  );
  return useSyncExternalStore(
    subscribe,
    () => readRoom(scroller),
    () => 0,
  );
}

/** 지금 보는 종이와 그려 둘 종이(첫 · 끝) — 굴리는 동안에도 그 수가 바뀔 때만 화면이 다시 그려진다 */
function useSeenPages(scroller: HTMLElement | null, layout: readonly Box[]): readonly [number, number, number] {
  const subscribe = useCallback(
    (notify: () => void) => {
      scroller?.addEventListener("scroll", notify, { passive: true });
      return () => scroller?.removeEventListener("scroll", notify);
    },
    [scroller],
  );
  const seen = useSyncExternalStore(
    subscribe,
    () => {
      const { scrollTop, clientHeight } = scroller ?? { scrollTop: 0, clientHeight: 0 };
      return [findPageAt(layout, scrollTop + clientHeight / 2), ...findNearPages(layout, scrollTop, clientHeight)].join(" ");
    },
    () => "0 0 0",
  );
  const [current, first, last] = seen.split(" ").map(Number);
  return [current, first, last];
}

// DOM을 바꾸는 일은 훅 밖의 함수로 — 훅 인자에서 온 값을 훅 안에서 고치면 React 컴파일러 규칙에 걸린다
/** 그 자리로 굴리고 실제로 선 자리를 돌려준다 — 끝에 닿으면 덜 굴린다 */
function scrollTo(scroller: HTMLElement, top: number): number {
  scroller.scrollTop = top;
  return scroller.scrollTop;
}

function measureMark(scroller: HTMLElement, layout: readonly Box[], scales: readonly number[], mark: PaperBox): number {
  const k = scales[mark.page] * CSS_PER_POINT;
  const pane = { top: scroller.scrollTop, left: 0, width: scroller.clientWidth, height: scroller.clientHeight };
  return computeReveal(pane, { top: layout[mark.page].top + mark.top * k, left: 0, width: mark.width * k, height: mark.height * k }, "center");
}

export interface PrintPaperOptions {
  scroller: HTMLElement | null;
  pages: readonly PaperSize[];
  zoom: PrintZoom;
  isActive: boolean; // 이 칸이 보인다
  marks: readonly PaperBox[]; // 커서가 선 문단의 자리 — 첫 상자로 굴린다
  markKey: string | null; // 자리가 바뀌었는지 — 같으면 사람이 굴려 둔 곳을 지킨다
}

export interface PrintPaper {
  scales: readonly number[];
  layout: readonly Box[]; // 종이마다 굴림 칸 안의 자리(px)
  current: number; // 지금 보는 종이
  near: readonly [number, number]; // 그려 둘 종이(첫 · 끝)
  holdStill: () => void; // 누른 글이 손 밑에서 움직이지 않게 — 이어서 오는 커서에는 표시만 옮긴다
  showPage: (page: number) => void;
  moveTo: (top: number) => void; // 화면이 이 칸을 굴릴 때(크게 대조) — 사람의 굴림과 갈라 두어 커서 따라가기가 쉬지 않는다
}

export function usePrintPaper({ scroller, pages, zoom, isActive, marks, markKey }: PrintPaperOptions): PrintPaper {
  const room = useRoom(scroller);
  const scales = useMemo(() => pages.map((page) => pickScale(zoom, page.width, room)), [pages, zoom, room]);
  const layout = useMemo(() => layOutPages(pages, scales), [pages, scales]);
  const [current, first, last] = useSeenPages(scroller, layout);
  const top = useRef(0); // 이 칸이 마지막으로 있던 자리 — 여기서 벗어난 굴림은 사람의 것이다
  const anchor = useRef({ page: 0, share: 0 }); // 칸 맨 위에 걸친 종이와 그 종이의 어디인지(높이의 몫) — 배율이 바뀌어도 여기로 돌아온다
  const handAt = useRef(-Infinity);
  const followed = useRef<string | null>(null);

  const keepAnchor = useEffectEvent(() => {
    if (!scroller) return;
    const page = findPageAt(layout, scroller.scrollTop);
    const box = layout[page];
    if (box) anchor.current = { page, share: (scroller.scrollTop - box.top) / box.height };
  });

  /** 사람이 굴렸으면 그 자리를 새로 적는다 — 굴림 사건은 다음 틀에야 와서, 따라가기 전에도 부른다 */
  const noticeHand = useEffectEvent(() => {
    if (!scroller || scroller.clientHeight === 0 || Math.abs(scroller.scrollTop - top.current) <= 1) return; // 숨은 동안의 되돌림 · 스스로 굴린 것의 메아리
    top.current = scroller.scrollTop;
    handAt.current = performance.now();
  });

  useEffect(() => {
    if (!scroller) return;
    const handleScroll = () => {
      noticeHand();
      keepAnchor();
    };
    scroller.addEventListener("scroll", handleScroll, { passive: true });
    return () => scroller.removeEventListener("scroll", handleScroll);
  }, [scroller]);

  // 배율이나 칸의 폭이 바뀌면 보던 곳이 밀려난다 — 새로 놓인 종이가 그려지기 전에 되돌린다
  useLayoutEffect(() => {
    const { page, share } = anchor.current;
    const box = layout[page];
    if (scroller && box && (page > 0 || share > 0)) top.current = scrollTo(scroller, box.top + share * box.height);
  }, [scroller, layout]);

  useEffect(() => {
    if (scroller && isActive) top.current = scrollTo(scroller, top.current); // 숨은 동안 브라우저가 처음으로 되돌렸을 수 있다
  }, [scroller, isActive]);

  const measure = useEffectEvent(() => (scroller && marks[0] ? measureMark(scroller, layout, scales, marks[0]) : 0));
  useEffect(() => {
    if (!scroller || !isActive || markKey === null) return;
    noticeHand();
    if (followed.current === markKey) return;
    followed.current = markKey;
    if (performance.now() - handAt.current < HAND_PAUSE_MS) return;
    top.current = scrollTo(scroller, scroller.scrollTop + measure());
  }, [scroller, isActive, markKey]);

  return {
    scales,
    layout,
    current,
    near: [first, last],
    holdStill: () => {
      handAt.current = performance.now();
    },
    showPage: (page) => {
      if (scroller && layout[page]) scrollTo(scroller, layout[page].top);
    },
    moveTo: (next) => {
      if (scroller) top.current = scrollTo(scroller, next);
    },
  };
}

function showCanvas(slot: HTMLElement, canvas: HTMLCanvasElement): void {
  canvas.style.width = "100%";
  canvas.style.height = "100%";
  const old = slot.querySelector("canvas");
  slot.replaceChildren(canvas);
  if (old) releaseCanvas(old); // 새것을 넣은 뒤에 — 배율을 바꾸는 동안 종이가 하얗게 비지 않게
}

function clearSlot(slot: HTMLElement): void {
  const canvas = slot.querySelector("canvas");
  slot.replaceChildren();
  if (canvas) releaseCanvas(canvas);
}

/** 종이 하나 — 보이는 곳 가까이 오면 그리고 멀어지면 놓는다. slot은 React가 건드리지 않는 빈 칸. 그리지 못했으면 true */
export function usePrintCanvas(slot: HTMLElement | null, print: PrintDocument, page: number, scale: number, isNear: boolean): boolean {
  const [failedAt, setFailedAt] = useState<number | null>(null); // 그리지 못한 배율 — 배율을 바꾸면 다시 해 본다

  useEffect(() => {
    if (!slot || !isNear) return;
    const leaving = new AbortController();
    print.drawPage(page, scale, leaving.signal).then(
      (canvas) => {
        if (leaving.signal.aborted) releaseCanvas(canvas);
        else showCanvas(slot, canvas);
      },
      () => {
        if (!leaving.signal.aborted) setFailedAt(scale);
      },
    );
    return () => leaving.abort();
  }, [slot, print, page, scale, isNear]);

  useEffect(() => {
    if (!slot || !isNear) return;
    return () => {
      clearSlot(slot);
      print.releasePage(page);
    };
  }, [slot, print, page, isNear]);

  return failedAt === scale;
}
