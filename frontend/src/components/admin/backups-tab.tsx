// 관리 · Backups 탭 — 사이드카 상태 한 줄 · 지금 백업(돎이고 기다리는 요청이 없을 때만) · 기다리는/뜨는 중 줄 · 마지막 실패 · 덤프 표(받기) · 마지막 성공/실패 시각. 요청이 있는 동안만 몇 초마다 다시 읽는다.
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { formatAge, findBatchRunAt, formatBytes } from "@/lib/admin-model";
import { describeApiError } from "@/lib/api";
import { fetchBackupFile, requestBackup, type BackupFile } from "@/lib/api-admin";
import { formatDateTime } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { useBackups } from "@/lib/use-backups";
import { useFileSave } from "@/lib/use-file-save";

import { AreaHeader } from "./area-header";

const JOB_DB_BACKUP = "db_backup"; // backend app/backups.py JOB_DB_BACKUP

export function BackupsTab() {
  const t = useT();
  const [lang] = useLang();
  const saveFile = useFileSave();
  const { data, error, isLoading, isFetching, reload } = useBackups();
  const [actionError, setActionError] = useState<unknown>(null);
  const [isRequesting, setIsRequesting] = useState(false);
  const [busyName, setBusyName] = useState<string | null>(null);

  const list = data?.[0] ?? null;
  const runs = data?.[1] ?? [];
  const hasPending = list?.pending != null;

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

  const canRun = list?.state === "ready" && !hasPending && !isRequesting && !isFetching; // 요청 뒤 다시 읽은 답이 올 때까지 — 답 전의 낡은 자료는 pending이 없어 켜져 보인다
  const lastSuccess = findBatchRunAt(runs, JOB_DB_BACKUP, "success");
  const lastFailure = findBatchRunAt(runs, JOB_DB_BACKUP, "failure");

  return (
    <div data-testid="admin-backups" className="flex flex-col gap-4">
      <AreaHeader area="backups" />
      {error ? <p data-testid="admin-backups-error" role="alert" className="text-danger">{describeApiError(error, t)}</p> : null}
      {actionError ? <p data-testid="admin-backups-action-error" role="alert" className="text-danger">{describeApiError(actionError, t)}</p> : null}
      {isLoading ? <p className="text-ink-3">{t("common.loading")}</p> : null}
      {list ? (
        <>
          <div className="flex flex-wrap items-center gap-3">
            <p data-testid="backups-state" data-state={list.state} role={list.state === "stale" ? "alert" : undefined}
              className={`min-w-0 flex-1 text-sm ${list.state === "stale" ? "text-danger" : "text-ink-2"}`}>
              {t(`admin.backups.state.${list.state}`)}
            </p>
            <Button data-testid="backups-run" disabled={!canRun} onClick={handleRun}>
              {t("admin.backups.run")}
            </Button>
          </div>
          {list.pending ? (
            <p data-testid="backups-pending" data-stage={list.pending.stage} className="text-sm text-ink-2">
              {t(`admin.backups.pending.${list.pending.stage}`, { age: formatAge(list.pending.age_seconds, lang) })}
            </p>
          ) : null}
          {list.failed ? (
            <p data-testid="backups-failed" role="alert" className="text-sm text-danger">
              {t("admin.backups.failed", { at: formatDateTime(list.failed.at) })}
            </p>
          ) : null}
          <p data-testid="backups-last-runs" className="text-xs text-ink-3">
            {t("admin.backups.last-success", { at: lastSuccess ? formatDateTime(lastSuccess) : t("admin.backups.none") })}
            {" · "}
            {t("admin.backups.last-failure", { at: lastFailure ? formatDateTime(lastFailure) : t("admin.backups.none") })}
          </p>
          {list.files.length === 0 ? (
            <p data-testid="backups-empty" className="text-ink-3">{t("admin.backups.empty")}</p>
          ) : (
            <ul data-testid="backups-list" className="divide-y divide-line rounded-md border border-line bg-surface">
              {list.files.map((file) => (
                <li key={file.name} data-testid={`backups-row-${file.name}`} className="flex items-center gap-3 px-4 py-2">
                  <span className="min-w-0 flex-1 truncate font-mono text-sm">{file.name}</span>
                  <span data-testid={`backups-size-${file.name}`} className="text-xs text-ink-3">
                    {formatBytes(file.size)}
                  </span>
                  <span data-testid={`backups-time-${file.name}`} className="text-xs text-ink-3">
                    {formatDateTime(file.modified_at)}
                  </span>
                  <Button
                    data-testid={`backups-download-${file.name}`}
                    aria-label={t("admin.backups.download-file", { name: file.name })}
                    disabled={busyName !== null}
                    onClick={() => handleDownload(file)}
                  >
                    {t("admin.backups.download")}
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </>
      ) : null}
    </div>
  );
}
