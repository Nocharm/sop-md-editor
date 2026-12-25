// 튜토리얼 층(설계 §15 S36) — 연습 문서를 보는 동안 누를 곳을 밝히고 카드가 할 일을 말한다. 밝은 테는 누름을 막지 않아 화면은 여느 때처럼 움직인다. 창이 열리면 그 창 안에 그린다(밖은 inert).
"use client";

import { createPortal } from "react-dom";

import { useTutorial } from "@/lib/use-tutorial";

import { TutorialCard } from "./tutorial-card";

const RING_MARGIN = 5; // px — 밝힌 것과 테 사이

export function TutorialLayer() {
  const tutorial = useTutorial();
  if (!tutorial) return null;
  const { host, ring } = tutorial.spot;
  return createPortal(
    <>
      {ring ? (
        <div
          aria-hidden="true"
          data-testid="tutorial-ring"
          className="pointer-events-none fixed z-50 rounded-md shadow-[0_0_0_200vmax_color-mix(in_srgb,var(--scrim)_30%,transparent)] ring-[3px] ring-accent transition-[left,top,width,height] duration-200 motion-reduce:transition-none"
          style={{ left: ring.left - RING_MARGIN, top: ring.top - RING_MARGIN, width: ring.width + RING_MARGIN * 2, height: ring.height + RING_MARGIN * 2 }}
        />
      ) : null}
      <TutorialCard tutorial={tutorial} />
    </>,
    host,
  );
}
