// 관리자 API 호출과 응답 꼴 — backend app/templates/router.py(RuleSetOut · RuleSetIn)와 app/media/router.py(promote · merge), app/routers/admin_jobs.py(batch-runs · backups), HR 동기화 라우터(hr-sync), app/mail/router.py(mail). 아이콘 목록은 api-media의 listIcons를 쓴다.
import { apiFetch, apiFetchBlob } from "./api";
import type { IconEntry, IconStatus } from "./api-media";
import type { PreviewOut } from "./api-preview";
import type { ReviewPerson } from "./api-review";

/** 종류 하나의 규칙 판 하나 — 얼린 판은 고치지 않고 새 판을 더한다 */
export interface RuleSetEntry {
  id: number;
  kind: string;
  version: number;
  rules: Record<string, unknown>;
  skeleton: Record<string, string>;
  created_by: string; // 로그인 id 또는 "seed"(앱이 처음 넣은 것)
  created_by_name: string; // 직원 표에 없으면 빈 글
  default_guide?: { ko: string; en: string }; // 안내를 비운 장에 보이는 글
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

/** 저장하지 않고, 이대로 저장하면 새 문서가 어떻게 시작하는지 두 언어로. 규칙이 틀리면 저장과 같은 422 rules_invalid */
export function previewRuleSet(kind: string, input: RuleSetInput): Promise<Record<"ko" | "en", PreviewOut>> {
  return apiFetch<Record<"ko" | "en", PreviewOut>>(`/api/admin/templates/${encodeURIComponent(kind)}/preview`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
}

/** 임시 아이콘을 정식으로 — 임시가 아니면 409 icon_not_provisional */
export function promoteIcon(key: string): Promise<IconEntry> {
  return apiFetch<IconEntry>(`/api/admin/icons/${encodeURIComponent(key)}/promote`, { method: "POST" });
}

/** 아이콘 키 → 그것을 쓰는 문서 수(마지막 판의 글에서) — 쓰는 문서가 없는 키는 없다 */
export function listIconUses(): Promise<Record<string, number>> {
  return apiFetch<Record<string, number>>("/api/admin/icons/uses");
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

/** 하루에 백업이 있었나 — none은 빠진 날이 아니다(첫 백업보다 앞선 날 · 아직 뜰 수 있는 오늘) */
export interface BackupDay {
  day: string; // YYYY-MM-DD(KST)
  state: "made" | "missing" | "none";
}

export interface BackupList {
  state: BackupState;
  files: BackupFile[];
  days: BackupDay[]; // 최근 14일, 오래된 날부터 — 백업이 하나도 없으면 빈 목록
  next_at: string | null; // 자동으로 다음에 뜰 때 — ready가 아니면 null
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

/** 메일 줄 하나 — 받는 주소 · 본문은 오지 않는다(backend app/mail/router.py MailRowOut) */
export interface MailRow {
  id: number;
  kind: string;
  to_login: string;
  to: ReviewPerson;
  subject: string;
  about: string; // 제목에서 어느 문서인지만 — document가 없는 줄은 이것을 보인다
  document: { id: number; doc_no: string; title: string } | null;
  state: string;
  attempts: number;
  last_error: string | null;
  created_at: string;
  sent_at: string | null;
  next_attempt_at: string | null;
  can_retry: boolean; // 다시 보낼 수 있는 줄(실패 · 건너뜀) — 서버 판정
}

/** configured가 거짓이면 missing(비어 있는 env 이름)과 problems(채워졌지만 쓸 수 없는 설정의 짧은 코드)가 까닭 */
export interface MailList {
  configured: boolean;
  missing: string[];
  problems: string[];
  max_attempts: number; // 한 통을 이만큼 시도하고 그만둔다
  week: { sent: number; failed: number; daily: number[]; last_sent_at: string | null }; // 최근 7일, daily는 날마다 보낸 수(오래된 날부터)
  mails: MailRow[];
}

export const MAIL_LIST_LIMIT = 50;

/** 새 것이 앞 */
export function listMails(limit: number = MAIL_LIST_LIMIT): Promise<MailList> {
  return apiFetch<MailList>(`/api/admin/mail?limit=${limit}`);
}

/** 부른 관리자 자신에게 시험 메일 한 통(202) — 메일이 꺼져 있으면 409 mail_not_configured */
export function sendTestMail(): Promise<{ id: number; state: string }> {
  return apiFetch<{ id: number; state: string }>("/api/admin/mail/test", { method: "POST" });
}

/** failed · skipped 줄을 다시 보낼 줄로(202) — 그 밖의 상태는 409 mail_not_retryable, 줄이 없으면 404 mail_not_found */
export function retryMail(id: number): Promise<{ id: number; state: string }> {
  return apiFetch<{ id: number; state: string }>(`/api/admin/mail/${id}/retry`, { method: "POST" });
}

/** HR 맞추기 한 번의 수 — 미리 보기 · 지금 맞추기 · 기록이 같은 꼴 */
export interface HrSyncCounts {
  scanned: number;
  skipped: number;
  duplicates: number;
  managed: number;
  created: number;
  updated: number;
  deactivated: number;
  reactivated: number;
  departments_scanned: number;
  departments_skipped: number;
  departments_created: number;
  departments_updated: number;
  departments_deleted: number;
}

export interface HrSyncStatus {
  configured: boolean;
  enabled: boolean;
  next_run_at: string | null;
  last_success_at: string | null;
  /** detail은 "<code>[: <detail>]" 꼴 — admin-model parseHrReason */
  last_failure: { at: string; detail: string | null } | null;
  employees: number; // 지금 앱에 있는 재직자
  departments: number;
}

/** 수와, 누가 · 어느 부서가 바뀌는지의 표본 — 목록은 서버가 50개로 자른다 */
export interface HrSyncChanges extends HrSyncCounts {
  create_login_ids: string[];
  deactivate_login_ids: string[];
  reactivate_login_ids: string[];
  delete_dept_codes: string[];
}

/** 아무것도 쓰지 않는 미리 보기 */
export interface HrSyncPreview extends HrSyncChanges {
  would_abort: string | null;
  orphan_documents_after: number;
}

/** 지키는 문에 걸려도 200 — aborted_reason이 채워진다 */
export interface HrSyncResult extends HrSyncChanges {
  trigger: "manual";
  ran_at: string;
  aborted_reason: string | null;
}

export type HrSyncTrigger = "schedule" | "catch_up" | "manual";

export interface HrSyncRun extends HrSyncCounts {
  id: number;
  ran_at: string;
  trigger: HrSyncTrigger;
  outcome: "success" | "failure";
  detail: string | null;
}

export interface OrphanDocument {
  id: number;
  title: string;
  doc_no: string | null;
}

export interface OrphanDepartment {
  dept_code: string;
  documents: OrphanDocument[];
}

export function getHrSyncStatus(): Promise<HrSyncStatus> {
  return apiFetch<HrSyncStatus>("/api/admin/hr-sync");
}

/** 주소 · 키가 없으면 503 hr_not_configured, 원천이 실패하면 502 hr_source_failed */
export function previewHrSync(): Promise<HrSyncPreview> {
  return apiFetch<HrSyncPreview>("/api/admin/hr-sync/preview");
}

/** 지금 맞추기 — 돌고 있으면 409 hr_sync_running, 마지막 시작 5분 안이면 409 hr_sync_too_soon, 그 밖은 previewHrSync와 같다 */
export function runHrSync(): Promise<HrSyncResult> {
  return apiFetch<HrSyncResult>("/api/admin/hr-sync", { method: "POST" });
}

/** 새 것이 앞 — limit 1..200 */
export function listHrSyncRuns(limit: number): Promise<HrSyncRun[]> {
  return apiFetch<HrSyncRun[]>(`/api/admin/hr-sync/runs?limit=${limit}`);
}

/** HR 설정이 없어도 읽힌다 — 우리 표만 본다 */
export function listOrphanDepartments(): Promise<OrphanDepartment[]> {
  return apiFetch<OrphanDepartment[]>("/api/admin/hr-sync/orphans");
}

/** AI 탭의 모델 한 줄 — 주소 · 토큰은 오지 않고 이름과 마지막 성공 · 실패뿐(backend app/ai/admin_router.py AiModelOut) */
export interface AiModelRow {
  name: string;
  state: "ok" | "failed" | "unused"; // 가장 최근 결과
  median_ms: number | null; // 답하는 데 보통 걸리는 시간
  last_ok_at: string | null;
  last_failed_at: string | null;
  last_code: string | null; // 마지막 실패의 코드
}

/** 지난 30일 기능 하나의 수 — failed는 까닭 코드별(호출의 결과 코드 + 못 쓴 조각의 까닭) */
export interface AiUseRow {
  feature: string;
  calls: number;
  items: number; // 물은 조각 수
  failed: Record<string, number>;
  median_ms: number | null;
  tokens: number;
}

export interface AiAdmin {
  is_on: boolean;
  is_private_only: boolean; // 공인 주소의 모델에는 글을 보내지 않는다
  problems: string[]; // bad_endpoints · bad_url · bad_token · no_model · public_address — 이름만
  models: AiModelRow[];
  days: number;
  uses: AiUseRow[];
}

export interface AiTestResult {
  ok: boolean;
  code: string; // ok · off · bad_config · unknown_model · busy · timeout · refused · bad_reply · public_address
  model: string;
  latency_ms: number;
}

/** 관리 첫 화면 — 칸마다 상태와 그림에 쓸 수(계약 docs/architecture/admin-overview-api.md). attention의 까닭은 reason, off는 이 서버에서 켜지 않은 것. daily · days는 오래된 날부터 */
export type AreaState = "ok" | "attention" | "off";

export interface AdminOverview {
  at: string;
  usage: { state: AreaState; people: number; change: number | null; daily: number[] }; // 최근 7일에 쓴 사람 · 직전 7일과의 차이(견줄 기록이 없으면 null) · 최근 14일
  icons: { state: AreaState; provisional: number; official: number; samples: { key: string; name_ko: string; name_en: string; status: IconStatus }[] }; // samples는 다섯까지, 임시부터
  templates: { state: AreaState; kinds: { kind: string; version: number }[] };
  backups: { state: AreaState; reason: "failed" | "stale" | "old" | null; last_at: string | null; last_size: number | null; days: BackupDay[] };
  directory: {
    state: AreaState;
    reason: "failed" | "orphans" | null;
    employees: number;
    departments: number;
    orphans: number;
    last_success_at: string | null;
    changes: { added: number; updated: number; left: number } | null; // 마지막으로 적용한 동기화가 바꾼 직원
  };
  mail: { state: AreaState; sent: number; failed: number; daily: number[] }; // 최근 7일
  ai: { state: AreaState; reason: "settings" | "failed" | null; calls: number; last_ok_at: string | null; model: string | null; median_ms: number | null; daily: number[] }; // daily는 최근 7일
  equis: { state: AreaState; reason: "settings" | "failed" | null; current: number; in_progress: number; not_found: number; last_success_at: string | null }; // 현행이 있으면서 다음 버전이 올라가는 문서는 둘 다에
}

export function getAdminOverview(): Promise<AdminOverview> {
  return apiFetch<AdminOverview>("/api/admin/overview");
}

/** EQUIS 조회의 설정과 형편(docs/architecture/equis-api.md) — 켜졌는지는 is_enabled로만 본다 */
export interface EquisAdmin {
  is_enabled: boolean;
  missing: string[];
  problems: string[];
  last_success_at: string | null;
  last_failure: { at: string; reason: string } | null;
  counts: { found: number; not_found: number; unavailable: number; pending: number; current: number; in_progress: number; retired: number }; // 뒤의 셋은 found 가운데
}

export interface EquisTest {
  ok: boolean;
  reason: string | null;
  ms: number;
  state: "found" | "not_found" | "unavailable";
}

export function getEquisAdmin(): Promise<EquisAdmin> {
  return apiFetch<EquisAdmin>("/api/admin/equis");
}

/** 지금 한 번 조회한다 — 번호를 비우면 번호가 있는 가장 새 문서의 것 */
export function testEquis(number: string): Promise<EquisTest> {
  return apiFetch<EquisTest>("/api/admin/equis/test", { method: "POST", body: JSON.stringify({ number: number.trim() || null }) });
}

export interface AppVersionEntry {
  version: string;
  date: string; // YYYY-MM-DD
  title: string;
  title_ko: string;
  changes: { kind: "new" | "better" | "fixed"; text: string; text_ko: string }[];
  started_at: string | null; // 이 서버에서 처음 켜진 때
  shipped_with: string | null; // 따로 올린 적 없이 함께 올라온 버전
}

/** 계약 docs/architecture/versions-api.md — 새 버전부터 */
export interface AppVersions {
  current: string;
  versions: AppVersionEntry[];
}

export function getAppVersions(): Promise<AppVersions> {
  return apiFetch<AppVersions>("/api/admin/versions");
}

export function getAiAdmin(): Promise<AiAdmin> {
  return apiFetch<AiAdmin>("/api/admin/ai");
}

/** 고정 글 한 번 — model이 null이면 첫 모델. 모델 하나에 다시 하기 없이 부르니 느린 모델은 4분 가까이 걸릴 수 있어 signal로 멈출 수 있다 */
export function testAiModel(model: string | null, signal?: AbortSignal): Promise<AiTestResult> {
  return apiFetch<AiTestResult>("/api/admin/ai/test", {
    method: "POST",
    body: JSON.stringify({ model }),
    signal,
  });
}
