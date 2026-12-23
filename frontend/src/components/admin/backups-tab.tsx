// 관리 · 백업 — 위에 사실 넷(최근 14일의 띠 · 백업 서비스 · 다음 때 · 보관하는 것), 아래에 백업마다 한 줄(때 · 결과 · 크기 막대). 파일 이름과 다운로드는 줄에 올렸을 때 보인다.
// 지금 백업은 서비스가 돌고 기다리는 요청이 없을 때만 켜지고, 요청이 있는 동안만 몇 초마다 다시 읽는다(useBackups).
"use client";

import { useState } from "react";

import { StateStrip } from "@/components/charts/day-strip";
import { Button } from "@/components/ui/button";
import type { TileTone } from "@/components/ui/icon-tile";
import { Icon, type IconName } from "@/components/ui/icons";
import { Tag, type TagTone } from "@/components/ui/tag";
import { describeBackupDays, formatAge, formatBytes, listBackupRows, splitDayTime, type BackupRow } from "@/lib/admin-model";
import { describeApiError } from "@/lib/api";
import { fetchBackupFile, requestBackup, type BackupFile, type BackupList, type BackupState } from "@/lib/api-admin";
import { formatDateTime } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { useBackups } from "@/lib/use-backups";
import { useFileSave } from "@/lib/use-file-save";
import { useKstToday } from "@/lib/use-kst-today";

import { AreaHeader } from "./area-header";
import { FactCard, FactGrid, Notice, ShortTime } from "./facts";

const SERVICE_LOOK: Record<BackupState, { tone: TagTone; icon: IconName; tile: TileTone }> = {
  ready: { tone: "ok", icon: "check", tile: "ok" },
  stale: { tone: "bad", icon: "close", tile: "bad" },
  no_sidecar: { tone: "off", icon: "minus", tile: "plain" },
  off: { tone: "off", icon: "minus", tile: "plain" },
};
const HEAD = "px-4 py-2 text-left text-xs font-semibold whitespace-nowrap text-ink-2";
const CELL = "px-4 py-1.5";

function BackupFacts({ list }: { list: BackupList }) {
  const t = useT();
  const [lang] = useLang();
  const strip = describeBackupDays(list.days, lang, t);
  const look = SERVICE_LOOK[list.state];
  const size = list.files.reduce((sum, file) => sum + file.size, 0);
  return (
    <FactGrid>
      <FactCard icon="calendar" label={t("admin.backups.fact.days")}>
        <span data-testid="backups-days">{strip.days.length > 0 ? <StateStrip days={strip.days} label={strip.label} /> : <span className="font-medium text-ink-3">{t("admin.overview.never")}</span>}</span>
      </FactCard>
      <FactCard icon="database" tone={look.tile} label={t("admin.backups.fact.service")}>
        <Tag testId="backups-state" data-state={list.state} tone={look.tone} icon={look.icon}>
          {t(`admin.backups.service.${list.state}`)}
        </Tag>
      </FactCard>
      <FactCard icon="clock" label={t("admin.backups.fact.next")}>
        <ShortTime at={list.next_at} isNext testId="backups-next" />
      </FactCard>
      <FactCard icon="document" label={t("admin.backups.fact.kept")}>
        <span data-testid="backups-kept">{t("admin.backups.kept", { n: list.files.length, size: formatBytes(size) })}</span>
      </FactCard>
    </FactGrid>
  );
}

interface BackupRowsProps {
  rows: readonly BackupRow[];
  busyName: string | null;
  onDownload: (file: BackupFile) => void;
}

function BackupRows({ rows, busyName, onDownload }: BackupRowsProps) {
  const t = useT();
  const [lang] = useLang();
  const today = useKstToday();
  const largest = Math.max(1, ...rows.map((row) => row.file?.size ?? 0));
  return (
    <div className="overflow-x-auto rounded-md border border-line bg-surface">
      <table data-testid="backups-list" className="w-full text-sm">
        <thead className="bg-sunken">
          <tr>
            <th scope="col" className={`${HEAD} w-44`}>{t("admin.backups.col.when")}</th>
            <th scope="col" className={`${HEAD} w-28`}>{t("admin.backups.col.result")}</th>
            <th scope="col" className={HEAD}>{t("admin.backups.col.size")}</th>
            <th scope="col" className={HEAD}>
              <span className="sr-only">{t("admin.backups.col.file")}</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {rows.map(({ at, file, detail }) => {
            const { day, time } = splitDayTime(at, today, lang, t);
            const id = file?.name ?? "failed";
            return (
              <tr key={id} data-testid={`backups-row-${id}`} className="reveal-row h-10 border-t border-line hover:bg-hover">
                <td data-testid={`backups-time-${id}`} title={formatDateTime(at)} className={`${CELL} whitespace-nowrap tabular-nums`}>
                  <span className="font-semibold">{day}</span> <span className="text-ink-3">{time}</span>
                </td>
                <td className={CELL}>
                  <Tag tone={file ? "ok" : "bad"} icon={file ? "check" : "close"}>
                    {t(file ? "admin.backups.result.success" : "admin.backups.result.failure")}
                  </Tag>
                </td>
                {file ? (
                  <>
                    <td className={CELL}>
                      <span className="flex items-center gap-2.5">
                        <span aria-hidden="true" className="h-2 w-40 overflow-hidden rounded-r-[3px] bg-line">
                          <span className="block h-full rounded-r-[3px] bg-status-published-ink/55" style={{ width: `${(file.size / largest) * 100}%` }} />
                        </span>
                        <span data-testid={`backups-size-${id}`} className="whitespace-nowrap tabular-nums">
                          {formatBytes(file.size)}
                        </span>
                      </span>
                    </td>
                    <td className={`${CELL} text-right`}>
                      <span className="reveal inline-flex items-center gap-3">
                        <span className="hidden font-mono text-xs whitespace-nowrap text-ink-3 xl:inline">{file.name}</span>
                        <Button size="sm" data-testid={`backups-download-${id}`} aria-label={t("admin.backups.download-file", { name: file.name })} aria-busy={busyName === file.name} disabled={busyName !== null} onClick={() => onDownload(file)}>
                          <Icon name="download" className="size-3.5" />
                          {t("admin.backups.download")}
                        </Button>
                      </span>
                    </td>
                  </>
                ) : (
                  <td colSpan={2} className={`${CELL} text-danger`}>
                    {t("admin.backups.failed-row")}
                    {detail ? <span className="opacity-80"> ({detail})</span> : null}
                  </td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function BackupsTab() {
  const t = useT();
  const [lang] = useLang();
  const saveFile = useFileSave();
  const { data, error, isLoading, isFetching, reload } = useBackups();
  const [actionError, setActionError] = useState<unknown>(null);
  const [isRequesting, setIsRequesting] = useState(false);
  const [busyName, setBusyName] = useState<string | null>(null);

  const list = data?.[0] ?? null;
  const rows = data ? listBackupRows(data[0].files, data[1]) : [];
  const canRun = list?.state === "ready" && list.pending === null && !isRequesting && !isFetching; // 요청 뒤 다시 읽은 답이 올 때까지 — 답 전의 낡은 자료는 pending이 없어 켜져 보인다

  async function handleRun() {
    setActionError(null);
    setIsRequesting(true);
    try {
      await requestBackup();
    } catch (caught) {
      setActionError(caught);
    }
    setIsRequesting(false);
    reload();
  }

  async function handleDownload(file: BackupFile) {
    setActionError(null);
    setBusyName(file.name);
    try {
      const { blob, fileName } = await fetchBackupFile(file.name);
      saveFile(blob, fileName ?? file.name);
    } catch (caught) {
      setActionError(caught);
    }
    setBusyName(null);
  }

  return (
    <div data-testid="admin-backups" className="flex flex-col gap-4">
      <AreaHeader
        area="backups"
        actions={
          <Button variant="primary" data-testid="backups-run" disabled={!canRun} onClick={handleRun}>
            <Icon name="database" />
            {t("admin.backups.run")}
          </Button>
        }
      />
      {error ? <p data-testid="admin-backups-error" role="alert" className="text-danger">{describeApiError(error, t)}</p> : null}
      {actionError ? <p data-testid="admin-backups-action-error" role="alert" className="text-danger">{describeApiError(actionError, t)}</p> : null}
      {isLoading ? <p className="text-ink-3">{t("common.loading")}</p> : null}
      {list ? (
        <>
          <div>
            <BackupFacts list={list} />
            <div role="status">
              {list.pending ? (
                <div data-testid="backups-pending" data-stage={list.pending.stage} className="mt-4">
                  <Notice tone="accent">{t(`admin.backups.pending.${list.pending.stage}`, { age: formatAge(list.pending.age_seconds, lang) })}</Notice>
                </div>
              ) : null}
            </div>
          </div>
          {list.state === "ready" ? null : (
            <Notice tone={list.state === "stale" ? "bad" : "plain"} testId="backups-why">
              {t(`admin.backups.state.${list.state}`)}
            </Notice>
          )}
          {list.failed ? (
            <Notice tone="bad" testId="backups-failed">
              {t("admin.backups.failed", { at: formatDateTime(list.failed.at) })}
            </Notice>
          ) : null}
          {rows.length === 0 ? (
            <p data-testid="backups-empty" className="rounded-md border border-line px-4 py-10 text-center text-ink-2">
              {t("admin.backups.empty")}
            </p>
          ) : (
            <BackupRows rows={rows} busyName={busyName} onDownload={(file) => void handleDownload(file)} />
          )}
        </>
      ) : null}
    </div>
  );
}
