// 원래 Word가 든 틀(iframe)과 이 화면을 잇는 훅 — 채우기 · 폭 맞추기 · 커서가 선 블록 따라가기 · 문단 누르기 · 링크 · 글쇠. 틀 안에서는 스크립트가 돌지 않으므로 듣는 것은 모두 이쪽이 단다.
// (막힌 틀이라도 부모가 단 리스너는 부모의 스크립트라 Chrome · Edge · Firefox에서 돈다. Safari는 부르지 않는다(WebKit 218086) — 그때는 따라가기만 되고 누르기가 안 된다)
"use client";

import { useEffect, useEffectEvent, useLayoutEffect, useRef } from "react";

import { drawMetafiles } from "./original-metafiles";
import { layOutTabs } from "./original-tabs";
import { findScroller, fitPages, labelOriginal, markTarget, openOriginal, placeMetafile, readPressed, type DrawnOriginal, type OriginalLabels, type OriginalTarget, type PressedPlace } from "./original-render";
import { computeReveal } from "./reveal-model";

const HAND_PAUSE_MS = 1000; // 사람이 이 칸을 굴리거나 누른 뒤 이만큼은 커서를 따라가지 않는다 — 짧으면 굴리는 손을 끌고 가고, 길면 따라오지 않는 것처럼 보인다

/** 링크는 이 화면이 새 탭으로 연다 — 틀에는 새 창을 열 권한을 주지 않았다 */
function openInNewTab(href: string): void {
  const link = document.createElement("a");
  link.href = href;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  document.body.append(link);
  link.click();
  link.remove();
}

/** 틀 안에 포커스가 있어도 저장(Ctrl+S) · 언어 바꾸기(Alt+L)가 듣게 — 틀의 글쇠는 앱의 창까지 올라오지 않는다 */
function forwardShortcut(event: KeyboardEvent, frame: Element): void {
  if (!(event.ctrlKey || event.metaKey || event.altKey)) return;
  const { key, code, ctrlKey, metaKey, altKey, shiftKey, repeat } = event;
  const copy = new KeyboardEvent("keydown", { key, code, ctrlKey, metaKey, altKey, shiftKey, repeat, bubbles: true, cancelable: true });
  if (!frame.dispatchEvent(copy)) event.preventDefault();
}

// DOM을 바꾸는 일은 훅 밖의 함수로 — 훅 인자에서 온 값을 훅 안에서 고치면 React 컴파일러 규칙에 걸린다
/** 그 자리로 굴리고 실제로 선 자리를 돌려준다 — 끝에 닿으면 덜 굴린다 */
function scrollTo(doc: Document, top: number): number {
  const scroller = findScroller(doc);
  scroller.scrollTop = top;
  return scroller.scrollTop;
}

/** 요소가 보일 만큼 더 굴릴 px — 이미 다 보이면 0이라 누른 문단이 손 밑에서 움직이지 않는다 */
function measureReveal(doc: Document, element: Element): number {
  const { clientWidth: width, clientHeight: height } = findScroller(doc);
  return computeReveal({ top: 0, left: 0, width, height }, element.getBoundingClientRect(), "center");
}

export interface OriginalFrameOptions {
  doc: Document | null; // 틀이 뜬 뒤의 문서
  original: DrawnOriginal;
  isActive: boolean; // 이 칸이 보인다
  labels: OriginalLabels;
  target: OriginalTarget | null; // 커서가 선 블록이 온 자리 — 들여온 뒤에 쓴 글이면 null
  onPress: (place: PressedPlace) => void;
}

/** 돌려주는 함수는 화면이 이 칸을 굴릴 때 부른다(크게 대조) — 사람의 굴림과 갈라 두어 커서 따라가기가 쉬지 않는다 */
export function useOriginalFrame({ doc, original, isActive, labels, target, onPress }: OriginalFrameOptions): (top: number) => void {
  const press = useEffectEvent(onPress);
  const top = useRef(0); // 이 칸이 마지막으로 있던 자리 — 여기서 벗어난 굴림은 사람의 것이다
  const handAt = useRef(-Infinity);
  const followed = useRef<string | null>(null);

  // 틀이 화면에서 빠지기 전에 그린 것을 도로 가져온다 — effect의 뒷정리는 빠진 뒤라 늦다
  useLayoutEffect(() => (doc ? openOriginal(doc, original) : undefined), [doc, original]);

  const { shape, picture, altered, redrawn } = labels;
  useEffect(() => {
    if (doc) labelOriginal(doc, { shape, picture, altered, redrawn });
  }, [doc, original, shape, picture, altered, redrawn]);

  const showMetafile = useEffectEvent((ticket: string, url: string) => {
    placeMetafile(original, ticket, url);
    if (doc) labelOriginal(doc, labels);
  });
  useEffect(() => {
    if (!doc || !isActive) return;
    const leaving = new AbortController(); // 보이지 않는 동안은 그리지 않는다 — 큰 그림 하나가 몇 초씩 CPU를 쓴다
    void drawMetafiles(original.metafiles, { signal: leaving.signal, onDrawn: (ticket, url) => showMetafile(ticket, url) });
    return () => leaving.abort();
  }, [doc, original, isActive]);

  useEffect(() => {
    const view = doc?.defaultView;
    if (!doc || !view) return;
    const handleResize = () => {
      layOutTabs(original.body); // 보이지 않던 동안 열려 아직 벌리지 못한 탭 — 한 번 한 것은 그대로 돌아온다
      fitPages(doc);
    };
    handleResize();
    view.addEventListener("resize", handleResize); // 숨었다 보일 때도 온다 — 틀의 크기가 0에서 바뀐다
    return () => view.removeEventListener("resize", handleResize);
  }, [doc, original]);

  /** 사람이 굴렸으면 그 자리를 새로 적는다 — 굴림 사건은 다음 틀에야 와서, 따라가기 전에도 부른다 */
  const noticeHand = useEffectEvent(() => {
    if (!doc) return;
    const { clientHeight, scrollTop } = findScroller(doc);
    if (clientHeight === 0 || Math.abs(scrollTop - top.current) <= 1) return; // 숨은 동안의 되돌림 · 스스로 굴린 것의 메아리
    top.current = scrollTop;
    handAt.current = performance.now();
  });

  useEffect(() => {
    const frame = doc?.defaultView?.frameElement;
    if (!doc || !frame) return;
    function handleClick(event: MouseEvent) {
      const element = event.target as Element | null; // 틀의 요소는 다른 창의 것이라 instanceof로 가르지 못한다
      if (!doc || typeof element?.closest !== "function") return;
      const link = element.closest("a[href]");
      if (link) {
        event.preventDefault();
        openInNewTab(link.getAttribute("href") ?? "");
        return;
      }
      if (doc.getSelection()?.isCollapsed === false) return; // 글을 골라 복사하는 중
      const place = readPressed(element);
      if (!place) return;
      handAt.current = performance.now(); // 누른 글이 손 밑에서 움직이지 않게 — 이어서 오는 커서에는 표시만 옮긴다
      press(place);
    }
    const handleScroll = () => noticeHand();
    const handleKeyDown = (event: KeyboardEvent) => forwardShortcut(event, frame);
    doc.addEventListener("click", handleClick);
    doc.addEventListener("scroll", handleScroll, { passive: true });
    doc.addEventListener("keydown", handleKeyDown);
    return () => {
      doc.removeEventListener("click", handleClick);
      doc.removeEventListener("scroll", handleScroll);
      doc.removeEventListener("keydown", handleKeyDown);
    };
  }, [doc]);

  useEffect(() => {
    if (doc && isActive) top.current = scrollTo(doc, top.current); // 숨은 동안 브라우저가 처음으로 되돌렸을 수 있다
  }, [doc, original, isActive]);

  const readTarget = useEffectEvent(() => target);
  const targetKey = target && `${target.paragraph}${target.isTable ? "-table" : ""}`;
  const note = target?.note ?? null;
  useEffect(() => {
    if (!doc || !isActive) return;
    noticeHand();
    const element = markTarget(doc, readTarget());
    if (!element || followed.current === targetKey) return; // 커서가 그대로면 사람이 굴려 둔 곳을 지킨다
    followed.current = targetKey;
    if (performance.now() - handAt.current < HAND_PAUSE_MS) return;
    top.current = scrollTo(doc, top.current + measureReveal(doc, element));
  }, [doc, original, isActive, targetKey, note]);

  return (next) => {
    if (doc) top.current = scrollTo(doc, next);
  };
}
