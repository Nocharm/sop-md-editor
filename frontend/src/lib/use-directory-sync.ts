// Directory sync 탭의 읽기 훅 — 상태 · 최근 기록 · 고아 부서를 각각 읽고, 맞춘 뒤 셋을 함께 다시 읽는다. effect는 공용 useApiResource에 있다.
"use client";

import { listHrSyncRuns, getHrSyncStatus, listOrphanDepartments } from "./api-admin";
import { useApiResource } from "./use-api-resource";

export const HR_RUNS_LIMIT = 20; // 기록 표에 보이는 최근 회차 수

export function useDirectorySync() {
  const status = useApiResource("hr-sync-status", getHrSyncStatus);
  const runs = useApiResource("hr-sync-runs", () => listHrSyncRuns(HR_RUNS_LIMIT));
  const orphans = useApiResource("hr-sync-orphans", listOrphanDepartments);
  function reloadAll(): void {
    status.reload();
    runs.reload();
    orphans.reload();
  }
  return { status, runs, orphans, reloadAll };
}
