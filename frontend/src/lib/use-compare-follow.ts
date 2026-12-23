// 크게 대조 — 나란히 선 원본(그린 Word · 출력물)과 미리보기가 서로의 굴림을 따라가고, 커서가 선 문단을 미리보기에도 표시한다. 원문 칸은 가려진 채 미리보기와 맞물려 돈다(use-scroll-sync).
"use client";

import { useEffect, useEffectEvent, useRef } from "react";

import { buildFollowAnchors, findFollowTop, type BesidePair, type PaneSpot } from "./follow-model";
import type { LineAnchor } from "./scroll-sync-model";

const ECHO_PX = 1; // 우리가 세운 자리에서 온 굴림 — 반올림 여유
const QUIET_MS = 500; // 문단을 누르거나 커서가 옮겨 간 뒤 이만큼은 서로 끌지 않는다 — 두 칸이 저마다 그 문단을 보이려고 구르는 중이고, 누른 글은 손 밑에 있어야 한다
const FRESH_MS = 500; // 잰 자리를 다시 쓰는 동안 — 배율 · 칸 폭 · 늦게 들어온 그림을 따로 듣지 않아도 굴리는 사이 맞춰진다

// DOM을 바꾸는 일은 훅 밖의 함수로 — 훅 인자에서 온 값을 훅 안에서 고치면 React 컴파일러 규칙에 걸린다
function readSpot(pane: Element): PaneSpot {
  const { scrollTop, clientHeight, scrollHeight } = pane;
  return { scrollTop, height: clientHeight, bottom: scrollHeight - clientHeight - scrollTop };
}

function moveTo(pane: Element, top: number): number {
  pane.scrollTop = top;
  return pane.scrollTop; // 끝에 닿으면 덜 굴린다
}

function listBlocks(preview: HTMLElement): HTMLElement[] {
  return Array.from(preview.querySelectorAll<HTMLElement>("[data-block-id]"));
}

function measurePairs(preview: HTMLElement, findTop: (blockId: string) => number | null): BesidePair[] {
  const start = preview.getBoundingClientRect().top - preview.scrollTop;
  return listBlocks(preview).flatMap((block) => {
    const original = findTop(block.dataset.blockId ?? "");
    return original === null ? [] : [{ original, preview: block.getBoundingClientRect().top - start }];
  });
}

export interface CompareFollowOptions {
  preview: HTMLElement | null; // 나란히 선 미리보기의 굴림 칸 — 크게 대조가 아니면 null
  scroller: Element | null; // 원본의 굴림 칸
  events: EventTarget | null; // 그 굴림이 알려지는 곳 — 틀(iframe)의 굴림은 문서로 온다
  moveOriginal: (top: number) => void; // 원본을 굴린다 — 그 칸이 사람의 굴림과 가른다
  findTop: (blockId: string) => number | null; // 그 블록이 온 문단의 원본 자리(굴림 칸 안 px)
  markKey: string | null; // 커서가 선 자리 — 바뀌면 잠시 끌지 않는다
}

/** 돌려주는 함수는 원본을 누른 때 부른다 — 이어서 오는 굴림이 누른 글을 옮기지 않게 */
export function useCompareFollow({ preview, scroller, events, moveOriginal, findTop, markKey }: CompareFollowOptions): () => void {
  const quietUntil = useRef(-Infinity);
  const placed = useRef({ original: Number.NaN, preview: Number.NaN }); // 우리가 세운 자리 — 없으면 NaN(어느 자리와도 같지 않다)
  const measured = useRef<{ at: number; anchors: LineAnchor[] }>({ at: -Infinity, anchors: [] });

  const readAnchors = useEffectEvent((beside: HTMLElement): LineAnchor[] => {
    const now = performance.now();
    if (now - measured.current.at > FRESH_MS) measured.current = { at: now, anchors: buildFollowAnchors(measurePairs(beside, findTop)) };
    return measured.current.anchors;
  });

  const followPreview = useEffectEvent((beside: HTMLElement, own: Element) => {
    if (Math.abs(beside.scrollTop - placed.current.preview) <= ECHO_PX || performance.now() < quietUntil.current) return;
    const top = findFollowTop(readAnchors(beside), "preview", readSpot(beside), own.clientHeight);
    if (top === null) return;
    moveOriginal(top);
    placed.current = { original: own.scrollTop, preview: Number.NaN };
  });

  const followOriginal = useEffectEvent((beside: HTMLElement, own: Element) => {
    if (Math.abs(own.scrollTop - placed.current.original) <= ECHO_PX || performance.now() < quietUntil.current) return;
    const top = findFollowTop(readAnchors(beside), "original", readSpot(own), beside.clientHeight);
    if (top !== null) placed.current = { original: Number.NaN, preview: moveTo(beside, top) };
  });

  useEffect(() => {
    quietUntil.current = performance.now() + QUIET_MS;
  }, [markKey]);

  useEffect(() => {
    if (!preview || !scroller || !events) return;
    const handlePreview = () => followPreview(preview, scroller);
    const handleOriginal = () => followOriginal(preview, scroller);
    preview.addEventListener("scroll", handlePreview, { passive: true });
    events.addEventListener("scroll", handleOriginal, { passive: true });
    return () => {
      preview.removeEventListener("scroll", handlePreview);
      events.removeEventListener("scroll", handleOriginal);
    };
  }, [preview, scroller, events]);

  return () => {
    quietUntil.current = performance.now() + QUIET_MS;
  };
}

function markBlock(preview: HTMLElement, blockId: string): () => void {
  const block = listBlocks(preview).find(({ dataset }) => dataset.blockId === blockId);
  if (block) block.dataset.compared = "";
  return () => {
    delete block?.dataset.compared;
  };
}

/** 나란히 선 미리보기에 커서가 선 문단을 — 미리보기는 통째로 넣은 HTML이라(html이 바뀌면 새로 짓는다) 속성만 얹는다. 꼴은 app/original.css */
export function useCompareMark(preview: HTMLElement | null, html: string, blockId: string | null): void {
  useEffect(() => (preview && blockId !== null ? markBlock(preview, blockId) : undefined), [preview, html, blockId]);
}
