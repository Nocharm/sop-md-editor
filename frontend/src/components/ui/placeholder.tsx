// 읽는 동안의 자리 — 올 것과 같은 크기의 빈칸이라 답이 와도 화면이 밀리지 않는다(설계 §15 S37). 글은 눈에 보이지 않고 읽어 주기에만 있다.
"use client";

import type { ReactNode } from "react";

import { useT } from "@/lib/i18n";

export function Placeholder({ className }: { className: string }) {
  return <span aria-hidden="true" className={`placeholder block ${className}`} />;
}

interface WaitingProps {
  testId: string;
  className?: string;
  children: ReactNode;
}

export function Waiting({ testId, className = "", children }: WaitingProps) {
  const t = useT();
  return (
    <div data-testid={testId} role="status" className={className}>
      <span className="sr-only">{t("common.loading")}</span>
      {children}
    </div>
  );
}
