// 문서 번호 곁의 알림 상자 — EQUIS에 있음 · 없음, 이 앱에 이미 있는 번호. 새 문서 화면과 Word 미리보기가 함께 쓴다(설계 S20 · S21).
"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { buttonClass } from "@/components/ui/button";
import { Icon, type IconName } from "@/components/ui/icons";
import { StatusChip } from "@/components/ui/status-chip";
import { Tag } from "@/components/ui/tag";
import type { DocumentRow } from "@/lib/api-documents";
import { useT } from "@/lib/i18n";

const BOX_CLASS = {
  ok: "border-status-published-line bg-status-published-bg/35",
  warn: "border-status-draft-line bg-status-draft-bg/50",
  bad: "border-danger-line bg-danger-bg/35",
} as const;

export function NumberBox({ tone, testId, children }: { tone: keyof typeof BOX_CLASS; testId: string; children: ReactNode }) {
  return (
    <div data-testid={testId} role="status" className={`flex w-full flex-col gap-1.5 rounded-md border px-3 py-2.5 text-sm ${BOX_CLASS[tone]}`}>
      {children}
    </div>
  );
}

export function NumberNote({ icon, children }: { icon: IconName; children: ReactNode }) {
  return (
    <p className="flex items-start gap-1.5 text-xs text-ink-2">
      <Icon name={icon} className="mt-0.5 size-3 text-ink-3" />
      <span>{children}</span>
    </p>
  );
}

/** 이 번호를 이미 쓰는 문서와 그리로 가는 길 — note는 그 화면에서 할 수 있는 다른 일 */
export function NumberTaken({ owner, note }: { owner: DocumentRow; note?: string }) {
  const t = useT();
  const people = [...new Set(owner.revision.authors.map((author) => author.name || author.login_id))].join(", ");
  return (
    <NumberBox tone="bad" testId="number-taken">
      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-2">
        <Tag tone="bad" icon="close">
          {t("number.taken")}
        </Tag>
        <b className="min-w-0 font-semibold [overflow-wrap:anywhere]">{owner.title}</b>
        <StatusChip state={owner.revision.state} />
        <Link href={`/documents/${owner.id}`} data-testid="number-taken-open" className={`${buttonClass("secondary", "sm")} ml-auto`}>
          {t("number.taken.open")}
        </Link>
      </div>
      <NumberNote icon="person">
        {people ? `${people} · ` : ""}
        {t("number.taken.note")}
        {note ? ` ${note}` : ""}
      </NumberNote>
    </NumberBox>
  );
}
