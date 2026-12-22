// 관리 · Backups 탭 — 사이드카 상태 한 줄 · 지금 백업(돎이고 기다리는 요청이 없을 때만) · 기다리는/뜨는 중 줄 · 마지막 실패 · 덤프 표(받기) · 마지막 성공/실패 시각. 요청이 있는 동안만 몇 초마다 다시 읽는다.
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { formatAge, findBatchRunAt, formatBytes } from "@/lib/admin-model";
import { describeApiError } from "@/lib/api";
import { fetchBackupFile, listBackups, listBatchRuns, requestBackup, type BackupFile } from "@/lib/api-admin";
import { formatDateTime } from "@/lib/documents-model";
import { useLang, useT } from "@/lib/i18n";
import { useApiResource } from "@/lib/use-api-resource";
import { useFileSave } from "@/lib/use-file-save";
import { useIntervalWhile } from "@/lib/use-interval";

const POLL_MS = 3000; // 요청이 남아 있는 동안 목록을 다시 읽는 간격
const JOB_DB_BACKUP = "db_backup"; // backend app/backups.py JOB_DB_BACKUP

function loadBackupsView() {
  return Promise.all([listBackups(), listBatchRuns()]);
}

export function BackupsTab() {
  const t = useT();
  const [lang] = useLang();
  const saveFile = useFileSave();
  const { data, error, isLoading, reload } = useApiResource("admin-backups", loadBackupsView);
  const [actionError, setActionError] = useState<unknown>(null);
  const [isRequesting, setIsRequesting] = useState(false);
  const [busyName, setBusyName] = useState<string | null>(null);

  const list = data?.[0] ?? null;
  const runs = data?.[1] ?? [];
  const hasPending = list?.pending != null;
  useIntervalWhile(hasPending, POLL_MS, reload);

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

  const canRun = list?.state === "ready" && !hasPending && !isRequesting;
  const lastSuccess = findBatchRunAt(runs, JOB_DB_BACKUP, "success");
  const lastFailure = findBatchRunAt(runs, JOB_DB_BACKUP, "failure");

  return (
    <div data-testid="admin-backups" className="flex flex-col gap-3">
      {error ? <p data-testid="admin-backups-error" role="alert" className="text-danger">{describeApiError(error, t)}</p> : null}
      {actionError ? <p data-testid="admin-backups-action-error" role="alert" className="text-danger">{describeApiError(actionError, t)}</p> : null}
      {isLoading ? <p className="text-ink-3">{t("common.loading")}</p> : null}
      {list ? (
        <>
          <div className="flex flex-wrap items-center gap-3">
            <p data-testid="backups-state" data-state={list.state} className="min-w-0 flex-1 text-sm text-ink-2">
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
              {t("admin.backups.failed", { at: formatDateTime(list.failed.at, lang) })}
            </p>
          ) : null}
          <p data-testid="backups-last-runs" className="text-xs text-ink-3">
            {t("admin.backups.last-success", { at: lastSuccess ? formatDateTime(lastSuccess, lang) : t("admin.backups.none") })}
            {" · "}
            {t("admin.backups.last-failure", { at: lastFailure ? formatDateTime(lastFailure, lang) : t("admin.backups.none") })}
          </p>
          {list.files.length === 0 ? (
            <p data-testid="backups-empty" className="text-ink-3">{t("admin.backups.empty")}</p>
          ) : (
            <ul data-testid="backups-list" className="divide-y divide-line rounded-md border border-line bg-surface">
              {list.files.map((file) => (
                <li key={file.name} data-testid={`backups-row-${file.name}`} className="flex items-center gap-3 px-4 py-2">
                  <span className="min-w-0 flex-1 truncate font-mono text-sm">{file.name}</span>
                  <span className="text-xs text-ink-3">{formatBytes(file.size)}</span>
                  <span className="text-xs text-ink-3">{formatDateTime(file.modified_at, lang)}</span>
                  <Button data-testid={`backups-download-${file.name}`} disabled={busyName === file.name} onClick={() => handleDownload(file)}>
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
