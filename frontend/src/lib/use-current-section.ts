// 긴 화면의 차례에서 지금 보는 절 — 굴리면 따라가고, 누른 절은 사람이 다시 굴릴 때까지 그대로 둔다(끝의 절과 옆 칸의 절은 굴려도 맨 위에 서지 못한다). 굴림 듣기는 여기에만 둔다.
"use client";

import { useEffect, useEffectEvent, useRef, useState } from "react";

const LOOK_LINE_PX = 160; // 창 위에서 이만큼 — 이 줄을 지난 마지막 절이 지금 것이다
const JUMP_MS = 400; // 누른 뒤 이 안에 온 굴림은 브라우저가 그 절로 가는 것이다
const END_SLACK_PX = 1; // 끝까지 굴렸는지 볼 때 반올림 여유

export interface SectionPlace {
  id: string;
  top: number; // 창 위에서 px
  left: number;
}

/** 첫 절과 같은 칸에 있는 것만 본다 — 옆 칸의 절은 굴려도 지나가지 않는다 */
export function findCurrentSection(places: readonly SectionPlace[], isAtEnd: boolean): string | null {
  const column = places.filter(({ left }) => Math.abs(left - places[0].left) < 1);
  const passed = isAtEnd ? column : column.filter(({ top }) => top <= LOOK_LINE_PX);
  return (passed.at(-1) ?? column[0])?.id ?? null;
}

function measureSections(ids: readonly string[]): SectionPlace[] {
  return ids.flatMap((id) => {
    const element = document.getElementById(id);
    if (!element) return [];
    const { top, left } = element.getBoundingClientRect();
    return [{ id, top, left }];
  });
}

/** ids는 화면의 차례대로. 둘째 값은 차례에서 누른 것을 알린다 */
export function useCurrentSection(ids: readonly string[]): [string, (id: string) => void] {
  const [current, setCurrent] = useState(ids[0]);
  const jumpedAt = useRef(-Infinity);

  const follow = useEffectEvent(() => {
    if (performance.now() - jumpedAt.current < JUMP_MS) return;
    const { scrollY, innerHeight } = window;
    const isAtEnd = scrollY > 0 && scrollY + innerHeight >= document.documentElement.scrollHeight - END_SLACK_PX;
    const found = findCurrentSection(measureSections(ids), isAtEnd);
    if (found !== null) setCurrent(found);
  });

  useEffect(() => {
    const handleScroll = () => follow();
    window.addEventListener("scroll", handleScroll, { passive: true });
    return () => window.removeEventListener("scroll", handleScroll);
  }, []);

  return [
    current,
    (id) => {
      jumpedAt.current = performance.now();
      setCurrent(id);
    },
  ];
}
