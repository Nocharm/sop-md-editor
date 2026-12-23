// 설정 화면의 절과 줄 — 절은 제목과 카드 하나, 줄은 그림 타일 · 이름 · 많아야 한 줄의 설명 · 고르는 것. 고르는 것의 이름은 저마다 aria-label로 말한다(이름 글과 이어져 있지 않다).
"use client";

import { useId, type ReactNode } from "react";

import { IconTile } from "@/components/ui/icon-tile";
import type { IconName } from "@/components/ui/icons";

interface SettingSectionProps {
  id: string; // 왼쪽 차례가 가리키는 곳이자 data-testid
  title: string;
  children: ReactNode;
}

export function SettingSection({ id, title, children }: SettingSectionProps) {
  const titleId = useId();
  return (
    <section id={id} data-testid={id} aria-labelledby={titleId} className="flex min-w-0 scroll-mt-6 flex-col gap-2">
      <h2 id={titleId} className="text-[15.5px] font-semibold tracking-tight">
        {title}
      </h2>
      <div className="rounded-md border border-line bg-surface">{children}</div>
    </section>
  );
}

interface SettingRowProps {
  icon: IconName;
  name: string;
  hint?: string;
  children: ReactNode;
}

export function SettingRow({ icon, name, hint, children }: SettingRowProps) {
  return (
    <div className="flex min-h-14 flex-wrap items-center gap-x-3 gap-y-2 border-t border-line px-4.5 py-3 first:border-t-0">
      <IconTile name={icon} />
      <div className="min-w-28 flex-1">
        <p className="text-[14.5px] font-semibold">{name}</p>
        {hint ? <p className="text-[12.5px] text-ink-3">{hint}</p> : null}
      </div>
      {children}
    </div>
  );
}
