// 짝 보기의 순수 계산 — 살펴볼 행 오가기, AI 초안의 다음 것 · 장 묶음 · 행마다의 사정(PairView), 행에 다는 알림(서버가 건너뜀 · 다시 읽어 보니 글이 바뀜), 서버 답을 목록에. 무엇이 어긋났고 초안이고 만들 수 있는지는 서버(app/pairs · app/ai)가 정했고 여기는 고르고 세기만 한다.
import { listWorkingBlocks, type AiRun } from "./ai-run-model";
import type { AiState, DraftAction, DraftFailure, SeenBlock, SettleDraftsResult } from "./api-ai";
import type { DocLang } from "./api-documents";
import type { PairRow, PairsResult } from "./api-pairs";
import { LANG_ORDER, orderLangs } from "./lang-switch-model";

/** 행 · 글쇠가 화면에 부탁하는 일 — 행은 API를 모르고 짝 보기 화면이 옮긴다 */
export type PairRequest =
  | { type: "select"; blockId: string }
  | { type: "move"; blockId: string } // 글쇠로 옮겨 감 — 고르고 포커스 · 굴림까지
  | { type: "follow"; blockId: string } // 글 안의 링크를 눌렀다 — 가리킨 문단의 행으로, 그 행이 없으면 그대로
  | { type: "open"; blockId: string; lang: DocLang } // 칸을 두 번 누름 — 그 언어 편집 화면의 그 자리로
  | { type: "make"; blockId: string; lang: DocLang }
  | { type: "confirm"; blockId: string; lang: DocLang | null; isMovingOn: boolean; pressedAt: number } // lang이 없으면 그 행의 초안 모두, pressedAt은 누른 사건의 timeStamp
  | { type: "ask-discard"; blockId: string; lang: DocLang }
  | { type: "ask-chapter"; blockId: string }
  | { type: "answer"; isYes: boolean }
  | { type: "dismiss"; blockId: string; checkId: number; isDismissed: boolean }; // 의심을 "문제없음"으로 닫거나 되돌린다

/** 아직 아무도 확인하지 않은 AI 초안이 있는 행 — 누가 쓸 수 있는지와 상관없이 */
export function hasDraft(row: PairRow): boolean {
  return LANG_ORDER.some((lang) => row[lang]?.is_draft);
}

/** 닫지 않은 AI 의심이 선 행 — 닫은 의심은 되돌릴 수 있게 행에 남아도 살펴볼 것이 아니다 */
export function hasOpenSuspect(row: PairRow): boolean {
  return row.suspect !== null && row.suspect.dismissed_by === null;
}

/** 살펴볼 행인가 — 검사가 붙었거나, 아직 아무도 확인하지 않은 AI 초안이거나, 닫지 않은 의심 */
function needsLook(row: PairRow): boolean {
  return row.issues.length > 0 || hasDraft(row) || hasOpenSuspect(row);
}

/** 살펴볼 행의 색인(위에서 아래) */
export function listMismatchRows(rows: readonly PairRow[]): number[] {
  const indexes: number[] = [];
  rows.forEach((row, index) => {
    if (needsLook(row)) indexes.push(index);
  });
  return indexes;
}

/** 지금 행(없으면 null)에서 방향대로 다음 살펴볼 행의 색인. 끝에서 처음으로 돌지 않고 더 없으면 null */
export function stepMismatch(rows: readonly PairRow[], current: number | null, direction: 1 | -1): number | null {
  const indexes = listMismatchRows(rows);
  if (direction === 1) return indexes.find((index) => current === null || index > current) ?? null;
  const before = indexes.filter((index) => current === null || index < current);
  return before.length > 0 ? before[before.length - 1] : null;
}

// ── 번역 확인

const SKIP_ORDER: readonly string[] = ["missing", "same_text", "other_kind", "other_shape", "draft", "too_long"];

/** 물을 수 없어 뺀 짝 — 까닭마다 수, 수가 0인 것은 뺀다. 아는 까닭은 정한 차례로, 서버가 먼저 더한 까닭은 그 뒤에 코드 이름으로 */
export function listSkipped(state: AiState | null): { reason: string; count: number }[] {
  const entries = Object.entries(state?.check.skipped ?? {}).filter(([, count]) => count > 0);
  const rank = (reason: string) => (SKIP_ORDER.includes(reason) ? SKIP_ORDER.indexOf(reason) : SKIP_ORDER.length);
  return entries.map(([reason, count]) => ({ reason, count })).sort((a, b) => rank(a.reason) - rank(b.reason) || a.reason.localeCompare(b.reason));
}

// ── AI 초안

const PARTNER_LANG: Readonly<Record<DocLang, DocLang>> = { en: "ko", ko: "en" };

/** 확인하거나 버릴 초안 하나 — 두 해시는 누른(물은) 때 화면에 나란히 있던 글의 것 */
export interface DraftTarget extends SeenBlock {
  lang: DocLang;
}

export type AskTrigger = "chapter" | `discard-${DocLang}`;

/** 묻고 있는 일 — targets는 물을 때 화면에 있던 것 그대로다(두 글의 해시까지). 묻는 사이 들어온 초안이나 바뀐 글을 읽지 않은 채 함께 확인하지 않게 */
export interface PairAsk {
  blockId: string; // 물음을 보이는 행
  trigger: AskTrigger; // 물은 단추(data-asks) — 취소하면 포커스를 그리로 돌린다
  action: DraftAction;
  targets: DraftTarget[];
  changedCount: number; // targets 가운데 방금 글이 바뀐 것 — 장을 물을 때 적는다
}

/** 이 행에서 내가 확인하거나 버릴 초안 — 두 쪽 모두 초안일 수도 있다 */
export function listRowDrafts(row: PairRow, writable: readonly DocLang[]): DraftTarget[] {
  return writable.flatMap((lang) => {
    const side = row[lang];
    return side?.is_draft ? [{ lang, block_id: row.block_id, hash: side.hash, partner_hash: row[PARTNER_LANG[lang]]?.hash ?? null }] : [];
  });
}

/** 행에 알릴 까닭 — 글이 바뀐 언어(둘 다면 both), 또는 글은 그대로인데 서버가 건너뜀: 이미 확인됨(confirmed) · 할 수 없음(kept). 문구는 pairs.ai.changed-row.<까닭> */
export type ChangedReason = DocLang | "both" | "confirmed" | "kept";

/** 행에 단 알림 — 거둔 것은 reason이 null이고 때만 남는다 */
export interface RowNotice {
  reason: ChangedReason | null;
  at: number; // 달거나 거둔 때 — 누른 사건의 timeStamp와 같은 시계
}

export const NO_NOTICES: ReadonlyMap<string, RowNotice> = new Map();

export const CONFIRM_HOLD_MS = 400; // 포커스가 오거나 알림이 뜨고 걷힌 뒤 확인을 듣지 않는 때 — 줄이면 잇달아 친 것이 읽지 않은 초안을 확인한다

/** 읽은 글이 이제 다르다는 알림인가 — 나머지 까닭은 글이 그대로다 */
function isTextChange(reason: ChangedReason | null): boolean {
  return reason === "en" || reason === "ko" || reason === "both";
}

/** 확인을 누르면 — wait: 알림이 방금 뜨거나 걷혀 듣지 않는다(알림도 그대로) · clear: 글이 바뀌었다는 알림을 거두기만 한다 — 그것을 본 사람이 다시 눌러야 확인이다 · confirm */
export function judgeConfirm(notice: RowNotice | undefined, pressedAt: number): "wait" | "clear" | "confirm" {
  if (notice === undefined) return "confirm";
  if (pressedAt - notice.at < CONFIRM_HOLD_MS) return "wait";
  return isTextChange(notice.reason) ? "clear" : "confirm";
}

/** 확인하려는 것 가운데 글이 바뀌었는데 아직 거두지 않은 것 */
export function countChanged(targets: readonly DraftTarget[], notices: ReadonlyMap<string, RowNotice>): number {
  return targets.filter(({ block_id: blockId }) => isTextChange(notices.get(blockId)?.reason ?? null)).length;
}

function explainOne({ lang, hash, partner_hash: partnerHash }: DraftTarget, row: PairRow | undefined): ChangedReason {
  const partner = PARTNER_LANG[lang];
  const isMineChanged = row?.[lang]?.hash !== hash;
  const isPartnerChanged = (row?.[partner]?.hash ?? null) !== partnerHash;
  if (isMineChanged && isPartnerChanged) return "both";
  if (isMineChanged) return lang;
  if (isPartnerChanged) return partner;
  return row?.[lang]?.is_draft ? "kept" : "confirmed";
}

/** 건너뛴 블록마다 까닭 — 보낸 두 해시를 답의 지금 행과 견준다. 원문이 바뀐 것을 언어로 말하지 않으면 그대로인 초안만 다시 보고 확인한다 */
export function explainChanged(targets: readonly DraftTarget[], { rows, changed }: Pick<SettleDraftsResult, "rows" | "changed">): Map<string, ChangedReason> {
  const byId = indexRows(rows);
  const skipped = new Set(changed);
  return new Map(targets.filter((target) => skipped.has(target.block_id)).map((target) => [target.block_id, explainOne(target, byId.get(target.block_id))]));
}

/** from 아래의 다음 초안 행(from이 없으면 맨 위부터) — 끝에서 처음으로 돌지 않는다. settling은 지금 보내는 중인 블록 */
export function findNextDraft(rows: readonly PairRow[], from: string | null, writable: readonly DocLang[], settling: ReadonlySet<string>): string | null {
  const start = from === null ? 0 : rows.findIndex((row) => row.block_id === from) + 1;
  return rows.slice(start).find((row) => !settling.has(row.block_id) && listRowDrafts(row, writable).length > 0)?.block_id ?? null;
}

export type MakeState = "ready" | "blocked" | "making"; // 누를 수 있다 · 다른 것을 돌리는 중 · 이 행을 만드는 중

/** 행 하나에 얹는 AI 일의 사정 — 글 · 수 · 참거짓이거나 그대로인 객체뿐이라, 사정이 그대로인 행은 memo가 다시 그리지 않는다 */
export interface RowWork {
  makeLang: DocLang | null; // "AI 초안"을 만들 수 있는 쪽 — 없으면 null
  makeState: MakeState;
  failure: DraftFailure | null; // 만들지 못한 까닭 — 아직 만들 수 있는 동안만
  isSettling: boolean; // 확인 · 버리기의 답을 기다린다
  changed: ChangedReason | null; // 알림 — 서버가 건너뛴 것은 다른 탭에서 확인해 이제 초안이 아닌 행에도
  chapterDrafts: number; // 이 행이 장 제목이면 그 장에서 내가 확인할 초안 수
  ask: PairAsk | null;
  confirmed: readonly DocLang[]; // 이 화면에서 방금 확인한 쪽 — 초안의 자리에 "확인함"을 남겨 글이 다시 흐르지 않게
  canDismiss: boolean; // 문제없음을 누르고 되돌릴 수 있다(서버 can_check) — AI가 꺼져도
  isClosing: boolean; // 이 행의 의심을 닫거나 되돌리는 답을 기다린다
}

/** 못 만든 것 하나 — 목록에서 그 행으로 간다 */
export interface FailedRow {
  row: PairRow;
  lang: DocLang;
  reason: DraftFailure;
}

export interface PairView {
  writable: readonly DocLang[]; // 확인 · 버리기를 할 수 있는 언어(영어 먼저)
  works: RowWork[]; // rows와 같은 차례
  chapters: ReadonlyMap<string, DraftTarget[]>; // 장 제목의 표지 → 그 장에서 내가 확인할 초안
  draftCount: number; // 내가 확인할 초안 — 보내는 중인 것은 뺀다
  failures: FailedRow[];
  changedIds: string[]; // 알림이 달린 블록 — 위에서 아래
}

export interface PairViewInput {
  state: AiState | null;
  run: AiRun | null;
  settling: ReadonlySet<string>;
  notices: ReadonlyMap<string, RowNotice>;
  confirmed?: ReadonlySet<string>; // buildSideKey
  ask: PairAsk | null;
  closing?: ReadonlySet<number>; // 닫거나 되돌리는 답을 기다리는 의심의 id
}

// 같은 뜻이면 늘 같은 배열 — 행에 넘겨도 답이 올 때마다 다시 그려지지 않는다
const NO_CLOSING: ReadonlySet<number> = new Set();
export const NO_CONFIRMED: ReadonlySet<string> = new Set();
const LANG_SETS: readonly (readonly DocLang[])[] = [[], ["en"], ["ko"], ["en", "ko"]];

function pickLangSet(langs: readonly DocLang[]): readonly DocLang[] {
  return LANG_SETS.find((set) => set.join() === langs.join()) ?? langs;
}

function readWritable(state: AiState | null): readonly DocLang[] {
  return pickLangSet(orderLangs((state?.drafts ?? []).map(({ lang }) => lang)));
}

/** 장 제목은 저마다 제 장의 것이다(제목의 chapter가 앞 장이든 저 자신이든) */
function groupByChapter(rows: readonly PairRow[], writable: readonly DocLang[], settling: ReadonlySet<string>): Map<string, DraftTarget[]> {
  const headings = new Set(rows.map((row) => row.chapter));
  const groups = new Map<string, DraftTarget[]>();
  for (const row of rows) {
    const chapter = headings.has(row.block_id) ? row.block_id : row.chapter;
    if (chapter === null || settling.has(row.block_id)) continue;
    const drafts = listRowDrafts(row, writable);
    const group = groups.get(chapter);
    if (group) group.push(...drafts);
    else if (drafts.length > 0) groups.set(chapter, drafts);
  }
  return groups;
}

/** 한 문단의 한쪽 — 언어와 표지 */
function buildSideKey(lang: DocLang | null, blockId: string): string {
  return `${lang ?? ""}:${blockId}`;
}

/** 화면이 그릴 AI 일 모두 — 서버가 보낸 것(행 · AiState)과 지금 돌리는 것 · 보내는 것에서 */
export function buildPairView(rows: readonly PairRow[], { state, run, settling, notices, confirmed = NO_CONFIRMED, ask, closing = NO_CLOSING }: PairViewInput): PairView {
  const writable = readWritable(state);
  const chapters = groupByChapter(rows, writable, settling);
  const untranslated = new Map(state?.is_on ? state.drafts.map(({ lang, batches }) => [lang, new Set(batches.flat())]) : []); // AI가 꺼졌으면 만들 것이 없다
  const making = new Set(run?.target.kind === "draft" ? listWorkingBlocks(run) : []);
  const reasons = new Map((run?.failed ?? []).map(({ lang, block_id: blockId, reason }) => [buildSideKey(lang, blockId), reason]));

  // 빈 칸은 can_draft를 적을 곳이 없다 — 서버가 번역 안 했다고 센 블록이면 만들 수 있다
  function canMake(row: PairRow, lang: DocLang): boolean {
    const blockIds = untranslated.get(lang);
    return blockIds !== undefined && (row[lang]?.can_draft ?? blockIds.has(row.block_id));
  }

  // 답을 기다리는 행에는 달지 않는다(여기서 한 일이거나, 곧 답이 까닭을 단다). 남이 확인할 초안이면 다시 읽고 확인하라고 하지 않는다
  function readNotice(row: PairRow): ChangedReason | null {
    const isNotMine = hasDraft(row) && listRowDrafts(row, writable).length === 0;
    return settling.has(row.block_id) || isNotMine ? null : (notices.get(row.block_id)?.reason ?? null);
  }

  function buildWork(row: PairRow): RowWork {
    const { block_id: blockId } = row;
    const makeLang = writable.find((lang) => canMake(row, lang)) ?? null;
    const isMaking = makeLang !== null && making.has(blockId);
    const isBlocked = makeLang !== null && run?.status === "running";
    return {
      makeLang,
      makeState: isMaking ? "making" : isBlocked ? "blocked" : "ready",
      failure: makeLang === null || isMaking ? null : (reasons.get(buildSideKey(makeLang, blockId)) ?? null),
      isSettling: settling.has(blockId),
      changed: readNotice(row),
      chapterDrafts: chapters.get(blockId)?.length ?? 0,
      ask: ask?.blockId === blockId ? ask : null,
      confirmed: pickLangSet(LANG_ORDER.filter((lang) => confirmed.has(buildSideKey(lang, blockId)) && !row[lang]?.is_draft)),
      canDismiss: state?.can_check === true,
      isClosing: row.suspect !== null && closing.has(row.suspect.id),
    };
  }

  const works = rows.map(buildWork);
  return {
    writable,
    works,
    chapters,
    draftCount: rows.reduce((count, row) => count + (settling.has(row.block_id) ? 0 : listRowDrafts(row, writable).length), 0),
    failures: rows.flatMap((row, index) => {
      const { makeLang: lang, failure: reason } = works[index];
      return lang !== null && reason !== null ? [{ row, lang, reason }] : [];
    }),
    changedIds: rows.flatMap((row, index) => (works[index].changed === null ? [] : [row.block_id])),
  };
}

// ── 서버 답을 목록에

/** 서버 답의 조각끼리 — JSON 값만 온다 */
function isSameValue(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (typeof a !== "object" || typeof b !== "object" || a === null || b === null) return false;
  const keys = Object.keys(a);
  return keys.length === Object.keys(b).length && keys.every((key) => isSameValue(Reflect.get(a, key), Reflect.get(b, key)));
}

function indexRows(rows: readonly PairRow[]): Map<string, PairRow> {
  return new Map(rows.map((row) => [row.block_id, row]));
}

function pickRow(previous: PairRow | undefined, next: PairRow): PairRow {
  return previous && isSameValue(previous, next) ? previous : next;
}

/** 답에 온 행만 바꿔 끼운다 — 나머지는 같은 객체라 1,700행에서도 그 행들만 다시 그려진다. 화면에 없던 행은 놓을 자리를 모른다(다시 읽을 때 온다) */
export function replaceRows(rows: readonly PairRow[], answered: readonly PairRow[]): PairRow[] {
  const byId = indexRows(answered);
  return rows.map((row) => pickRow(row, byId.get(row.block_id) ?? row));
}

/** 화면에 보이는 짝 행과 거기 단 알림 — 글과 알림이 함께 바뀌게 한 자료로 든다 */
export interface ShownPairs extends PairsResult {
  notices: ReadonlyMap<string, RowNotice>;
  confirmed: ReadonlySet<string>; // 이 화면에서 확인한 쪽(buildSideKey) — 떠나면 잊는다
  readAt: number; // 이 읽기의 답이 온 때 — 여기서 단 알림의 때
}

/** 다시 읽은 행의 글이 보이던 것과 다르면 그 까닭 — 앞에 단 알림을 아직 거두지 않았으면 함께(그 뒤로 읽은 적이 없다). 글이 그대로면 null */
function explainReread(before: PairRow, row: PairRow, unseen: ChangedReason | null): ChangedReason | null {
  const reason = explainOne(listRowDrafts(before, LANG_ORDER)[0], row);
  if (!isTextChange(reason)) return null;
  return isTextChange(unseen) && unseen !== reason ? "both" : reason;
}

/**
 * 화면이 스스로 모두 다시 읽은 것 — 그대로인 행은 앞의 객체로 두고, 글이 바뀐 초안에는 알림을 단다. 읽던 글이 말없이 바뀌면 이어 누른 확인이 읽지 않은 글을 확인한다.
 * 여기서 한 확인 · 버리기 · 만들기는 걸리지 않는다 — 초안이 아니게 되거나 새로 초안이 될 뿐이다(두 쪽 모두 초안인 행에서 한쪽을 버린 것은 그 답이 알림을 걷는다).
 * 고른 적 없는 행에도 단다 — 고르지 않고 읽다 단추만 누를 수 있어 무엇을 읽었는지 화면은 모르고, 안 읽은 것이어도 초안은 바뀌기 전 원문을 옮긴 것이다.
 */
export function placeReread(shown: ShownPairs, read: ShownPairs): ShownPairs {
  const byId = indexRows(shown.rows);
  const notices = new Map(shown.notices);
  const rows = read.rows.map((next) => {
    const before = byId.get(next.block_id);
    const row = pickRow(before, next);
    if (!before || row === before || !hasDraft(before)) return row;
    const reason = explainReread(before, row, notices.get(row.block_id)?.reason ?? null);
    if (!hasDraft(row)) notices.delete(row.block_id); // 다른 사람이 확인했다
    else if (reason !== null) notices.set(row.block_id, { reason, at: read.readAt });
    return row;
  });
  return { ...read, rows, notices, confirmed: shown.confirmed };
}

/** 확인 · 버리기의 답 — 된 것의 알림은 걷고 건너뛴 것에는 까닭을 단다. 확인한 것은 그 자리에 적어 둔다 */
export function placeSettled(shown: ShownPairs, action: DraftAction, targets: readonly DraftTarget[], answer: Pick<SettleDraftsResult, "rows" | "changed">, at: number): ShownPairs {
  const notices = new Map(shown.notices);
  const done = action === "confirm" ? targets.filter(({ block_id: blockId }) => !answer.changed.includes(blockId)) : [];
  const confirmed = new Set([...shown.confirmed, ...done.map(({ lang, block_id: blockId }) => buildSideKey(lang, blockId))]);
  for (const { block_id: blockId } of targets) notices.delete(blockId);
  for (const [blockId, reason] of explainChanged(targets, answer)) notices.set(blockId, { reason, at });
  return { ...shown, rows: replaceRows(shown.rows, answer.rows), notices, confirmed };
}

/** 새 일을 시작할 때 — 이제 초안이 아니라 다시 누를 것이 없는 행의 알림을 걷는다. 초안의 알림은 사람이 거두거나 그 행의 답이 올 때까지 남는다 */
export function dropOldNotices(shown: ShownPairs): ShownPairs {
  const drafts = new Set(shown.rows.filter(hasDraft).map((row) => row.block_id));
  return { ...shown, notices: new Map([...shown.notices].filter(([blockId]) => drafts.has(blockId))) };
}
