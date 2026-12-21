// 창 한 벌 — 네이티브 <dialog>(showModal)라 Esc · 초점 가두기 · 열었던 곳으로 돌아가기를 브라우저가 한다(effect 없음).
"use client";

import type { ReactNode } from "react";

import { useT } from "@/lib/i18n";

import { Button } from "./button";

type ModalSize = "md" | "wide";

const SIZE_CLASS: Record<ModalSize, string> = {
  md: "max-w-md",
  wide: "max-w-5xl", // 표 격자 — 칸이 많아도 창 안에서 가로로 굴린다
};

interface ModalProps {
  title: string;
  onClose: () => void;
  testId: string;
  children: ReactNode;
  footer?: ReactNode;
  size?: ModalSize;
}

function openOnMount(element: HTMLDialogElement | null): void {
  // ref 콜백은 다시 그릴 때도 불리므로 이미 열렸으면 건드리지 않는다
  if (element && !element.open) element.showModal();
}

export function Modal({ title, onClose, testId, children, footer, size = "md" }: ModalProps) {
  const t = useT();
  return (
    <dialog
      ref={openOnMount}
      data-testid={testId}
      onCancel={(event) => {
        event.preventDefault(); // 닫기는 부모가 정한다(열림 상태는 부모가 든다)
        onClose();
      }}
      className={`m-auto w-full ${SIZE_CLASS[size]} rounded-md border border-line bg-surface p-0 text-ink shadow-xl backdrop:bg-scrim/45`}
    >
      <header className="flex items-center justify-between border-b border-line px-4 py-3">
        <h2 className="text-base font-semibold">{title}</h2>
        <Button variant="ghost" onClick={onClose} data-testid={`${testId}-close`}>
          {t("common.close")}
        </Button>
      </header>
      <div className="px-4 py-4">{children}</div>
      {footer ? <footer className="flex justify-end gap-2 border-t border-line px-4 py-3">{footer}</footer> : null}
    </dialog>
  );
}
