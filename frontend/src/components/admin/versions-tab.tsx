// 관리 · 버전 기록 — 버전마다 바뀐 것과 이 서버에 올라온 때(설계 S41). 글은 서버가 backend/CHANGELOG.md에서 읽어 두 언어로 준다.
"use client";

import { useState } from "react";

import { Icon } from "@/components/ui/icons";
import { Tag, type TagTone } from "@/components/ui/tag";
import { describeApiError } from "@/lib/api";
import { getAppVersions, type AppVersionEntry } from "@/lib/api-admin";
import { describeListTime } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { useKeptResource } from "@/lib/use-kept-resource";
import { useKstToday } from "@/lib/use-kst-today";

import { AreaHeader } from "./area-header";
import { FactCard, ShortTime } from "./facts";

const KIND_TONE: Record<AppVersionEntry["changes"][number]["kind"], TagTone> = { new: "accent", better: "plain", fixed: "warn" };

function PlaceTag({ entry, isCurrent }: { entry: AppVersionEntry; isCurrent: boolean }) {
  const t = useT();
  const today = useKstToday();
  if (isCurrent) return <Tag tone="ok" icon="check">{t("admin.versions.current")}</Tag>;
  if (entry.started_at) return <Tag tone="plain">{t("admin.versions.started", { at: describeListTime(entry.started_at, today, t) })}</Tag>;
  return entry.shipped_with ? <Tag tone="off">{t("admin.versions.shipped-with", { version: entry.shipped_with })}</Tag> : null;
}

interface VersionRowProps {
  entry: AppVersionEntry;
  isCurrent: boolean;
  isOpen: boolean;
  year: string; // 올해 — 같은 해의 날짜는 월-일만
  onToggle: () => void;
}

function VersionRow({ entry, isCurrent, isOpen, year, onToggle }: VersionRowProps) {
  const t = useT();
  const [lang] = useLang();
  const listId = `version-${entry.version}`;
  return (
    <li data-testid={`versions-row-${entry.version}`} className="border-t border-line first:border-t-0">
      <button
        type="button"
        data-testid={`versions-toggle-${entry.version}`}
        aria-expanded={isOpen}
        aria-controls={isOpen ? listId : undefined}
        onClick={onToggle}
        className="grid w-full grid-cols-[4.5rem_5.5rem_minmax(0,1fr)_auto_1rem] items-center gap-x-3 px-4 py-2.5 text-left hover:bg-hover"
      >
        <span className="font-semibold tabular-nums">{t("app.version", { version: entry.version })}</span>
        <time dateTime={entry.date} className="text-sm text-ink-3 tabular-nums">
          {entry.date.startsWith(year) ? entry.date.slice(5) : entry.date}
        </time>
        <span className="min-w-0 font-medium [overflow-wrap:anywhere]">{lang === "ko" ? entry.title_ko : entry.title}</span>
        <PlaceTag entry={entry} isCurrent={isCurrent} />
        <Icon name="chevron-right" className={`size-3.5 text-ink-3 transition-transform ${isOpen ? "rotate-90" : ""}`} />
      </button>
      {isOpen ? (
        <ul id={listId} className="flex flex-col gap-1.5 pt-1.5 pr-4 pb-4 pl-[12.5rem]">
          {entry.changes.map((change) => (
            <li key={change.text} className="grid grid-cols-[4.5rem_minmax(0,1fr)] items-start gap-x-3">
              <Tag tone={KIND_TONE[change.kind]} className="justify-center">
                {t(`admin.versions.kind.${change.kind}`)}
              </Tag>
              <span>{lang === "ko" ? change.text_ko : change.text}</span>
            </li>
          ))}
        </ul>
      ) : null}
    </li>
  );
}

export function VersionsTab() {
  const t = useT();
  const today = useKstToday();
  const { data, error, isLoading } = useKeptResource("admin-versions", getAppVersions);
  const [toggled, setToggled] = useState<ReadonlySet<string>>(new Set()); // 지금 버전은 펼쳐, 나머지는 접어 시작한다 — 그것과 다르게 둔 것

  function handleToggle(version: string) {
    setToggled((before) => {
      const next = new Set(before);
      if (!next.delete(version)) next.add(version);
      return next;
    });
  }

  return (
    <div data-testid="admin-versions" className="flex flex-col gap-4">
      <AreaHeader area="versions" />
      {error ? (
        <p data-testid="versions-error" role="alert" className="text-danger">
          {describeApiError(error, t)}
        </p>
      ) : null}
      {isLoading ? <p className="text-ink-3">{t("common.loading")}</p> : null}
      {data ? (
        <>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <FactCard icon="check" tone="ok" label={t("admin.versions.current")}>
              <span data-testid="versions-current">{t("app.version", { version: data.current })}</span>
            </FactCard>
            <FactCard icon="clock" label={t("admin.versions.fact.started")}>
              <ShortTime at={data.versions.find((entry) => entry.version === data.current)?.started_at ?? null} testId="versions-started" />
            </FactCard>
            <FactCard icon="document" label={t("admin.versions.fact.count")}>
              {data.versions.length}
            </FactCard>
          </div>
          <ol data-testid="versions-list" className="overflow-hidden rounded-md border border-line bg-surface">
            {data.versions.map((entry) => {
              const isCurrent = entry.version === data.current;
              return <VersionRow key={entry.version} entry={entry} isCurrent={isCurrent} isOpen={isCurrent !== toggled.has(entry.version)} year={today.slice(0, 5)} onToggle={() => handleToggle(entry.version)} />;
            })}
          </ol>
        </>
      ) : null}
    </div>
  );
}
