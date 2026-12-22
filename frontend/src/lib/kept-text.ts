// 다시 로그인하기 전 친 글 — 탭 하나의 sessionStorage에 사람 · 판 · 언어마다 한 벌(tab-storage.ts). 같은 사람이 돌아온 편집 화면에서 서버 글과 다르면 복사하도록 보인다.
// 편집기에는 넣지 않는다 — 서버 글이 기준이고, 그 사이 남이 고쳤을 수 있다.
import type { DocLang } from "./api-documents";
import { buildOwnedKey, removeOthersInTab } from "./tab-storage";

const KEY_PREFIX = "smde.keptText.";

export function buildKeptTextKey(loginId: string, revisionId: number, lang: DocLang): string {
  return buildOwnedKey(KEY_PREFIX, loginId, revisionId, lang);
}

/** loginId가 이 탭에 로그인했다 — 다른 사람이 친 글을 지운다. 같은 사람이 다시 로그인한 것이면(세션이 끝난 뒤) 그대로 남는다 */
export function forgetOthersText(loginId: string): void {
  removeOthersInTab(KEY_PREFIX, KEY_PREFIX, loginId);
}

/** 보일 남긴 글 — 서버 글과 같으면 이미 서버에 있어 보일 것이 없다 */
export function pickOfferedText(kept: string | null, serverText: string): string | null {
  return kept !== null && kept !== serverText ? kept : null;
}
