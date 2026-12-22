// 관리자 API 호출과 응답 꼴 — backend app/templates/router.py(RuleSetOut · RuleSetIn)와 app/media/router.py(promote · merge), app/routers/admin_jobs.py(batch-runs · backups). 아이콘 목록은 api-media의 listIcons를 쓴다.
import { apiFetch, apiFetchBlob } from "./api";
import type { IconEntry } from "./api-media";

/** 종류 하나의 규칙 판 하나 — 얼린 판은 고치지 않고 새 판을 더한다 */
export interface RuleSetEntry {
  id: number;
  kind: string;
  version: number;
  rules: Record<string, unknown>;
  skeleton: Record<string, string>;
  created_by: string;
  created_at: string;
}

export interface RuleSetInput {
  rules: Record<string, unknown>;
  skeleton: Record<string, unknown>;
}

export function listRuleSets(): Promise<RuleSetEntry[]> {
  return apiFetch<RuleSetEntry[]>("/api/admin/templates");
}

/** 규칙이 틀리면 422 rules_invalid(context.path · context.message) */
export function createRuleSetVersion(kind: string, input: RuleSetInput): Promise<RuleSetEntry> {
  return apiFetch<RuleSetEntry>(`/api/admin/templates/${encodeURIComponent(kind)}/versions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

/** 임시 아이콘을 정식으로 — 임시가 아니면 409 icon_not_provisional */
export function promoteIcon(key: string): Promise<IconEntry> {
  return apiFetch<IconEntry>(`/api/admin/icons/${encodeURIComponent(key)}/promote`, { method: "POST" });
}

/** 임시 아이콘을 정식 아이콘 `into`에 합친다 — 대상이 정식이 아니면 icon_not_official, 자기 자신이면 icon_merge_self */
export function mergeIcon(key: string, into: string): Promise<IconEntry> {
  return apiFetch<IconEntry>(`/api/admin/icons/${encodeURIComponent(key)}/merge`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ into }),
  });
}

/** 사이드카 상태 — off: 이 서버에 백업 폴더 설정 없음, no_sidecar: 표지 없음, stale: 표지가 멈춤, ready: 돎 */
export type BackupState = "off" | "no_sidecar" | "stale" | "ready";

export interface BackupFile {
  name: string;
  size: number;
  modified_at: string;
}

/** 지금 백업 요청 — waiting: 사이드카가 집기 전, running: 뜨는 중. age_seconds는 서버 시계로 잰 요청 뒤 초 */
export interface BackupPending {
  stage: "waiting" | "running";
  since: string;
  age_seconds: number;
}

export interface BackupFailed {
  at: string;
  detail: string | null;
}

export interface BackupList {
  state: BackupState;
  files: BackupFile[];
  pending: BackupPending | null;
  failed: BackupFailed | null;
}

/** 배치 작업의 결과별 가장 최근 한 줄(job, outcome 쌍마다 하나) */
export interface BatchRun {
  job: string;
  outcome: string;
  ran_at: string;
  detail: string | null;
}

export function listBatchRuns(): Promise<BatchRun[]> {
  return apiFetch<BatchRun[]>("/api/admin/batch-runs");
}

export function listBackups(): Promise<BackupList> {
  return apiFetch<BackupList>("/api/admin/backups");
}

/** 지금 백업 요청(202) — 돎이 아니면 409 backup_unavailable */
export function requestBackup(): Promise<{ requested_at: string }> {
  return apiFetch<{ requested_at: string }>("/api/admin/backups/run", { method: "POST" });
}

/** 덤프 받기 — 인증 헤더가 필요해 링크가 아니라 blob으로 받는다(저장은 useFileSave) */
export function fetchBackupFile(name: string): Promise<{ blob: Blob; fileName: string | null }> {
  return apiFetchBlob(`/api/admin/backups/${encodeURIComponent(name)}`);
}
