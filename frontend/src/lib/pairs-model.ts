// 짝 보기의 순수 계산 — 살펴볼 행 오가기, AI 초안의 다음 것 · 장 묶음 · 행마다의 사정(PairView), 서버가 건너뛴 까닭, 서버 답의 행 바꿔 끼우기. 무엇이 어긋났고 초안이고 만들 수 있는지는 서버(app/pairs · app/ai)가 정했고 여기는 고르고 세기만 한다.
import { listWorkingBlocks, type AiRun } from "./ai-run-model";
import type { AiState, DraftAction, DraftFailure, SeenBlock, SettleDraftsResult } from "./api-ai";
import type { DocLang } from "./api-documents";
import type { PairRow, PairsResult } from "./api-pairs";
import { LANG_ORDER, orderLangs } from "./lang-switch-model";

/** 행 · 글쇠가 화면에 부탁하는 일 — 행은 API를 모르고 짝 보기 화면이 옮긴다 */
export type PairRequest =
  | { type: "select"; blockId: string }
  | { type: "move"; blockId: string } // 글쇠로 옮겨 감 — 고르고 포커스 · 굴림까지
  | { type: "open"; blockId: string; lang: DocLang } // 칸을 두 번 누름 — 그 언어 편집 화면의 그 자리로
  | { type: "make"; blockId: string; lang: DocLang }
  | { type: "confirm"; blockId: string; lang: DocLang | null; isMovingOn: boolean } // lang이 없으면 그 행의 초안 모두
  | { type: "ask-discard"; blockId: string; lang: DocLang }
  | { type: "ask-chapter"; blockId: string }
  | { type: "answer"; isYes: boolean };

/** 아직 아무도 확인하지 않은 AI 초안이 있는 행 — 누가 쓸 수 있는지와 상관없이 */
export function hasDraft(row: PairRow): boolean {
  return LANG_ORDER.some((lang) => row[lang]?.is_draft);
}

/** 살펴볼 행인가 — 검사가 붙었거나, 아직 아무도 확인하지 않은 AI 초안 */
function needsLook(row: PairRow): boolean {
  return row.issues.length > 0 || hasDraft(row);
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
}

/** 이 행에서 내가 확인하거나 버릴 초안 — 두 쪽 모두 초안일 수도 있다 */
export function listRowDrafts(row: PairRow, writable: readonly DocLang[]): DraftTarget[] {
  return writable.flatMap((lang) => {
    const side = row[lang];
    return side?.is_draft ? [{ lang, block_id: row.block_id, hash: side.hash, partner_hash: row[PARTNER_LANG[lang]]?.hash ?? null }] : [];
  });
}

/** 서버가 건너뛴 까닭 — 글이 바뀐 언어(둘 다면 both), 글은 그대로인데 이미 확인됨(confirmed)이나 할 수 없음(kept). 문구는 pairs.ai.changed-row.<까닭> */
export type ChangedReason = DocLang | "both" | "confirmed" | "kept";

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
  changed: ChangedReason | null; // 서버가 확인 · 버리기를 건너뛰었다 — 다른 탭에서 확인해 이제 초안이 아닌 것도
  chapterDrafts: number; // 이 행이 장 제목이면 그 장에서 내가 확인할 초안 수
  ask: PairAsk | null;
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
  changedIds: string[]; // 서버가 건너뛴 블록 — 위에서 아래
}

export interface PairViewInput {
  state: AiState | null;
  run: AiRun | null;
  settling: ReadonlySet<string>;
  changed: ReadonlyMap<string, ChangedReason>;
  ask: PairAsk | null;
}

// 같은 뜻이면 늘 같은 배열 — 행에 넘겨도 답이 올 때마다 다시 그려지지 않는다
const LANG_SETS: readonly (readonly DocLang[])[] = [[], ["en"], ["ko"], ["en", "ko"]];

function readWritable(state: AiState | null): readonly DocLang[] {
  const langs = orderLangs((state?.drafts ?? []).map(({ lang }) => lang));
  return LANG_SETS.find((set) => set.join() === langs.join()) ?? langs;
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

function buildFailureKey(lang: DocLang | null, blockId: string): string {
  return `${lang ?? ""}:${blockId}`;
}

/** 화면이 그릴 AI 일 모두 — 서버가 보낸 것(행 · AiState)과 지금 돌리는 것 · 보내는 것에서 */
export function buildPairView(rows: readonly PairRow[], { state, run, settling, changed, ask }: PairViewInput): PairView {
  const writable = readWritable(state);
  const chapters = groupByChapter(rows, writable, settling);
  const untranslated = new Map(state?.is_on ? state.drafts.map(({ lang, batches }) => [lang, new Set(batches.flat())]) : []); // AI가 꺼졌으면 만들 것이 없다
  const making = new Set(run?.target.kind === "draft" ? listWorkingBlocks(run) : []);
  const reasons = new Map((run?.failed ?? []).map(({ lang, block_id: blockId, reason }) => [buildFailureKey(lang, blockId), reason]));

  // 빈 칸은 can_draft를 적을 곳이 없다 — 서버가 번역 안 했다고 센 블록이면 만들 수 있다
  function canMake(row: PairRow, lang: DocLang): boolean {
    const blockIds = untranslated.get(lang);
    return blockIds !== undefined && (row[lang]?.can_draft ?? blockIds.has(row.block_id));
  }

  function buildWork(row: PairRow): RowWork {
    const { block_id: blockId } = row;
    const makeLang = writable.find((lang) => canMake(row, lang)) ?? null;
    const isMaking = makeLang !== null && making.has(blockId);
    const isBlocked = makeLang !== null && run?.status === "running";
    return {
      makeLang,
      makeState: isMaking ? "making" : isBlocked ? "blocked" : "ready",
      failure: makeLang === null || isMaking ? null : (reasons.get(buildFailureKey(makeLang, blockId)) ?? null),
      isSettling: settling.has(blockId),
      changed: changed.get(blockId) ?? null,
      chapterDrafts: chapters.get(blockId)?.length ?? 0,
      ask: ask?.blockId === blockId ? ask : null,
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

/** 모두 다시 읽었어도 그대로인 행은 앞의 객체로 */
export function reusePairRows(previous: PairsResult, next: PairsResult): PairsResult {
  const byId = indexRows(previous.rows);
  return { ...next, rows: next.rows.map((row) => pickRow(byId.get(row.block_id), row)) };
}
