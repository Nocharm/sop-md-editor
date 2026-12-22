// 켜져 있는 동안만 일정한 간격으로 처리기를 부르는 공용 훅 — 꺼지거나 화면이 내려가면 타이머를 거둔다. effect · 타이머는 여기에만 둔다.
"use client";

import { useEffect, useEffectEvent } from "react";

export function useIntervalWhile(isActive: boolean, delayMs: number, onTick: () => void): void {
  const tick = useEffectEvent(onTick);
  useEffect(() => {
    if (!isActive) return;
    const timer = setInterval(() => tick(), delayMs);
    return () => clearInterval(timer);
  }, [isActive, delayMs]);
}
