// 미리보기 화면에서 사람이 친 것 — 머리 칸의 고침 · 고르기와 아직 적용하지 않은 아이콘 고름. 들여오기마다 이 탭(sessionStorage)에 남겨 화면을 떠났다 돌아와도 · 새로 고쳐도 살아 있고,
// 있으면 창을 닫을 때 브라우저가 묻는다(use-leave-warning). 보내지 않은 검토 글(unsent-work.ts)과 같은 방식: 모듈이 들고 탭에도 둔다.
// 열쇠는 `<머리><로그인 id>.<들여오기 id>.ko` — 판 id · 언어 꼴(buildOwnedKey)을 빌려 같은 탭의 다른 사람 것을 지우는 길(removeOthersInTab)을 그대로 쓴다. 끝의 ko에는 뜻이 없다.
import type { IconDraft, MetaEdits } from "./import-model";
import { buildOwnedKey, keepInTab, listOwnKeys, readInTab, removeInTab, removeOthersInTab } from "./tab-storage";

const KEY_ROOT = "smde.importDraft.";
const KEY_PREFIX = `${KEY_ROOT}1.`; // 남기는 꼴을 바꾸면 번호를 올린다

export interface ImportDraft {
  edits: MetaEdits;
  icons: Record<string, IconDraft>; // 적용하지 않은 아이콘 고름 — 적용하면 지운다
}

export const EMPTY_IMPORT_DRAFT: ImportDraft = { edits: { kind: null, deptCode: null, createdLang: null, isLinked: null, head: {} }, icons: {} };

const drafts = new Map<string, ImportDraft>();
const listeners = new Set<() => void>();

export function buildImportDraftKey(loginId: string, importId: number): string {
  return buildOwnedKey(KEY_PREFIX, loginId, importId, "ko");
}

function hasTyped({ edits, icons }: ImportDraft): boolean {
  const headTyped = Object.values(edits.head).some((fields) => Object.keys(fields ?? {}).length > 0);
  return headTyped || edits.kind !== null || edits.deptCode !== null || edits.createdLang !== null || edits.isLinked !== null || Object.keys(icons).length > 0;
}

function restoreDraft(key: string): ImportDraft {
  const text = readInTab(key);
  if (text === null) return EMPTY_IMPORT_DRAFT;
  try {
    const parsed = JSON.parse(text) as Partial<ImportDraft>;
    return { edits: { ...EMPTY_IMPORT_DRAFT.edits, ...parsed.edits }, icons: parsed.icons ?? {} };
  } catch (error) {
    // 읽을 수 없는 글이 남아 있으면 열 때마다 화면이 깨진다
    console.warn("import draft: what this tab kept could not be read", { error: error instanceof Error ? error.name : typeof error });
    removeInTab(key);
    return EMPTY_IMPORT_DRAFT;
  }
}

/** 바뀌지 않았으면 같은 객체 — useSyncExternalStore가 이것으로 다시 그릴지 정한다 */
export function readImportDraft(key: string): ImportDraft {
  const known = drafts.get(key);
  if (known) return known;
  const restored = restoreDraft(key);
  drafts.set(key, restored);
  return restored;
}

export function updateImportDraft(key: string, change: (draft: ImportDraft) => ImportDraft): void {
  const next = change(readImportDraft(key));
  drafts.set(key, next);
  if (hasTyped(next)) keepInTab(key, JSON.stringify(next)); // 못 남겨도 이 모듈이 들고 있어 앱 안에서는 남는다 — 창을 닫을 때는 인증 층이 묻는다
  else removeInTab(key);
  listeners.forEach((notify) => notify());
}

/** 만들었거나 버렸다 — 더는 쓸 곳이 없다 */
export function forgetImportDraft(key: string): void {
  drafts.delete(key);
  removeInTab(key);
  listeners.forEach((notify) => notify());
}

export function subscribeImportDrafts(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** loginId가 이 탭에 남긴 미리보기 입력이 있나 — 창을 닫을 때 묻는 데 쓴다 */
export function hasImportDraft(loginId: string): boolean {
  const keys = new Set([...listOwnKeys(KEY_PREFIX, loginId), ...[...drafts.keys()].filter((key) => key.startsWith(`${KEY_PREFIX}${loginId}.`))]);
  return [...keys].some((key) => hasTyped(readImportDraft(key)));
}

/** 이 탭에 로그인한 사람이 바뀌었다 — 앞사람이 친 것을 지운다(주인을 모르는 옛 꼴도) */
export function forgetOthersImportDrafts(loginId: string): void {
  removeOthersInTab(KEY_ROOT, KEY_PREFIX, loginId);
  for (const key of [...drafts.keys()]) if (!key.startsWith(`${KEY_PREFIX}${loginId}.`)) drafts.delete(key);
  listeners.forEach((notify) => notify());
}

/** 시험이 비운다 */
export function forgetImportDrafts(): void {
  drafts.clear();
}
