// 떠 있는 판(메뉴 · 검사 판) 닫기 — 열린 동안 바깥 누름과 Escape를 듣고 까닭과 함께 onClose를 부른다. 포커스를 돌리는 것은 부르는 쪽(Menu · CheckPill)의 몫 — 포커스가 판 안에 있을 때만(`isFocusInside`).
"use client";

import { useEffect, useEffectEvent, type RefObject } from "react";

export type DismissReason = "outside" | "escape";

/** 포커스가 상자 안에 있는가 — Escape로 닫을 때 연 단추로 포커스를 돌릴지(밖, 예: 원문에서 친 Escape면 포커스를 빼앗지 않는다) */
export function isFocusInside(box: HTMLElement | null): boolean {
  return box !== null && box.contains(document.activeElement);
}

/** 항목이 판을 닫는 함수 — 포커스가 판 안(누른 항목)이거나 페이지 자체(Safari · Mac Firefox는 누른 단추에 포커스를 두지 않는다)였으면 연 단추로 돌린다. ref는 부를 때만 읽으니 렌더에서 children(close)로 넘겨도 된다 */
export function useRefocusingClose(boxRef: RefObject<HTMLElement | null>, triggerRef: RefObject<HTMLElement | null>, onClose: () => void): () => void {
  return () => {
    const focused = document.activeElement;
    const shouldRefocus = isFocusInside(boxRef.current) || focused === null || focused === document.body; // 닫기 전에 — 닫히면 판 안의 포커스가 사라진다
    onClose();
    if (shouldRefocus) triggerRef.current?.focus();
  };
}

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
      // 다른 부품이 먼저 쓴 Escape(CodeMirror가 자동 완성 · / 메뉴 · 찾기 판을 닫을 때 preventDefault만 한다)는 두고 그 부품의 것으로
      if (event.key === "Escape" && !event.defaultPrevented) handleClose("escape");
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
