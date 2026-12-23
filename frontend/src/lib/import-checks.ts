// 들여온 초안을 대조하며 본 것 — 확인 목록의 "봄" 표시와, 편집 화면에서 연 언어의 version. 이 브라우저에만(localStorage) 둔다: 며칠에 걸쳐 대조하니 탭에 두면 다음 날 사라지고, 서버에 두면
// 남이 본 것과 섞인다. 어제 본 version이 지금과 같으면 오늘 다시 열지 않아도 본 것이고, 그 뒤 남이 고쳤으면(version이 다르면) 아니다.
// 열쇠는 들여오기와 로그인한 사람마다 하나. 문서 글은 담지 않는다 — 보고의 단계 · 순번 · 코드 · 표지(보고는 만들 때의 것이라 순번이 바뀌지 않는다)와 version의 수만.
import type { DocLang } from "./api-documents";
import type { ReportItem } from "./api-imports";

export interface ImportSeen {
  marks: ReadonlySet<string>; // "봄"으로 표시한 줄
  versions: Readonly<Partial<Record<DocLang, number>>>; // 연 언어마다 마지막으로 본 원문 — 없으면 열어 본 적이 없다
}

const KEY_PREFIX = "smde.importChecks.1."; // 담는 꼴을 바꾸면 번호를 올린다
export const NOTHING_SEEN: ImportSeen = { marks: new Set(), versions: {} };

const kept = new Map<string, { text: string | null; seen: ImportSeen }>(); // 저장소의 글이 그대로면 같은 것 — useSyncExternalStore가 이것으로 다시 그릴지 정한다
const listeners = new Set<() => void>();

export function buildChecksKey(loginId: string, importId: number): string {
  return `${KEY_PREFIX}${loginId}.${importId}`;
}

export function buildCheckId(item: Pick<ReportItem, "level" | "code" | "lang" | "block_id">, index: number): string {
  return [item.level, index, item.code, item.lang ?? "-", item.block_id ?? "-"].join(".");
}

/** 본 "꼭 볼 것"의 수 — 보고를 읽지 않고도 센다(접어 둔 띠) */
export function countSeenMust(marks: ReadonlySet<string>): number {
  return [...marks].filter((id) => id.startsWith("must.")).length;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function parseSeen(text: string | null): ImportSeen {
  if (text === null) return NOTHING_SEEN;
  try {
    const parsed: unknown = JSON.parse(text);
    if (!isRecord(parsed)) return NOTHING_SEEN;
    const marks = Array.isArray(parsed.marks) ? parsed.marks.filter((id): id is string => typeof id === "string") : [];
    const versions: Partial<Record<DocLang, number>> = {};
    for (const lang of ["en", "ko"] as const) {
      const version = isRecord(parsed.versions) ? parsed.versions[lang] : undefined;
      if (typeof version === "number") versions[lang] = version;
    }
    return { marks: new Set(marks), versions };
  } catch {
    return NOTHING_SEEN; // 남이 쓴 열쇠와 겹쳤거나 깨졌다 — 다시 표시하고 다시 열면 바로 고쳐진다
  }
}

function readStored(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

/** 저장소가 막힌 브라우저면 이 화면에서만 기억한다 */
export function readImportSeen(key: string): ImportSeen {
  let text: string | null = null;
  try {
    text = window.localStorage.getItem(key);
  } catch {
    return kept.get(key)?.seen ?? NOTHING_SEEN;
  }
  const known = kept.get(key);
  if (known && known.text === text) return known.seen;
  const seen = parseSeen(text);
  kept.set(key, { text, seen });
  return seen;
}

function keep(key: string, seen: ImportSeen): void {
  const text = JSON.stringify({ marks: [...seen.marks], versions: seen.versions });
  try {
    window.localStorage.setItem(key, text);
    kept.set(key, { text, seen });
  } catch (error) {
    console.warn("import checks: could not be kept in this browser", { error: error instanceof Error || error instanceof DOMException ? error.name : typeof error });
    kept.set(key, { text: readStored(key), seen }); // 이 화면에서는 남는다
  }
  listeners.forEach((notify) => notify());
}

export function setImportCheck(key: string, id: string, isSeen: boolean): void {
  const { marks, versions } = readImportSeen(key);
  const next = new Set(marks);
  if (isSeen) next.add(id);
  else next.delete(id);
  keep(key, { marks: next, versions });
}

/** 이 사람이 그 언어의 원문을 이 version으로 보았다 — 편집 화면에서 열었거나, 제가 고친 글을 서버가 받았다 */
export function setSeenVersion(key: string, lang: DocLang, version: number): void {
  const { marks, versions } = readImportSeen(key);
  if (versions[lang] !== version) keep(key, { marks, versions: { ...versions, [lang]: version } });
}

/** 대조를 끝냈다 — 더는 볼 곳이 없다 */
export function forgetImportChecks(key: string): void {
  kept.delete(key);
  try {
    window.localStorage.removeItem(key);
  } catch {
    // 지우지 못해도 해는 없다 — 다른 들여오기는 다른 열쇠다
  }
  listeners.forEach((notify) => notify());
}

export function subscribeImportChecks(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** 시험이 비운다 */
export function forgetKeptImportChecks(): void {
  kept.clear();
}
