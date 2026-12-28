// 떠 있는 메뉴 — 연 단추(trigger)와 판. 판은 role="dialog"(안에 select가 있어 menu 역할이 아니다), 바깥 누름 · Escape · 포커스가 밖으로 나가면(Tab) 닫는다. 판 안에 포커스가 있던 채 닫으면 연 단추로 포커스를 돌린다.
"use client";

import { useId, useRef, useState, type FocusEvent, type ReactNode, type RefObject } from "react";

import { leaveGhost } from "@/lib/motion";
import { isFocusInside, useDismiss, useRefocusingClose } from "@/lib/use-dismiss";

export type MenuPlacement = "below" | "above" | "right";
export type MenuAlign = "start" | "end";

export interface MenuTriggerProps {
  ref: RefObject<HTMLButtonElement | null>;
  "aria-expanded": boolean;
  "aria-haspopup": "dialog";
  "aria-controls": string | undefined;
  onClick: () => void;
}

interface MenuProps {
  trigger: (props: MenuTriggerProps) => ReactNode;
  children: ReactNode | ((close: () => void) => ReactNode);
  label: string; // 판의 aria-label
  testId: string;
  align?: MenuAlign;
  placement?: MenuPlacement;
  panelClassName?: string;
}

const PLACEMENT_CLASS: Record<MenuPlacement, Record<MenuAlign, string>> = {
  below: { start: "top-full left-0 mt-1", end: "top-full right-0 mt-1" },
  above: { start: "bottom-full left-0 mb-1", end: "bottom-full right-0 mb-1" },
  right: { start: "left-full top-0 ml-2", end: "left-full bottom-0 ml-2" },
};

// 거둬질 때(ref 정리는 DOM에서 빠지기 전이다) 잔상을 남긴다 — 함수가 모듈에 하나라 다시 그릴 때는 불리지 않는다
function watchPanel(element: HTMLDivElement | null): (() => void) | undefined {
  return element ? () => leaveGhost(element) : undefined;
}

export function Menu({ trigger, children, label, testId, align = "start", placement = "below", panelClassName = "" }: MenuProps) {
  const [isOpen, setIsOpen] = useState(false);
  const boxRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const panelId = useId();

  // 항목이 닫을 때 포커스를 연 단추로 — 안 그러면 항목이 사라져 포커스가 body로 가고, 그 항목이 연 창을 닫은 뒤에도 거기 남는다
  const close = useRefocusingClose(boxRef, triggerRef, () => setIsOpen(false));

  // relatedTarget이 없으면(빈 곳 누름 · 창 밖) 바깥 누름이 맡는다 — 판 안 빈 곳을 눌러도 닫히지 않게
  function handleBlur(event: FocusEvent<HTMLDivElement>) {
    const next = event.relatedTarget;
    if (isOpen && next instanceof Node && !event.currentTarget.contains(next)) setIsOpen(false);
  }

  useDismiss(boxRef, isOpen, (reason) => {
    const shouldRefocus = reason === "escape" && isFocusInside(boxRef.current); // 닫기 전에 — 닫히면 판 안의 포커스가 사라진다
    setIsOpen(false);
    if (shouldRefocus) triggerRef.current?.focus();
  });

  return (
    <div ref={boxRef} className="relative inline-flex" onBlur={handleBlur}>
      {trigger({
        ref: triggerRef,
        "aria-expanded": isOpen,
        "aria-haspopup": "dialog",
        "aria-controls": isOpen ? panelId : undefined,
        onClick: () => setIsOpen((open) => !open),
      })}
      {isOpen ? (
        <div
          ref={watchPanel}
          id={panelId}
          role="dialog"
          aria-label={label}
          data-testid={testId}
          className={`enter-pop absolute z-40 min-w-48 rounded-md border border-line bg-surface p-1 text-sm text-ink shadow-lg ${PLACEMENT_CLASS[placement][align]} ${panelClassName}`}
        >
          {typeof children === "function" ? children(close) : children}
        </div>
      ) : null}
    </div>
  );
}
