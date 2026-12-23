// 직원 동기화가 바꿀(미리보기) · 바꾼(결과) 것 — 직원과 부서마다 수 상자 넷, 누구인지는 칩으로. 온 것은 +와 초록, 떠난 것은 −와 빨강이고 0은 흐리다.
"use client";

import { useState, type ReactNode } from "react";

import { Button } from "@/components/ui/button";
import { IconTile, type TileTone } from "@/components/ui/icon-tile";
import { Icon, type IconName } from "@/components/ui/icons";
import { Tag } from "@/components/ui/tag";
import { isSampleCapped } from "@/lib/admin-model";
import type { HrSyncChanges, HrSyncCounts } from "@/lib/api-admin";
import { useT } from "@/lib/i18n";

import { ShortTime } from "./facts";

type CountName = keyof HrSyncCounts;
type Direction = "plus" | "minus" | "plain";

const PEOPLE: readonly [CountName, Direction][] = [["created", "plus"], ["updated", "plain"], ["deactivated", "minus"], ["reactivated", "plus"]];
const DEPARTMENTS: readonly [CountName, Direction][] = [["departments_created", "plus"], ["departments_updated", "plain"], ["departments_deleted", "minus"], ["departments_skipped", "plain"]];
const SIGNS: Record<Direction, string> = { plus: "+", minus: "−", plain: "" };
const BOX_CLASS: Record<Direction, string> = { plus: "border-status-published-line bg-status-published-bg/50 text-status-published-ink", minus: "border-danger-line bg-danger-bg/50 text-danger", plain: "border-line text-ink" };
const SHOWN_NAMES = 12; // 처음 보이는 이름 — 더 있으면 펼친다

function CountBox({ testId, label, count, direction }: { testId: string; label: string; count: number; direction: Direction }) {
  return (
    <div className={`flex flex-col-reverse rounded-md border px-3 py-1.5 ${count === 0 ? "border-line text-ink-3" : BOX_CLASS[direction]}`}>
      <dt className="text-xs text-ink-2">{label}</dt>
      <dd data-testid={testId} className="text-xl leading-7 font-semibold tracking-tight tabular-nums">
        {count === 0 ? "" : SIGNS[direction]}
        {count}
      </dd>
    </div>
  );
}

interface CountGroupProps {
  prefix: string;
  icon: IconName;
  title: string;
  counts: HrSyncCounts;
  boxes: readonly [CountName, Direction][];
  scanned: CountName;
  asides?: readonly CountName[]; // 있을 때만 제목 곁에 — 건너뛴 행 · 여러 번 온 사람
}

function CountGroup({ prefix, icon, title, counts, boxes, scanned, asides = [] }: CountGroupProps) {
  const t = useT();
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <h3 className="flex items-center gap-1.5 text-sm font-semibold">
        <Icon name={icon} className="text-ink-2" />
        {title}
        {[scanned, ...asides.filter((name) => counts[name] > 0)].map((name) => (
          <span key={name} data-testid={`${prefix}-${name}`} className="ml-0.5 text-xs font-normal text-ink-3 tabular-nums">
            {t(`admin.directory.count.${name.replace("departments_", "")}`, { n: counts[name] })}
          </span>
        ))}
      </h3>
      <dl className="grid grid-cols-4 gap-2">
        {boxes.map(([name, direction]) => (
          <CountBox key={name} testId={`${prefix}-${name}`} label={t(`admin.directory.box.${name}`)} count={counts[name]} direction={direction} />
        ))}
      </dl>
    </div>
  );
}

interface NameChipsProps {
  testId: string;
  title: string;
  names: readonly string[];
  total: number;
  direction: "plus" | "minus";
  moreKey?: string; // "n명 더 보기" — 부서면 "n개"
}

function NameChips({ testId, title, names, total, direction, moreKey = "usage.persons.more" }: NameChipsProps) {
  const t = useT();
  const [isOpen, setIsOpen] = useState(false);
  if (names.length === 0) return null;
  const hidden = names.length - SHOWN_NAMES;
  return (
    <div data-testid={testId} className="flex flex-wrap items-center gap-1.5">
      <h4 className="mr-0.5 text-sm text-ink-2">{title}</h4>
      {(isOpen ? names : names.slice(0, SHOWN_NAMES)).map((name) => (
        <Tag key={name} tone={direction === "plus" ? "ok" : "bad"} icon={direction}>
          {name}
        </Tag>
      ))}
      {hidden > 0 ? (
        <Button size="sm" variant="ghost" aria-expanded={isOpen} data-testid={`${testId}-more`} onClick={() => setIsOpen((open) => !open)}>
          {isOpen ? t("admin.less") : t(moreKey, { n: hidden })}
        </Button>
      ) : null}
      {isSampleCapped(names, total) ? <span className="text-xs text-ink-3">{t("admin.directory.sample.capped", { n: names.length })}</span> : null}
    </div>
  );
}

interface ChangesCardProps {
  prefix: "directory-preview" | "directory-result";
  icon: IconName;
  tone: TileTone;
  title: string;
  tag: ReactNode;
  at: string;
  changes: HrSyncChanges;
  children?: ReactNode; // 수 앞에 둘 알림
}

export function ChangesCard({ prefix, icon, tone, title, tag, at, changes, children }: ChangesCardProps) {
  const t = useT();
  return (
    <div className="flex flex-col gap-3">
      <header className="flex items-center gap-2.5">
        <IconTile name={icon} tone={tone} />
        <h2 className="text-base font-semibold tracking-tight">{title}</h2>
        {tag}
        <span className="ml-auto text-sm text-ink-3">
          <ShortTime at={at} testId={`${prefix}-at`} />
        </span>
      </header>
      {children}
      <div className="grid gap-x-5 gap-y-3 lg:grid-cols-2">
        <CountGroup prefix={prefix} icon="people" title={t("admin.directory.people")} counts={changes} boxes={PEOPLE} scanned="scanned" asides={["skipped", "duplicates"]} />
        <CountGroup prefix={prefix} icon="building" title={t("admin.directory.departments")} counts={changes} boxes={DEPARTMENTS} scanned="departments_scanned" />
      </div>
      <div className="flex flex-wrap gap-x-5 gap-y-2 empty:hidden">
        <NameChips testId={`${prefix}-names-create`} title={t("admin.directory.names.create")} names={changes.create_login_ids} total={changes.created} direction="plus" />
        <NameChips testId={`${prefix}-names-deactivate`} title={t("admin.directory.names.deactivate")} names={changes.deactivate_login_ids} total={changes.deactivated} direction="minus" />
        <NameChips testId={`${prefix}-names-reactivate`} title={t("admin.directory.names.reactivate")} names={changes.reactivate_login_ids} total={changes.reactivated} direction="plus" />
        <NameChips testId={`${prefix}-names-delete-dept`} title={t("admin.directory.names.delete-dept")} names={changes.delete_dept_codes} total={changes.departments_deleted} direction="minus" moreKey="admin.more" />
      </div>
    </div>
  );
}
