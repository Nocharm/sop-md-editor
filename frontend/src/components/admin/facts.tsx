// 관리 칸들이 나눠 쓰는 조각 — 맨 위의 사실 카드(그림 · 이름 · 값, 설계 S33)와, 칩으로 다 말하지 못하는 까닭을 온전한 문장으로 적는 알림 줄.
"use client";

import type { ReactNode } from "react";

import { IconTile, type TileTone } from "@/components/ui/icon-tile";
import { Icon, type IconName } from "@/components/ui/icons";
import { Tag } from "@/components/ui/tag";
import { describeListTime, describeNextTime, formatDateTime } from "@/lib/documents-model";
import { useT } from "@/lib/i18n";
import { useKstToday } from "@/lib/use-kst-today";

export function FactGrid({ children }: { children: ReactNode }) {
  return <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">{children}</div>;
}

interface FactCardProps {
  icon: IconName;
  tone?: TileTone;
  label: string;
  className?: string;
  children: ReactNode; // 값 — 칩 · 수 · 막대
}

export function FactCard({ icon, tone, label, className = "", children }: FactCardProps) {
  return (
    <section className={`flex min-w-0 items-center gap-3 rounded-md border border-line bg-surface px-3.5 py-2.5 ${className}`}>
      <IconTile name={icon} tone={tone} />
      <div className="min-w-0 flex-1">
        <h2 className="text-xs font-medium text-ink-2">{label}</h2>
        <div className="mt-0.5 flex min-h-5.5 flex-wrap items-center gap-x-2 gap-y-1 text-[15px] leading-5.5 font-semibold tabular-nums">{children}</div>
      </div>
    </section>
  );
}

/** 켜짐 · 꺼짐 칩 — 꺼진 것은 고장이 아니라 흐린 칩이다 */
export function OnTag({ isOn, testId, title }: { isOn: boolean; testId?: string; title?: string }) {
  const t = useT();
  return (
    <Tag testId={testId} data-on={String(isOn)} tone={isOn ? "ok" : "off"} icon={isOn ? "check" : "minus"} title={title}>
      {t(isOn ? "admin.state.on" : "admin.state.off")}
    </Tag>
  );
}

interface ShortTimeProps {
  at: string | null;
  isNext?: boolean; // 앞으로 올 때
  testId?: string;
}

/** 짧은 때(오늘 06:00) — 온전한 꼴은 툴팁. 없으면 흐린 "없음" */
export function ShortTime({ at, isNext = false, testId }: ShortTimeProps) {
  const t = useT();
  const today = useKstToday();
  return at ? (
    <time dateTime={at} title={formatDateTime(at)} data-testid={testId}>
      {isNext ? describeNextTime(at, today, t) : describeListTime(at, today, t)}
    </time>
  ) : (
    <span data-testid={testId} className="font-medium text-ink-3">
      {t("admin.overview.never")}
    </span>
  );
}

type NoticeTone = "ok" | "warn" | "bad" | "accent" | "plain";

const NOTICE_CLASS: Record<NoticeTone, string> = {
  ok: "border-status-published-line bg-status-published-bg text-status-published-ink",
  warn: "border-status-draft-line bg-status-draft-bg text-status-draft-ink",
  bad: "border-danger-line bg-danger-bg text-danger",
  accent: "border-accent/25 bg-accent-soft text-accent-soft-ink",
  plain: "border-line bg-sunken text-ink-2",
};
const NOTICE_ICONS: Record<NoticeTone, IconName> = { ok: "check", warn: "warning", bad: "warning", accent: "clock", plain: "note" };

interface NoticeProps {
  tone: NoticeTone;
  testId?: string;
  children: ReactNode;
}

/** 막힌 것(bad)은 나타날 때 읽어 준다 */
export function Notice({ tone, testId, children }: NoticeProps) {
  return (
    <div data-testid={testId} role={tone === "bad" ? "alert" : undefined} className={`flex items-start gap-2 rounded-md border px-3.5 py-2 text-sm ${NOTICE_CLASS[tone]}`}>
      <Icon name={NOTICE_ICONS[tone]} className="mt-0.5" />
      <div className="min-w-0 flex-1 [overflow-wrap:anywhere]">{children}</div>
    </div>
  );
}

interface SettingsNoticeProps {
  testId: string; // 줄은 `<testId>-off` · `<testId>-missing` · `<testId>-problem-<code>`
  text?: string; // 꺼졌을 때 무엇이 어떻게 되는지
  missing?: readonly string[]; // 비어 있는 env 이름
  problems: readonly { code: string; text: string }[]; // 채워졌지만 쓸 수 없는 설정 — 무엇을 고칠지
}

/** 설정이 비었거나 틀린 칸의 까닭 — 알릴 것이 없으면 그리지 않는다 */
export function SettingsNotice({ testId, text, missing = [], problems }: SettingsNoticeProps) {
  const t = useT();
  if (!text && missing.length === 0 && problems.length === 0) return null;
  return (
    <Notice tone={problems.length > 0 ? "warn" : "plain"}>
      {text ? <p data-testid={`${testId}-off`}>{text}</p> : null}
      {missing.length > 0 ? (
        <p data-testid={`${testId}-missing`} className="font-mono text-xs leading-5">
          {t("admin.missing", { names: missing.join(", ") })}
        </p>
      ) : null}
      {problems.length > 0 ? (
        <ul>
          {problems.map((problem) => (
            <li key={problem.code} data-testid={`${testId}-problem-${problem.code}`}>
              {problem.text}
            </li>
          ))}
        </ul>
      ) : null}
    </Notice>
  );
}

/** 큰 수와 작은 단위 — 단위는 문구에서 수를 뺀 것이다("{n}명"의 "명") */
export function Figure({ value, unit }: { value: string; unit: string }) {
  return (
    <span className="text-2xl leading-none font-semibold tracking-tight whitespace-nowrap tabular-nums">
      {value}
      {unit ? <small className="ml-0.5 text-[13px] font-medium tracking-normal text-ink-2">{unit}</small> : null}
    </span>
  );
}
