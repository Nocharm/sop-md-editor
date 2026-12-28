// 끝낸 것을 잠깐 보인 뒤 넘어가기(설계 §15 S37 "처리") — 화면이 내려가면 넘어가지 않는다. 타이머는 여기에만 둔다.
"use client";

import { useEffect, useRef } from "react";

export const HELD_STEP_MS = 250; // 확인된 것이 보이는 동안 — 늘리면 이어서 확인하는 사람이 기다린다

export interface HeldStep {
  hold: (step: () => void) => void; // 앞에 걸린 것은 버린다
  cancel: () => void;
}

export function useHeldStep(): HeldStep {
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  return {
    hold(step) {
      clearTimeout(timer.current);
      timer.current = setTimeout(step, HELD_STEP_MS);
    },
    cancel() {
      clearTimeout(timer.current);
    },
  };
}
