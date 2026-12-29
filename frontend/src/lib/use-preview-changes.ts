// 미리보기가 바뀔 때마다 앞의 것과 견줘, 보고 있으면 바뀐 곳에 표시를 얹고 다른 칸(원본 · 의견)을 보고 있으면 몇 문단이 바뀌었는지 세어 둔다(설계 §15 S40). 돌아오면 그동안 바뀐 곳에 얹는다.
// 화면에 들어온 문단에만 얹는다 — 아래쪽의 바뀐 문단은 굴려서 볼 때 움직이고, 긴 문서도 보이는 만큼만 잰다.
"use client";

import { useEffect, useState, useSyncExternalStore } from "react";

import { listTextBlocks, readBlockText } from "./block-text";
import { CHANGE_LAYER, drawChange } from "./change-marks";
import { diffBlocks, type BlockChange, type BlockText } from "./preview-changes";

/** 보지 않는 동안 바뀐 것 */
export interface UnseenChanges {
  count: number; // 마지막으로 본 미리보기와 다른 문단 수 — 되돌리면 0
  latest: BlockChange | null; // 방금 바뀐 문단
  turn: number; // 바뀔 때마다 하나씩 — 작은 칸이 다시 머문다
}

const NOTHING: UnseenChanges = { count: 0, latest: null, turn: 0 };

function readBlocks(root: Element): { elements: HTMLElement[]; texts: BlockText[] } {
  const elements = listTextBlocks(root);
  const texts = elements.map((element): BlockText => {
    const text = readBlockText(element);
    let key = text;
    // 앱이 고쳐 쓰는 번호는 뺀다 — 조항 하나를 더하면 그 뒤를 가리키는 링크의 이름표가 모두 바뀐다
    for (const { textContent } of element.querySelectorAll("a[data-ref]")) key = key.replace(textContent, () => textContent.replace(/[\d.]+/g, "#"));
    for (const { dataset } of element.querySelectorAll<HTMLElement>("[data-asset-id]")) key += `\n${dataset.assetId}`; // 그림을 바꾼 것
    if (element.matches("figure")) key += `\n${element.querySelectorAll("svg *").length}`; // 화살표만 더한 것
    return { id: element.dataset.blockId ?? null, text, key };
  });
  return { elements, texts };
}

function createChangeTracker() {
  let seen: BlockText[] | null = null; // 마지막으로 본 미리보기
  let shown: BlockText[] = []; // 지금 그린 것
  let waiting = new Map<Element, BlockChange[]>(); // 아직 화면에 들어오지 않은 문단
  let watcher: IntersectionObserver | null = null;
  let unseen = NOTHING;
  const listeners = new Set<() => void>();

  function report(next: UnseenChanges): void {
    if (next.count === 0 && unseen.count === 0) return;
    unseen = next;
    for (const listener of listeners) listener();
  }

  function stopWatching(): void {
    watcher?.disconnect();
    watcher = null;
  }

  function draw(root: Element, layer: HTMLElement, elements: readonly HTMLElement[], changes: readonly BlockChange[]): void {
    stopWatching();
    waiting = new Map();
    const last = elements.at(-1);
    if (!last) return;
    for (const change of changes) {
      const element = elements[change.index] ?? last;
      waiting.set(element, [...(waiting.get(element) ?? []), change]);
    }
    const drawAll = (element: Element) => {
      for (const change of waiting.get(element) ?? []) drawChange(layer, element, change, change.index >= elements.length);
      waiting.delete(element);
    };
    if (typeof IntersectionObserver === "undefined") {
      for (const element of [...waiting.keys()]) drawAll(element); // jsdom
      return;
    }
    const own = new IntersectionObserver(
      (entries) => {
        for (const { isIntersecting, target } of entries) {
          if (!isIntersecting) continue;
          own.unobserve(target);
          drawAll(target);
        }
      },
      { root, rootMargin: "-8px 0px" }, // 가장자리에 걸친 것은 아직 보이지 않는다
    );
    watcher = own;
    for (const element of waiting.keys()) own.observe(element);
  }

  return {
    subscribe(listener: () => void) {
      listeners.add(listener);
      return () => void listeners.delete(listener);
    },
    read: () => unseen,
    dismiss: () => report({ ...unseen, latest: null }),
    stop: stopWatching,
    /** 그린 미리보기가 바뀌었거나 보고 있는지가 바뀌었다 */
    update(root: Element, isSeen: boolean): void {
      const { elements, texts } = readBlocks(root);
      const layer = root.querySelector<HTMLElement>(`.${CHANGE_LAYER}`);
      const before = shown;
      shown = texts;
      if (seen === null) {
        seen = texts; // 처음 연 글은 바뀐 것이 아니다
        return;
      }
      if (!isSeen) {
        stopWatching();
        layer?.replaceChildren();
        const last = diffBlocks(before, texts).at(-1);
        if (!last) return; // 칸만 바꿨거나 굵게 같은 꼴만 바뀌었다
        const changes = diffBlocks(seen, texts);
        const latest = changes.find(({ index, isRemoved }) => index === last.index && isRemoved === last.isRemoved) ?? null; // 글자마다가 아니라 본 뒤로 바뀐 것 모두
        report({ count: changes.length, latest, turn: unseen.turn + 1 });
        return;
      }
      const changes = diffBlocks(seen, texts);
      seen = texts;
      report({ ...unseen, count: 0, latest: null });
      if (!layer) return;
      if (changes.length > 0) {
        layer.replaceChildren(); // 글이 밀렸을 수 있다 — 앞의 표시는 옛 자리다
        draw(root, layer, elements, changes);
      } else if (waiting.size > 0 && before.length === texts.length) {
        draw(root, layer, elements, [...waiting.values()].flat()); // 저장이 표지를 달아 HTML만 다시 들어왔다 — 기다리던 문단은 새 요소에서 이어 기다린다
      }
    },
  };
}

/** root는 미리보기의 굴림 칸, html은 그린 글, isSeen은 미리보기가 눈에 보이는지. 처음 그린 미리보기는 견줄 것이 없어 아무 표시도 하지 않는다 */
export function usePreviewChanges(root: HTMLElement | null, html: string, isSeen: boolean): UnseenChanges & { dismiss: () => void } {
  const [tracker] = useState(createChangeTracker);
  const unseen = useSyncExternalStore(tracker.subscribe, tracker.read, tracker.read);
  useEffect(() => {
    if (root && html !== "") tracker.update(root, isSeen);
  }, [tracker, root, html, isSeen]);
  useEffect(() => tracker.stop, [tracker]);
  return { ...unseen, dismiss: tracker.dismiss };
}
