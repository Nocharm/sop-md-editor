// 창 한 벌 — 네이티브 <dialog>(showModal)라 Esc · 초점 가두기 · 열었던 곳으로 돌아가기를 브라우저가 한다(effect 없음). 돌아가기는 창이 닫힐(close) 때만 일어나므로, 부모가 거두기 전에 ref 정리에서 닫는다.
"use client";

import type { ReactNode } from "react";

import { useT } from "@/lib/i18n";
import { leaveGhost } from "@/lib/motion";

import { Button } from "./button";

type ModalSize = "md" | "wide" | "full";

const SIZE_CLASS: Record<ModalSize, string> = {
  md: "max-w-md",
  wide: "max-w-5xl", // 표 격자 — 칸이 많아도 창 안에서 가로로 굴린다
  // 흐름도 그리기 — 화면을 거의 채우고, 내용이 남은 높이를 다 쓴다. flex는 열렸을 때만(닫힌 dialog의 display: none을 덮지 않게), 높이 한도는 브라우저 기본값을 푼다
  full: "h-[calc(100dvh-2rem)] max-h-none max-w-[min(100rem,calc(100vw-2rem))] flex-col open:flex",
};
const BODY_CLASS: Record<ModalSize, string> = { md: "px-4 py-4", wide: "px-4 py-4", full: "min-h-0 flex-1 px-4 py-3" };

interface ModalProps {
  title: string;
  onClose: () => void;
  testId: string;
  children: ReactNode;
  footer?: ReactNode;
  size?: ModalSize;
  actions?: ReactNode; // 머리 오른쪽 — 있으면 닫기 단추 대신(그 안에 닫는 단추를 둔다)
  isFlush?: boolean; // 몸통에 여백을 두지 않는다 — 칸을 나눠 끝까지 쓰는 창
}

function openOnMount(element: HTMLDialogElement | null): (() => void) | undefined {
  if (!element) return undefined;
  if (!element.open) element.showModal(); // 함수가 모듈에 하나라 다시 그릴 때는 불리지 않지만, 혹시 불려도 열린 창은 건드리지 않는다
  // React 19 ref 정리 — 창이 DOM에서 빠지기 전에 닫아야 브라우저가 열었던 단추로 포커스를 돌린다(열린 채 빠지면 body로 간다)
  return () => {
    if (element.open && element.dataset.size !== "full") leaveGhost(element, { hasBackdrop: true }); // 흐름도 창은 베끼기에 크다
    if (element.open) element.close();
  };
}

export function Modal({ title, onClose, testId, children, footer, size = "md", actions, isFlush = false }: ModalProps) {
  const t = useT();
  return (
    <dialog
      ref={openOnMount}
      data-testid={testId}
      data-size={size}
      onCancel={(event) => {
        if (event.target !== event.currentTarget) return; // React는 안쪽 창의 Esc와 파일 고르기를 그만둔 것(input의 cancel)도 여기로 올린다
        event.preventDefault(); // 닫기는 부모가 정한다(열림 상태는 부모가 든다)
        onClose();
      }}
      className={`enter-pop m-auto w-full ${SIZE_CLASS[size]} rounded-md border border-line bg-surface p-0 text-ink shadow-xl backdrop:bg-scrim/45`}
    >
      <header className="flex items-center justify-between gap-4 border-b border-line px-4 py-3">
        <h2 className="text-base font-semibold">{title}</h2>
        {actions ?? (
          <Button variant="ghost" onClick={onClose} data-testid={`${testId}-close`}>
            {t("common.close")}
          </Button>
        )}
      </header>
      <div className={isFlush ? "min-h-0 flex-1" : BODY_CLASS[size]}>{children}</div>
      {footer ? <footer className="flex justify-end gap-2 border-t border-line px-4 py-3">{footer}</footer> : null}
    </dialog>
  );
}
