// 관리 화면 모델(순수) — 첫 화면의 볼 것 · 아이콘 거르기 · 합치기 대상 · 종류별 판 묶기 · 백업의 날 · HR 동기화 까닭 읽기 · 확인 판정 · 수 문구 인자 · 메일 줄 이름 열쇠.
import type { StripState } from "@/components/charts/day-strip";
import type { IconName } from "@/components/ui/icons";
import type { TagTone } from "@/components/ui/tag";

import type { AdminArea } from "./admin-areas";
import type { AdminOverview, AreaState, BackupDay, BackupFile, BatchRun, HrSyncCounts, HrSyncPreview, HrSyncStatus, MailRow, RuleSetEntry } from "./api-admin";
import { MESSAGES, type Lang, type Translate } from "./i18n-messages";
import type { IconEntry, IconStatus } from "./api-media";
import { describeListTime, formatDateTime } from "./documents-model";
import { describeDay } from "./usage-model";

/** 볼 것이 있는 칸 — 칩에 적을 짧은 까닭과 맨 위 줄의 글. bad는 멈추거나 실패한 것, warn은 사람이 정하거나 고치기를 기다리는 것 */
export interface AreaFlag {
  tone: "warn" | "bad";
  chip: string;
  text: string;
}

const WAITING_REASONS: ReadonlySet<string> = new Set(["provisional", "old", "orphans"]);

/** 서버가 attention이라 한 칸마다. 까닭이 하나뿐인 아이콘 · 메일은 서버가 까닭을 따로 보내지 않는다 */
export function readAreaFlags({ icons, backups, directory, mail, ai, equis }: AdminOverview, t: Translate): Partial<Record<AdminArea, AreaFlag>> {
  const rows: [AdminArea, AreaState, string | null, number][] = [
    ["icons", icons.state, "provisional", icons.provisional],
    ["backups", backups.state, backups.reason, 0],
    ["directory", directory.state, directory.reason, directory.orphans],
    ["mail", mail.state, "failed", mail.failed],
    ["ai", ai.state, ai.reason, 0],
    ["equis", equis.state, equis.reason, 0],
  ];
  const flags: Partial<Record<AdminArea, AreaFlag>> = {};
  for (const [area, state, reason, count] of rows) {
    if (state !== "attention" || reason === null) continue;
    flags[area] = { tone: WAITING_REASONS.has(reason) ? "warn" : "bad", chip: t(`admin.flag.${area}.${reason}`, { count }), text: t(`admin.attention.${area}.${reason}`, { count }) };
  }
  return flags;
}

export type IconStatusFilter = IconStatus | "all";

export interface IconFilter {
  q: string;
  status: IconStatusFilter;
}

/** 상태가 맞고, 글(키 · 이름 둘 · 만든 사람)에 찾는 말이 들어 있는 아이콘 */
export function filterIcons(icons: IconEntry[], { q, status }: IconFilter): IconEntry[] {
  const needle = q.trim().toLowerCase();
  return icons.filter((icon) => {
    if (status !== "all" && icon.status !== status) return false;
    if (!needle) return true;
    return [icon.key, icon.name_ko, icon.name_en, icon.created_by, icon.created_by_name].some((text) => text.toLowerCase().includes(needle));
  });
}

/** 상태마다의 수 */
export function countIcons(icons: readonly IconEntry[]): Record<IconStatusFilter, number> {
  const counts: Record<IconStatusFilter, number> = { all: icons.length, provisional: 0, official: 0, merged: 0 };
  for (const icon of icons) counts[icon.status] += 1;
  return counts;
}

const STATUS_ORDER: Record<IconStatus, number> = { provisional: 0, official: 1, merged: 2 };

/** 정하기를 기다리는 임시부터, 합쳐진 것은 끝에 — 같은 상태 안에서는 받은 차례(키 순) */
export function orderIcons(icons: readonly IconEntry[]): IconEntry[] {
  return [...icons].sort((a, b) => STATUS_ORDER[a.status] - STATUS_ORDER[b.status]);
}

/** 합칠 수 있는 대상 — 정식(official)만, 자기는 뺀다. 서버가 같은 것을 다시 본다 */
export function listMergeTargets(icons: IconEntry[], key: string): IconEntry[] {
  return icons.filter((icon) => icon.status === "official" && icon.key !== key);
}

export interface RuleSetGroup {
  kind: string;
  versions: RuleSetEntry[]; // 새 판이 앞
}

/** 새 판의 번호 — 서버는 보고 있는 판이 아니라 가장 새 판 + 1로 매긴다(service.py) */
export function getNextVersion(versions: RuleSetEntry[]): number {
  return Math.max(0, ...versions.map((set) => set.version)) + 1;
}

export function groupRuleSetsByKind(sets: RuleSetEntry[]): RuleSetGroup[] {
  const groups = new Map<string, RuleSetEntry[]>();
  for (const set of sets) groups.set(set.kind, [...(groups.get(set.kind) ?? []), set]);
  return [...groups].map(([kind, versions]) => ({ kind, versions: versions.sort((a, b) => b.version - a.version) }));
}

/** 파일 크기를 1024 단위로 — 1.5 MB. 1 KB 아래는 바이트 그대로 */
export function formatBytes(size: number): string {
  if (size < 1024) return `${size} B`;
  const units = ["KB", "MB", "GB", "TB"];
  let value = size / 1024;
  let index = 0;
  while (value >= 1024 && index < units.length - 1) {
    value /= 1024;
    index += 1;
  }
  return `${value.toFixed(1)} ${units[index]}`;
}

const JOB_DB_BACKUP = "db_backup"; // backend app/backups.py JOB_DB_BACKUP

const STRIP_STATES: Record<BackupDay["state"], StripState> = { made: "ok", missing: "bad", none: "none" };

/** 백업 띠의 칸마다의 글과, 띠 전체를 말하는 글(빠진 날은 날짜까지) */
export function describeBackupDays(days: readonly BackupDay[], lang: Lang, t: Translate): { days: { state: StripState; title: string }[]; label: string } {
  const missed = days.filter(({ state }) => state === "missing").map(({ day }) => day.slice(5));
  const made = days.filter(({ state }) => state === "made").length;
  const label = t("admin.backups.strip", { days: days.length, made });
  return {
    days: days.map(({ day, state }) => ({ state: STRIP_STATES[state], title: `${describeDay(day, lang)} · ${t(`admin.backups.day.${state}`)}` })),
    label: missed.length > 0 ? `${label} · ${t("admin.backups.strip.missing", { days: missed.join(", ") })}` : label,
  };
}

/** 몇 초 전을 짧게 — 12 s · 3 min · 2 h 5 min (음수는 0) */
// 단위 글 — 한국어 문장에 " s"가 끼면 어색해 언어마다 둔다
const AGE_UNITS: Record<Lang, { s: string; min: string; h: string }> = {
  en: { s: " s", min: " min", h: " h" },
  ko: { s: "초", min: "분", h: "시간" },
};

export function formatAge(seconds: number, lang: Lang): string {
  const unit = AGE_UNITS[lang];
  const total = Math.max(0, Math.floor(seconds));
  if (total < 60) return `${total}${unit.s}`;
  const minutes = Math.floor(total / 60);
  if (minutes < 60) return `${minutes}${unit.min}`;
  const rest = minutes % 60;
  const hours = `${Math.floor(minutes / 60)}${unit.h}`;
  return rest === 0 ? hours : `${hours} ${rest}${unit.min}`;
}

/** 백업 표의 한 줄 — file이 없으면 실패한 것이고 까닭이 detail에 있다 */
export interface BackupRow {
  at: string;
  file: BackupFile | null;
  detail: string | null;
}

/** 새것부터 — 파일마다 한 줄과, 가장 최근에 실패한 것 한 줄(서버에는 마지막 실패만 남는다). 남아 있는 파일보다 앞선 실패는 지난 일이라 뺀다 */
export function listBackupRows(files: readonly BackupFile[], runs: readonly BatchRun[]): BackupRow[] {
  const rows: BackupRow[] = files.map((file) => ({ at: file.modified_at, file, detail: null }));
  const failure = runs.find((run) => run.job === JOB_DB_BACKUP && run.outcome === "failure");
  const oldest = Math.min(...rows.map((row) => Date.parse(row.at)));
  if (failure && (rows.length === 0 || Date.parse(failure.ran_at) > oldest)) rows.push({ at: failure.ran_at, file: null, detail: failure.detail });
  return rows.sort((a, b) => Date.parse(b.at) - Date.parse(a.at));
}

/** 표의 때를 날과 시각으로 — "오늘" · "어제", 그 앞은 "12-22 화" */
export function splitDayTime(iso: string, today: string, lang: Lang, t: Translate): { day: string; time: string } {
  const [date, time] = formatDateTime(iso).split(" ");
  const named = describeListTime(iso, today, t);
  return { day: named.endsWith(time) ? named.slice(0, -time.length).trim() : describeDay(date, lang), time };
}

/** 까닭 코드의 문구 열쇠 — 코드 목록을 따로 두지 않고 문구 표에 있는지로 안다(backend에 문이 늘어도 문구만 더하면 된다) */
const HR_REASON_KEY_PREFIX = "admin.directory.reason.";

export interface HrReason {
  /** admin.directory.reason.<코드> 문구가 있으면 그 코드, 아니면 "unknown" */
  code: string;
  /** 코드 뒤의 글 — 서버가 쓴 숫자 · 예외 이름 · HTTP 상태 · 짧은 영어 구절("header 9, rows 8")이라 번역되지 않는다. 모르는 코드면 받은 글 전체 */
  detail: string | null;
}

/** "<code>[: <detail>]" 읽기 — 비었으면 null */
export function parseHrReason(text: string | null): HrReason | null {
  const trimmed = text?.trim();
  if (!trimmed) return null;
  const split = trimmed.indexOf(":");
  const code = (split === -1 ? trimmed : trimmed.slice(0, split)).trim();
  const detail = split === -1 ? "" : trimmed.slice(split + 1).trim();
  if (Object.hasOwn(MESSAGES.en, HR_REASON_KEY_PREFIX + code)) return { code, detail: detail || null };
  return { code: "unknown", detail: trimmed };
}

export type HrSourceState = "missing" | "ready" | "answered" | "silent";

/** 직원 명단(HR)과의 연결 — 설정이 없음 · 설정만 있고 아직 받은 적 없음 · 받았음 · 마지막에 답하지 않음 */
export function readSourceState({ configured, last_success_at, last_failure }: HrSyncStatus): HrSourceState {
  if (!configured) return "missing";
  if (parseHrReason(last_failure?.detail ?? null)?.code === "source_failed") return "silent";
  return last_success_at === null ? "ready" : "answered";
}

export interface ChangeChip {
  tone: TagTone;
  text: string;
}

/** 한 회차가 바꾼 것을 짧은 칩으로 — 바뀐 것이 없으면 비어 있다. 돌아온 사람은 온 사람에 더한다 */
export function listChangeChips(counts: HrSyncCounts, t: Translate): ChangeChip[] {
  const people: [TagTone, number, string][] = [
    ["ok", counts.created + counts.reactivated, `+${counts.created + counts.reactivated}`],
    ["bad", counts.deactivated, `−${counts.deactivated}`],
    ["plain", counts.updated, t("admin.directory.change.updated", { n: counts.updated })],
  ];
  const departments: [TagTone, number, string][] = [
    ["ok", counts.departments_created, `+${counts.departments_created}`],
    ["bad", counts.departments_deleted, `−${counts.departments_deleted}`],
    ["plain", counts.departments_updated, t("admin.directory.change.updated", { n: counts.departments_updated })],
  ];
  return [...people, ...departments.map(([tone, count, text]): [TagTone, number, string] => [tone, count, t("admin.directory.change.department", { change: text })])].filter(([, count]) => count > 0).map(([tone, , text]) => ({ tone, text }));
}

interface ChipLook {
  tone: TagTone;
  icon: IconName;
}

const MAIL_KIND_LOOKS: Record<string, ChipLook> = {
  review_request: { tone: "accent", icon: "people" },
  review_digest: { tone: "plain", icon: "chat" },
  review_due: { tone: "warn", icon: "clock" },
};
const MAIL_STATE_LOOKS: Record<string, ChipLook> = {
  sent: { tone: "ok", icon: "check" },
  failed: { tone: "bad", icon: "close" },
  skipped: { tone: "off", icon: "minus" },
  queued: { tone: "accent", icon: "clock" },
  retrying: { tone: "warn", icon: "clock" },
};

export function getMailKindLook(kind: string): ChipLook {
  return Object.hasOwn(MAIL_KIND_LOOKS, kind) ? MAIL_KIND_LOOKS[kind] : { tone: "plain", icon: "mail" };
}

/** 첫 시도가 아직 끝나지 않은 줄 — 실패해 다시 시도를 기다리는 줄은 last_error가 있고 몇 분 뒤의 일이다 */
export function isStillSending(row: Pick<MailRow, "state" | "last_error">): boolean {
  return row.state === "queued" && row.last_error === null;
}

/** 화면의 상태 이름과 그 모양 — 다시 시도를 기다리는 줄은 서버의 queued에서 갈라 retrying으로 부른다 */
export function getMailStateLook(row: Pick<MailRow, "state" | "last_error">): ChipLook & { state: string } {
  const state = row.state === "queued" && !isStillSending(row) ? "retrying" : row.state;
  return { state, ...(Object.hasOwn(MAIL_STATE_LOOKS, state) ? MAIL_STATE_LOOKS[state] : { tone: "plain", icon: "mail" }) };
}

/** 메일 줄의 종류 · 상태 · 까닭과 설정 문제 이름의 문구 열쇠 — 문구 표에 있는 것만(백엔드에 종류가 늘어도 화면은 서버가 준 글자 그대로 보인다). 없으면 null */
export function findMailLabelKey(group: "kind" | "row" | "reason" | "problem", value: string): string | null {
  const key = `admin.mail.${group}.${value}`;
  return Object.hasOwn(MESSAGES.en, key) ? key : null;
}

/** 지금 동기화 앞에 확인을 받아야 하나 — 미리 보기가 없었거나, 비활성 · 부서 지움이 있을 때. 서버가 같은 것을 막지는 않는다(사람의 확인일 뿐) */
export function needsSyncConfirm(preview: HrSyncPreview | null): boolean {
  if (preview === null) return true;
  return preview.deactivated > 0 || preview.departments_deleted > 0;
}

/** 기록 줄의 짧은 수 문구 인자 — admin.directory.run-counts */
export function buildRunCountArgs(counts: HrSyncCounts): Record<string, number> {
  return {
    created: counts.created,
    updated: counts.updated,
    deactivated: counts.deactivated,
    reactivated: counts.reactivated,
    depts_created: counts.departments_created,
    depts_updated: counts.departments_updated,
    depts_deleted: counts.departments_deleted,
  };
}

/** 미리 본 시각이 가장 최근 회차보다 앞이면 낡은 미리 보기 — 그 사이 HR 자료가 바뀌었을 수 있어 확인에서는 없는 것으로 본다(시각은 브라우저와 서버의 것을 견주므로 어긋나면 확인을 더 받는 쪽으로만 틀린다) */
export function isPreviewStale(previewedAt: string, latestRunAt: string | null | undefined): boolean {
  if (!latestRunAt) return false;
  return Date.parse(latestRunAt) > Date.parse(previewedAt);
}

/** 표본 목록이 전체보다 짧은가 — 서버는 표본을 50개로 자르지만 전체 수(total)는 같은 응답에 있어, 정확히 50이면 잘리지 않았다 */
export function isSampleCapped(items: readonly string[], total: number): boolean {
  return total > items.length;
}
