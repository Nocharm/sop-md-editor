// 보내지 않은 검토 글 — 새 의견 초안과 카드마다 하던 일(쓰던 답글 · 고치던 글 · 보내는 중 · 안 된 까닭)을 사람 · 판 · 언어마다 한 벌. 검토 화면과 편집 화면이 같은 것을 본다.
// 화면이 아니라 이 모듈이 든다 — 앱 안의 다른 화면(짝 보기 · 문서 목록)에 다녀와도 남고, 보내는 사이 떠나도 답이 오면 비워진다(돌아와 또 보내지 않게).
// 쓴 글은 이 탭의 sessionStorage에도 둬 새로 고침 · 다시 로그인 뒤에 되살린다. 보냈거나 버렸으면 지우고, 같은 탭에 다른 사람이 로그인하면 앞사람의 것을 지운다(forgetOthersWork).
import type { DocLang } from "./api-documents";
import { keepInTab, listTabKeys, readInTab, removeInTab } from "./kept-text";
import { hasTypedDraft, hasUnsentText, NO_WORK, type CardWork, type ComposeDraft } from "./review-model";

const KEY_ROOT = "smde.unsentReview.";
const KEY_PREFIX = `${KEY_ROOT}1.`; // 남기는 꼴(KeptWork)을 바꾸면 번호를 올린다 — 배포 뒤 새로 고친 탭에는 옛 꼴이 남아 있다
const OWNER_RE = /^(.+)\.\d+\.(?:en|ko)$/; // 머리를 뗀 열쇠에서 로그인 아이디(점이 들 수 있다)
const LANGS: readonly DocLang[] = ["en", "ko"];

/** 새 의견 쓰기 */
export interface ComposeState {
  draft: ComposeDraft | null;
  isBusy: boolean; // 보내는 중 — 그동안은 새로 시작하지 못하게 부르는 쪽이 도구를 끈다
  error: unknown; // 실패해도 쓰던 글은 초안에 남는다
}

export interface UnsentWork {
  compose: ComposeState;
  cards: Readonly<Record<number, CardWork>>; // 의견 id → 하던 일. 없으면 하던 일이 없다
}

/** 탭에 남기는 것 — 사람이 쓴 글만. 보내는 중 · 까닭은 새로 고치면 뜻이 없다 */
interface KeptWork {
  draft: ComposeDraft | null;
  cards: Record<string, Pick<CardWork, "reply" | "edit">>;
}

export const NO_COMPOSE: ComposeState = { draft: null, isBusy: false, error: null };
export const NO_UNSENT_WORK: UnsentWork = { compose: NO_COMPOSE, cards: {} };

const works = new Map<string, UnsentWork>(); // sessionStorage와 같은 열쇠
const listeners = new Set<() => void>();

/** 한 벌의 열쇠 — 로그인 아이디까지 넣는다. 같은 탭에서 다른 사람이 로그인해도 앞사람이 쓰다 만 글을 보지 않게 */
export function buildUnsentKey(loginId: string, revisionId: number, lang: DocLang): string {
  return `${KEY_PREFIX}${loginId}.${revisionId}.${lang}`;
}

function readOwner(key: string): string | null {
  return key.startsWith(KEY_PREFIX) ? (OWNER_RE.exec(key.slice(KEY_PREFIX.length))?.[1] ?? null) : null;
}

function pickTyped({ compose: { draft }, cards }: UnsentWork): KeptWork | null {
  const typedCards = Object.entries(cards).flatMap(([id, card]) => (hasUnsentText(card) ? [[id, { reply: card.reply, edit: card.edit }] as const] : []));
  const typedDraft = draft !== null && hasTypedDraft(draft) ? draft : null;
  return typedDraft === null && typedCards.length === 0 ? null : { draft: typedDraft, cards: Object.fromEntries(typedCards) };
}

function restoreWork(key: string): UnsentWork {
  const text = readInTab(key);
  if (text === null) return NO_UNSENT_WORK;
  try {
    const { draft, cards } = JSON.parse(text) as KeptWork;
    return {
      compose: { ...NO_COMPOSE, draft },
      cards: Object.fromEntries(Object.entries(cards).map(([id, typed]) => [id, { ...NO_WORK, ...typed }])),
    };
  } catch (error) {
    // 읽을 수 없는 글이 남아 있으면 열 때마다 화면이 깨진다
    console.warn("unsent work: what this tab kept could not be read", { error: error instanceof Error ? error.name : typeof error });
    removeInTab(key);
    return NO_UNSENT_WORK;
  }
}

/** 바뀌지 않았으면 같은 객체 — useSyncExternalStore가 이것으로 다시 그릴지 정한다 */
export function readUnsentWork(key: string): UnsentWork {
  const known = works.get(key);
  if (known) return known;
  const restored = restoreWork(key);
  works.set(key, restored);
  return restored;
}

export function updateUnsentWork(key: string, change: (work: UnsentWork) => UnsentWork): void {
  const next = change(readUnsentWork(key));
  works.set(key, next);
  const typed = pickTyped(next);
  if (typed) keepInTab(key, JSON.stringify(typed)); // 못 남겨도 이 모듈이 들고 있어 앱 안에서는 남는다 — 창을 닫을 때는 화면이 묻는다
  else removeInTab(key);
  listeners.forEach((notify) => notify());
}

export function subscribeUnsentWork(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** 사라지면 잃을 글이 있는가 */
export function hasTypedWork(work: UnsentWork): boolean {
  return pickTyped(work) !== null;
}

/** 그 판의 어느 언어에든 — 보고 있지 않은 언어에 쓰던 글도 창을 닫으면 사라진다 */
export function hasUnsentWork(loginId: string, revisionId: number): boolean {
  return LANGS.some((lang) => hasTypedWork(readUnsentWork(buildUnsentKey(loginId, revisionId, lang))));
}

/** 다시 연 화면에 지난번에 본 거절을 남기지 않는다. 보내지 못한 글이 있는 카드의 까닭은 둔다 — 그 글이 왜 아직 여기 있는지 말해 준다 */
export function forgetSeenRefusals(key: string): void {
  const isSeen = (card: CardWork) => card.error !== null && !hasUnsentText(card);
  if (!Object.values(readUnsentWork(key).cards).some(isSeen)) return;
  updateUnsentWork(key, ({ compose, cards }) => ({
    compose,
    cards: Object.fromEntries(Object.entries(cards).map(([id, card]) => [id, isSeen(card) ? { ...card, error: null } : card])),
  }));
}

/** loginId가 이 탭에 로그인했다 — 다른 사람이 쓰다 만 글을 지운다. 같은 사람이 다시 로그인한 것이면(세션이 끝난 뒤) 그대로 남는다 */
export function forgetOthersWork(loginId: string): void {
  const isOthers = (key: string) => key.startsWith(KEY_ROOT) && readOwner(key) !== loginId;
  listTabKeys().filter(isOthers).forEach(removeInTab);
  [...works.keys()].filter(isOthers).forEach((key) => works.delete(key));
}

/** 새로 고친 것처럼 — 이 모듈이 든 것만 잊는다(탭에 남긴 글은 그대로). 시험에서만 부른다 */
export function forgetUnsentWork(): void {
  works.clear();
}
