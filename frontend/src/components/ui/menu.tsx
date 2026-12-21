// 떠 있는 메뉴 — 연 단추(trigger)와 판. 판은 role="dialog"(안에 select가 있어 menu 역할이 아니다), 바깥 누름 · Escape로 닫고 Escape면 연 단추로 포커스를 돌린다.
"use client";

import { useId, useRef, useState, type ReactNode, type RefObject } from "react";

import { isFocusInside, useDismiss } from "@/lib/use-dismiss";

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

export function Menu({ trigger, children, label, testId, align = "start", placement = "below", panelClassName = "" }: MenuProps) {
  const [isOpen, setIsOpen] = useState(false);
  const boxRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const panelId = useId();

  function close() {
    setIsOpen(false);
  }

  useDismiss(boxRef, isOpen, (reason) => {
    const shouldRefocus = reason === "escape" && isFocusInside(boxRef.current); // 닫기 전에 — 닫히면 판 안의 포커스가 사라진다
    setIsOpen(false);
    if (shouldRefocus) triggerRef.current?.focus();
  });

  return (
    <div ref={boxRef} className="relative inline-flex">
      {trigger({
        ref: triggerRef,
        "aria-expanded": isOpen,
        "aria-haspopup": "dialog",
        "aria-controls": isOpen ? panelId : undefined,
        onClick: () => setIsOpen((open) => !open),
      })}
      {isOpen ? (
        <div
          id={panelId}
          role="dialog"
          aria-label={label}
          data-testid={testId}
          className={`absolute z-40 min-w-48 rounded-md border border-line bg-surface p-1 text-sm text-ink shadow-lg ${PLACEMENT_CLASS[placement][align]} ${panelClassName}`}
        >
          {typeof children === "function" ? children(close) : children}
        </div>
      ) : null}
    </div>
  );
}
