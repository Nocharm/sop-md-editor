// 탭으로 돌아왔을 때 — 다른 탭에 있던 사이 남이 단 의견 · 바뀐 차수를 다시 읽게 한다. 듣기는 여기에만 둔다.
"use client";

import { useEffect, useEffectEvent } from "react";

export function useOnVisible(onVisible: () => void): void {
  const handleVisible = useEffectEvent(onVisible);
  useEffect(() => {
    function handleChange() {
      if (document.visibilityState === "visible") handleVisible();
    }
    document.addEventListener("visibilitychange", handleChange);
    return () => document.removeEventListener("visibilitychange", handleChange);
  }, []);
}
