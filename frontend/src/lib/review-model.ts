// 검토 화면의 순수 판단 — 카드 거르기 · 수 세기 · 넣고 바꾸기, 제안의 낱말 비교, 마감까지 남은 날(KST 날짜끼리), 쓰던 의견(초안), 이름 · 부서 · 때를 화면 언어로. 누가 무엇을 할 수 있는지는 서버의 actions가 정한다.
import type { DocLang } from "./api-documents";
import type { ActiveRound, AnchorInput, CreateThreadInput, ReviewPerson, RoundView, ThreadView } from "./api-review";
import { formatTime } from "./documents-model";
import type { Lang } from "./i18n-messages";

/** 글자 — 서버 한도(의견 글 · 답글 · 제안 글) */
export const MAX_MESSAGE_LENGTH = 4000;

/** 카드가 부르는 쪽에 부탁하는 일 — 카드는 API를 모르고 검토 화면 · 편집 화면이 옮긴다(받기는 편집기의 저장이 먼저다). 거절 · 닫기의 body는 답글 칸에 쓰던 글.
 * 받기는 함께 받은 thread(누를 때 카드가 보이던 것)의 suggestion_text를 다듬지 않고 보낸다 — 다시 읽은 것으로 바꾸면 작성자가 읽지 않은 제안이 들어간다 */
export type ThreadRequest =
  | { type: "accept" | "unaccept" | "reopen" }
  | { type: "reject"; body: string }
  | { type: "resolve"; applied: boolean; body: string }
  | { type: "reply"; body: string }
  | { type: "edit"; messageId: number; body: string; suggestionText: string | null }
  | { type: "delete"; messageId: number };

// ── 카드 목록

export interface ThreadFilter {
  state: "open" | "all";
  personId: string | null; // 의견을 단 사람의 로그인 id, null = 모두
  blockId: string | null; // 고른 블록만, null = 모두
}

export function countOpen(threads: readonly ThreadView[]): number {
  return threads.filter((thread) => thread.state === "open").length;
}

/** 서버가 보낸 차례 그대로. keepIds(고른 카드 · 답글을 쓰던 카드)는 거르기에 걸려도 남긴다 — 다시 읽는 사이 남이 닫아도 쓰던 글이 사라지지 않게 */
export function filterThreads(threads: readonly ThreadView[], filter: ThreadFilter, keepIds: ReadonlySet<number>): ThreadView[] {
  return threads.filter(
    (thread) =>
      keepIds.has(thread.id) ||
      ((filter.state === "all" || thread.state === "open") &&
        (filter.personId === null || thread.created_by.login_id === filter.personId) &&
        (filter.blockId === null || thread.anchor.block_id === filter.blockId)),
  );
}

/** 사람 이름 자리에 적는 것의 문구 — 따라 고칠 것, 그 받기가 취소됐으면 되돌릴 일(서버의 is_undone). 사람이 단 의견이면 null */
export function getTaskKey({ kind, origin }: ThreadView): string | null {
  if (kind !== "follow_up") return null;
  return origin?.is_undone ? "review.undo-task" : "review.follow-up";
}

/** 의견을 단 사람들 — 나온 차례로 한 번씩 */
export function listThreadPeople(threads: readonly ThreadView[]): ReviewPerson[] {
  const people = new Map<string, ReviewPerson>();
  for (const { created_by: person } of threads) if (!people.has(person.login_id)) people.set(person.login_id, person);
  return [...people.values()];
}

// 서버 차례와 같게: 문서 전체 → 원문 차례(블록 줄 · 글 자리) → 낡은 것
function compareThreads(a: ThreadView, b: ThreadView): number {
  const rank = (thread: ThreadView) => ({ general: 0, ok: 1, stale: 2 })[thread.anchor.state];
  const line = (thread: ThreadView) => thread.anchor.block_line ?? Number.MAX_SAFE_INTEGER; // 문단이 사라진 의견은 맨 끝
  return rank(a) - rank(b) || line(a) - line(b) || (a.anchor.text_start ?? 0) - (b.anchor.text_start ?? 0);
}

/** 서버 답 하나를 목록에 — 있으면 그 자리에서 바꾸고, 새것이면 문서 차례에 넣는다(다시 읽은 목록이 곧 차례를 확정한다) */
export function placeThread(threads: readonly ThreadView[], thread: ThreadView): ThreadView[] {
  if (threads.some(({ id }) => id === thread.id)) return threads.map((current) => (current.id === thread.id ? thread : current));
  const next = threads.findIndex((current) => compareThreads(current, thread) > 0);
  const index = next === -1 ? threads.length : next;
  return [...threads.slice(0, index), thread, ...threads.slice(index)];
}

/** 미리보기의 누른 자리에 겹친 의견들 가운데 고를 것 — 짧게 고른 글부터, 이미 고른 것을 다시 누르면 다음 것 */
export function pickNextThread(hits: readonly ThreadView[], selectedId: number | null): ThreadView | null {
  const ordered = [...hits].sort((a, b) => a.quote.length - b.quote.length);
  const current = ordered.findIndex((thread) => thread.id === selectedId);
  return ordered[(current + 1) % ordered.length] ?? null;
}

// ── 카드에서 하던 일

/** 고치던 내 글 — 저장하거나 버릴 때까지 */
export interface MessageEdit {
  messageId: number;
  body: string;
  suggestion: string; // 고침 제안의 첫 글일 때만 쓴다
  isTouched: boolean; // 한 글자라도 고쳤다 — 고치기를 열기만 한 것은 잃을 것이 없다
}

/** 의견 카드 하나에서 하던 일. 카드가 아니라 unsent-work.ts가 든다 — 다시 읽거나 거르거나 다른 화면에 가 카드가 사라져도 쓰던 글과 보내는 중인 것이 남게 */
export interface CardWork {
  reply: string;
  edit: MessageEdit | null;
  isBusy: boolean; // 보내는 중 — 두 번 보내지 않게 단추 · 칸이 쉰다
  error: unknown; // 마지막 부탁이 안 된 까닭
}

export const NO_WORK: CardWork = { reply: "", edit: null, isBusy: false, error: null };

/** 사라지면 잃을 글이 있는가 */
export function hasUnsentText({ reply, edit }: CardWork): boolean {
  return reply.trim() !== "" || (edit?.isTouched ?? false);
}

/** 거르기에 걸려도 남길 카드인가 — 열어 둔 고치기 칸도 */
export function isCardInUse({ reply, edit, isBusy }: CardWork): boolean {
  return reply !== "" || edit !== null || isBusy;
}

/** 갈 곳을 잃은 글을 한 덩이로 — 복사할 수 있게 보인다 */
export function readUnsentText({ reply, edit }: CardWork): string {
  return [reply, edit?.isTouched ? edit.suggestion : "", edit?.isTouched ? edit.body : ""].filter((text) => text.trim() !== "").join("\n");
}

/** 의견의 본문인가 — 지우면 의견째 사라진다. 따라 고칠 것에는 본문이 없다(글은 모두 답글) */
export function isOpeningMessage(thread: ThreadView, messageId: number): boolean {
  return thread.kind !== "follow_up" && thread.messages[0]?.id === messageId;
}

/** 부탁이 된 뒤 카드에서 비울 것 — 함께 간 글은 더 들고 있을 까닭이 없다 */
export function clearSentWork(thread: ThreadView, request: ThreadRequest): Partial<CardWork> {
  switch (request.type) {
    case "reply":
      return { reply: "" };
    case "reject":
    case "resolve":
      return request.body ? { reply: "" } : {};
    case "edit":
      return { edit: null };
    case "delete":
      return isOpeningMessage(thread, request.messageId) ? { reply: "", edit: null } : {};
    default:
      return {};
  }
}

// ── 미리보기에 칠할 글

/** 칠할 글 — 블록 글 안의 자리(UTF-16). 그 자리의 글이 quote와 다르면(미리보기가 서버 원문보다 낡음) 칠하지 않는다 */
export interface TextMark {
  block_id: string;
  start: number;
  quote: string;
}

/** 고른 것 — 글 자리를 모르면(문단 전체 · 낡음) start가 null이고 블록만 가리킨다 */
export interface SelectedMark {
  block_id: string;
  start: number | null;
  quote: string;
}

/** 받은 제안의 자리에는 고른 글이 아니라 넣은 글이 있다 */
export function toTextMark({ state, anchor, quote, suggestion_text: suggestion }: ThreadView): TextMark | null {
  const text = state === "accepted" ? (suggestion ?? "").trim() : quote;
  if (anchor.state !== "ok" || anchor.block_id === null || anchor.text_start === null || text === "") return null;
  return { block_id: anchor.block_id, start: anchor.text_start, quote: text };
}

export function toSelectedMark(thread: ThreadView): SelectedMark | null {
  const { block_id: blockId } = thread.anchor;
  return toTextMark(thread) ?? (blockId === null ? null : { block_id: blockId, start: null, quote: thread.quote });
}

// ── 제안의 낱말 비교

export type DiffOp = "same" | "del" | "ins";
export interface DiffPiece {
  op: DiffOp;
  text: string;
}

const MAX_DIFF_CELLS = 1_000_000; // 바뀐 가운데 낱말 수의 곱 — 넘으면 통째로 지움 + 더함(카드마다 그리므로 수 ms 안에)

function splitWords(text: string): string[] {
  return text.match(/\s+|\S+/g) ?? [];
}

// 가장 긴 공통 낱말 줄(LCS) — 뒤에서부터 채운 표를 앞에서 따라간다. 갈리면 지움이 먼저
function diffMiddle(before: readonly string[], after: readonly string[]): DiffPiece[] {
  if (before.length * after.length > MAX_DIFF_CELLS) {
    return [
      { op: "del", text: before.join("") },
      { op: "ins", text: after.join("") },
    ];
  }
  const width = after.length + 1;
  const lengths = new Uint16Array((before.length + 1) * width); // 낱말은 한쪽 4,000개까지(서버 한도)
  for (let i = before.length - 1; i >= 0; i -= 1) {
    for (let j = after.length - 1; j >= 0; j -= 1) {
      lengths[i * width + j] =
        before[i] === after[j] ? lengths[(i + 1) * width + j + 1] + 1 : Math.max(lengths[(i + 1) * width + j], lengths[i * width + j + 1]);
    }
  }
  const pieces: DiffPiece[] = [];
  let i = 0;
  let j = 0;
  while (i < before.length || j < after.length) {
    if (i < before.length && j < after.length && before[i] === after[j]) {
      pieces.push({ op: "same", text: before[i] });
      i += 1;
      j += 1;
    } else if (j >= after.length || (i < before.length && lengths[(i + 1) * width + j] >= lengths[i * width + j + 1])) {
      pieces.push({ op: "del", text: before[i] });
      i += 1;
    } else {
      pieces.push({ op: "ins", text: after[j] });
      j += 1;
    }
  }
  return pieces;
}

// 이어진 바뀜을 지움 하나 + 더함 하나로 모은다. 바뀐 낱말 사이의 빈칸은 바뀜에 넣는다("a b" → "x y"가 넷으로 쪼개지지 않게)
function mergePieces(pieces: readonly DiffPiece[]): DiffPiece[] {
  const merged: DiffPiece[] = [];
  let del = "";
  let ins = "";
  function flush(): void {
    if (del) merged.push({ op: "del", text: del });
    if (ins) merged.push({ op: "ins", text: ins });
    del = "";
    ins = "";
  }
  pieces.forEach((piece, index) => {
    if (piece.op === "del") del += piece.text;
    else if (piece.op === "ins") ins += piece.text;
    else if ((del || ins) && piece.text.trim() === "" && index + 1 < pieces.length && pieces[index + 1].op !== "same") {
      del += piece.text;
      ins += piece.text;
    } else {
      flush();
      const last = merged.at(-1);
      if (last?.op === "same") last.text += piece.text;
      else merged.push({ ...piece });
    }
  });
  flush();
  return merged;
}

/** 고른 글 → 제안 글의 낱말 비교. same + del을 이으면 고른 글, same + ins를 이으면 제안 글 */
export function diffWords(before: string, after: string): DiffPiece[] {
  const old = splitWords(before);
  const next = splitWords(after);
  let head = 0;
  while (head < old.length && head < next.length && old[head] === next[head]) head += 1;
  let tail = 0;
  while (tail < old.length - head && tail < next.length - head && old[old.length - 1 - tail] === next[next.length - 1 - tail]) tail += 1;
  const keep = (words: readonly string[]): DiffPiece[] => (words.length > 0 ? [{ op: "same", text: words.join("") }] : []);
  return mergePieces([
    ...keep(old.slice(0, head)),
    ...diffMiddle(old.slice(head, old.length - tail), next.slice(head, next.length - tail)),
    ...keep(old.slice(old.length - tail)),
  ]);
}

// ── 쓰던 의견

export interface ComposeDraft {
  turn: number; // 몇 번째로 시작한 것인가 — 같은 자리를 다시 골라도 쓰기 칸에 새로 포커스가 가게
  kind: "comment" | "suggestion";
  anchor: AnchorInput | null; // null = 문서 전체 의견
  body: string;
  suggestion: string; // 의견을 쓰는 동안에도 둔다 — 고침 제안으로 돌아오면 이어 쓴다
}

/** 제안 칸은 한 줄 — 제안은 문단 안의 글을 바꾸므로 줄바꿈 · 칸 구분은 빈칸으로 */
export function toSingleLine(text: string): string {
  return text.replace(/\r?\n|[\r\t]/g, " ");
}

// 제안 칸은 고른 글로 채워 두므로, 그것과 다르면 사람이 고친 것이다
function isSuggestionTouched({ anchor, suggestion }: ComposeDraft): boolean {
  return suggestion !== toSingleLine(anchor?.quote ?? "");
}

/** 고른 글로 새 초안을. 쓰던 것이 있으면 글을 이어받는다 — 문서가 바뀌어 다시 고를 때 쓰던 글을 잃지 않게. 제안 칸은 사람이 고쳤을 때만 이어받고 아니면 새로 고른 글로 채운다 */
export function buildDraft(previous: ComposeDraft | null, kind: ComposeDraft["kind"], anchor: AnchorInput | null): ComposeDraft {
  const suggestion = previous !== null && isSuggestionTouched(previous) ? previous.suggestion : toSingleLine(anchor?.quote ?? "");
  return { turn: (previous?.turn ?? 0) + 1, kind, anchor, body: previous?.body ?? "", suggestion };
}

/** 보낼 꼴 — 앞뒤 빈칸은 빼고, 의견이면 제안 글이 없다 */
export function buildThreadInput(lang: DocLang, { kind, anchor, body, suggestion }: ComposeDraft): CreateThreadInput {
  return { lang, kind, anchor, suggestion_text: kind === "suggestion" ? suggestion.trim() : null, body: body.trim() };
}

/** 떠나면 잃을 글이 있는가 — 고르기만 한 것은 아니다 */
export function hasTypedDraft(draft: ComposeDraft): boolean {
  return draft.body.trim() !== "" || isSuggestionTouched(draft);
}

/** 보낼 수 있는가 — 의견은 글이, 제안은 고른 글과 다른 글이 있어야 한다(비우면 지우자는 제안) */
export function canSubmitDraft(kind: ComposeDraft["kind"], quote: string, body: string, suggestion: string): boolean {
  return kind === "comment" ? body.trim() !== "" : suggestion.trim() !== toSingleLine(quote);
}

// ── 차수 · 마감

/** 지금 차수 — 초안이나 열린 것은 판에 하나뿐이다 */
export function pickActiveRound(rounds: readonly RoundView[]): (RoundView & ActiveRound) | null {
  return rounds.find((round): round is RoundView & ActiveRound => round.state !== "closed") ?? null;
}

const KST_OFFSET_MS = 9 * 60 * 60 * 1000; // 서머타임이 없어 늘 +09:00
const DAY_MS = 24 * 60 * 60 * 1000;

/** 그 순간의 KST 날짜(YYYY-MM-DD) — 브라우저 시간대와 상관없이 */
export function toKstDate(time: number): string {
  return new Date(time + KST_OFFSET_MS).toISOString().slice(0, 10);
}

/** 마감까지 남은 날 — 날짜끼리 뺀다. 오늘이면 0, 지났으면 음수 */
export function countDaysLeft(dueOn: string, today: string): number {
  return (Date.parse(dueOn) - Date.parse(today)) / DAY_MS; // 날짜만 적은 글은 둘 다 UTC 자정이라 나눗셈이 떨어진다
}

/** 칩에 쓰는 짧은 날짜 — 올해면 12-30, 다른 해면 2027-01-05 */
export function formatShortDate(date: string, today: string): string {
  return date.slice(0, 4) === today.slice(0, 4) ? date.slice(5) : date;
}

/** 남은 날의 문구 — 영어는 하루와 여러 날이 갈린다 */
export function describeDaysLeft(daysLeft: number): { key: string; args: { n: number } } {
  const n = Math.abs(daysLeft);
  const key = daysLeft === 0 ? "review.due-today" : daysLeft > 0 ? "review.days-left" : "review.days-over";
  return { key: n === 1 ? `${key}-1` : key, args: { n } };
}

// ── 화면 언어로

export function displayDepartmentForLang(person: Pick<ReviewPerson, "department" | "korean_dept">, lang: Lang): string {
  return lang === "ko" ? person.korean_dept || person.department : person.department || person.korean_dept;
}

/** 카드의 때 — 오늘은 시각만, 다른 날은 날짜만(온전한 때는 툴팁에) */
export function formatThreadTime(iso: string, lang: Lang, today: string): string {
  const date = toKstDate(Date.parse(iso));
  return date === today ? formatTime(iso, lang) : formatShortDate(date, today);
}

/** 검토 화면의 언어 — 주소가 고른 언어, 없으면 화면 언어, 그것도 판에 없으면 첫 원문 */
export function pickReviewLang(langs: readonly DocLang[], requested: string | null, uiLang: Lang): DocLang | null {
  return langs.find((lang) => lang === requested) ?? langs.find((lang) => lang === uiLang) ?? langs[0] ?? null;
}

/** threadId가 있으면 그 의견을 고른 채로 연다 */
export function buildReviewHref(documentId: number | string, revisionId: number, lang?: DocLang, threadId?: number): string {
  const query = new URLSearchParams();
  if (lang) query.set("lang", lang);
  if (threadId !== undefined) query.set("thread", String(threadId));
  const text = query.toString();
  return `/documents/${documentId}/revisions/${revisionId}/review${text ? `?${text}` : ""}`;
}
