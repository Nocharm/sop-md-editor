// 확인 목록의 "봄" 표시 — 이 브라우저에만(localStorage) 둔다. 며칠에 걸쳐 대조하니 탭에 두면 다음 날 사라지고, 서버에 두면 남이 본 것과 섞인다.
// 열쇠는 들여오기와 로그인한 사람마다 하나. 문서 글은 담지 않는다 — 보고의 단계 · 순번 · 코드 · 표지만(보고는 만들 때의 것이라 순번이 바뀌지 않는다).
import type { ReportItem } from "./api-imports";

const KEY_PREFIX = "smde.importChecks.1."; // 담는 꼴을 바꾸면 번호를 올린다
const NOTHING: ReadonlySet<string> = new Set();

const kept = new Map<string, { text: string | null; seen: ReadonlySet<string> }>(); // 저장소의 글이 그대로면 같은 Set — useSyncExternalStore가 이것으로 다시 그릴지 정한다
const listeners = new Set<() => void>();

export function buildChecksKey(loginId: string, importId: number): string {
  return `${KEY_PREFIX}${loginId}.${importId}`;
}

export function buildCheckId(item: Pick<ReportItem, "level" | "code" | "lang" | "block_id">, index: number): string {
  return [item.level, index, item.code, item.lang ?? "-", item.block_id ?? "-"].join(".");
}

/** 본 "꼭 볼 것"의 수 — 보고를 읽지 않고도 센다(접어 둔 띠) */
export function countSeenMust(seen: ReadonlySet<string>): number {
  return [...seen].filter((id) => id.startsWith("must.")).length;
}

function parseSeen(text: string | null): ReadonlySet<string> {
  if (text === null) return NOTHING;
  try {
    const parsed: unknown = JSON.parse(text);
    return new Set(Array.isArray(parsed) ? parsed.filter((id): id is string => typeof id === "string") : []);
  } catch {
    return NOTHING; // 남이 쓴 열쇠와 겹쳤거나 깨졌다 — 다시 표시하면 바로 고쳐진다
  }
}

/** 저장소가 막힌 브라우저면 이 화면에서만 기억한다 */
export function readImportChecks(key: string): ReadonlySet<string> {
  let text: string | null = null;
  try {
    text = window.localStorage.getItem(key);
  } catch {
    return kept.get(key)?.seen ?? NOTHING;
  }
  const known = kept.get(key);
  if (known && known.text === text) return known.seen;
  const seen = parseSeen(text);
  kept.set(key, { text, seen });
  return seen;
}

export function setImportCheck(key: string, id: string, isSeen: boolean): void {
  const seen = new Set(readImportChecks(key));
  if (isSeen) seen.add(id);
  else seen.delete(id);
  const text = JSON.stringify([...seen]);
  try {
    window.localStorage.setItem(key, text);
    kept.set(key, { text, seen });
  } catch (error) {
    console.warn("import checks: could not be kept in this browser", { error: error instanceof Error || error instanceof DOMException ? error.name : typeof error });
    kept.set(key, { text: readStored(key), seen }); // 이 화면에서는 표시가 남는다
  }
  listeners.forEach((notify) => notify());
}

function readStored(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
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
