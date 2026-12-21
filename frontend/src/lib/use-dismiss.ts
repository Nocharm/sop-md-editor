// 떠 있는 판(메뉴 · 검사 판) 닫기 — 열린 동안 바깥 누름과 Escape를 듣고 까닭과 함께 onClose를 부른다. 포커스를 돌리는 것은 부르는 쪽(Menu)의 몫.
"use client";

import { useEffect, useEffectEvent, type RefObject } from "react";

export type DismissReason = "outside" | "escape";

export function useDismiss(ref: RefObject<HTMLElement | null>, isOpen: boolean, onClose: (reason: DismissReason) => void): void {
  const handleClose = useEffectEvent(onClose);

  useEffect(() => {
    if (!isOpen) return;
    function handlePointerDown(event: Event) {
      const box = ref.current;
      if (box && event.target instanceof Node && box.contains(event.target)) return;
      handleClose("outside");
    }
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") handleClose("escape");
    }
    // 잡기 단계에서 — 바깥 요소가 사건을 멈춰도 판은 닫힌다
    document.addEventListener("pointerdown", handlePointerDown, true);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("pointerdown", handlePointerDown, true);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [isOpen, ref]);
}
