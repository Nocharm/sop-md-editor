// 정보 칩 — 상태 · 종류 · 번호 · 날짜 같은 표준 정보를 글 사이에서 눈에 띄게(설계 S26). 색은 뜻으로 고른다: ok(맞음 · 됨) · warn(볼 것) · bad(막힘) · accent(지금 · 진행 중) · off(없음 · 꺼짐) · plain(그 밖의 정보).
// 색만으로 말하지 않게 글이나 아이콘이 늘 함께 있다. 판의 상태(Draft · Confirmed · Published)는 StatusChip이다.
import type { ReactNode } from "react";

import { Icon, type IconName } from "./icons";

export type TagTone = "ok" | "warn" | "bad" | "accent" | "off" | "plain";

const TONE_CLASS: Record<TagTone, string> = {
  ok: "border-status-published-line bg-status-published-bg text-status-published-ink",
  warn: "border-status-draft-line bg-status-draft-bg text-status-draft-ink",
  bad: "border-danger-line bg-danger-bg text-danger",
  accent: "border-accent/25 bg-accent-soft text-accent-soft-ink",
  off: "border-line bg-sunken text-ink-3",
  plain: "border-line-2 bg-surface text-ink-2",
};

/** 같은 꼴의 고리(문서의 언어 · EQUIS)가 쓴다 */
export function tagClass(tone: TagTone = "plain"): string {
  return `inline-flex h-5.5 items-center gap-1 rounded-md border px-1.5 text-xs font-medium whitespace-nowrap ${TONE_CLASS[tone]}`;
}

interface TagProps {
  tone?: TagTone;
  icon?: IconName;
  testId?: string;
  title?: string;
  className?: string;
  children: ReactNode;
}

export function Tag({ tone = "plain", icon, testId, title, className = "", children }: TagProps) {
  return (
    <span data-testid={testId} data-tone={tone} title={title} className={`${tagClass(tone)} ${className}`}>
      {icon ? <Icon name={icon} className="size-3" /> : null}
      {children}
    </span>
  );
}
