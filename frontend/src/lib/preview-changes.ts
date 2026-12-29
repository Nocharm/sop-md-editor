// 새 미리보기에서 무엇이 바뀌었나 — 앞의 블록 글과 견줘 바뀐 · 새로 생긴 · 없어진 블록과 그 낱말. 순수 함수이고 표시하는 것은 change-marks.ts, 언제 견주는지는 use-preview-changes.ts.
import { diffWords, type DiffPiece } from "./review-model";

export interface BlockText {
  id: string | null; // 표지 — 저장 전이면 없다
  text: string; // 보이는 글(readBlockText)
  key: string; // 견주는 글 — 앱이 고쳐 쓰는 링크의 번호는 빼서, 조항 하나를 더했다고 그것을 가리키는 문단이 모두 바뀐 것이 되지 않게
}

export interface BlockChange {
  index: number; // 새 미리보기의 몇째 블록인가. 없어진 것이면 그 자리에 온 다음 블록(끝이었으면 블록 수와 같다)
  isRemoved: boolean;
  pieces: DiffPiece[]; // 앞의 글 → 새 글. 새로 생긴 블록은 ins 하나, 없어진 블록은 del 하나
}

const MAX_PAIR_CELLS = 250_000; // 바뀐 가운데 블록 수의 곱 — 넘으면(문서를 통째로 갈았다) 차례대로만 짝짓는다

// 글이 같은 블록끼리 가장 길게 이은 줄 — [앞의 몇째, 새것의 몇째]
function matchSame(before: readonly BlockText[], after: readonly BlockText[]): [number, number][] {
  if (before.length * after.length > MAX_PAIR_CELLS) return [];
  const width = after.length + 1;
  const lengths = new Uint16Array((before.length + 1) * width);
  for (let i = before.length - 1; i >= 0; i -= 1) {
    for (let j = after.length - 1; j >= 0; j -= 1) {
      lengths[i * width + j] = before[i].key === after[j].key ? lengths[(i + 1) * width + j + 1] + 1 : Math.max(lengths[(i + 1) * width + j], lengths[i * width + j + 1]);
    }
  }
  const pairs: [number, number][] = [];
  for (let i = 0, j = 0; i < before.length && j < after.length; ) {
    if (before[i].key === after[j].key) pairs.push([i++, j++]);
    else if (lengths[(i + 1) * width + j] >= lengths[i * width + j + 1]) i += 1;
    else j += 1;
  }
  return pairs;
}

const joinText = (blocks: readonly BlockText[]) => blocks.map(({ text }) => text.replace(/\s+/g, "")).join("");

/** 같은 블록 사이의 한 구간 — 표지가 같은 것끼리, 남은 것은 차례대로 짝짓는다. start는 구간의 새 블록이 문서의 몇째부터인가 */
function compareGap(before: readonly BlockText[], after: readonly BlockText[], start: number): BlockChange[] {
  if (joinText(before) === joinText(after)) return []; // 문단을 나누거나 이었을 뿐이다 — 글은 그대로다
  const claimed = new Set(after.map(({ id }) => id));
  const owned = new Map(before.map((block) => [block.id, block]));
  const loose = before.filter(({ id }) => id === null || !claimed.has(id));
  const changes = after.map(({ id, text }, j): BlockChange => {
    const paired = (id === null ? undefined : owned.get(id)) ?? loose.shift();
    return { index: start + j, isRemoved: false, pieces: paired ? diffWords(paired.text, text) : [{ op: "ins", text }] };
  });
  return [...changes, ...loose.map(({ text }): BlockChange => ({ index: start + after.length, isRemoved: true, pieces: [{ op: "del", text }] }))];
}

/** 두 미리보기의 블록 글 → 바뀐 블록, 새 문서 차례. 자리만 옮긴 블록은 없어진 것과 새로 생긴 것으로 센다 */
export function diffBlocks(before: readonly BlockText[], after: readonly BlockText[]): BlockChange[] {
  let head = 0;
  while (head < before.length && head < after.length && before[head].key === after[head].key) head += 1;
  let tail = 0;
  while (tail < before.length - head && tail < after.length - head && before[before.length - 1 - tail].key === after[after.length - 1 - tail].key) tail += 1;
  const old = before.slice(head, before.length - tail);
  const next = after.slice(head, after.length - tail);
  const changes: BlockChange[] = [];
  let [i, j] = [0, 0];
  for (const [sameOld, sameNext] of [...matchSame(old, next), [old.length, next.length] as const]) {
    changes.push(...compareGap(old.slice(i, sameOld), next.slice(j, sameNext), head + j));
    [i, j] = [sameOld + 1, sameNext + 1];
  }
  return changes;
}

/** 블록 글에서 칠할 자리 — 더한 글은 범위, 지우기만 한 곳은 점과 지운 글 */
export type ChangeSpot = { kind: "ink"; start: number; end: number } | { kind: "gone"; at: number; text: string };

/** 낱말 하나를 갈았으면 새 낱말만 칠한다. 낱말의 글자를 덜어 내기만 한 것("천천히" → "천천")은 새 낱말이 아니라 지운 것이다 */
export function listSpots(pieces: readonly DiffPiece[]): ChangeSpot[] {
  const spots: ChangeSpot[] = [];
  let at = 0;
  pieces.forEach(({ op, text }, i) => {
    if (op === "same") at += text.length;
    if (op === "same" || (op === "del" && pieces[i + 1]?.op === "ins")) return; // 지운 뒤 더한 것은 더한 토막에서 함께 본다
    const inserted = op === "ins" ? text : "";
    const deleted = op === "del" ? text : pieces[i - 1]?.op === "del" ? pieces[i - 1].text : "";
    let same = 0;
    while (same < inserted.length && inserted[same] === deleted[same]) same += 1;
    const isOnlyCut = inserted.length < deleted.length && deleted.endsWith(inserted.slice(same));
    if (inserted === "" || isOnlyCut) {
      const gone = deleted.slice(same, deleted.length - (inserted.length - same));
      if (gone.trim() !== "") spots.push({ kind: "gone", at: at + same, text: gone });
    } else {
      const start = at + inserted.length - inserted.trimStart().length;
      const end = at + inserted.trimEnd().length;
      if (start < end) spots.push({ kind: "ink", start, end });
    }
    at += inserted.length;
  });
  return spots;
}

const PEEK_SIDE = 48; // 글자 — 작은 칸에서 바뀐 글 앞뒤로 남길 그대로인 글
const PEEK_CHANGED = 160; // 글자 — 바뀐 글 한 토막의 끝

/** 작은 칸에 보일 만큼만 — 그대로인 긴 글은 바뀐 곳 곁만, 표 · 여러 줄이면 바뀐 줄만 남긴다 */
export function clipPieces(pieces: readonly DiffPiece[]): DiffPiece[] {
  const isAnyChanged = pieces.some(({ op }) => op !== "same");
  return pieces.map(({ op, text: raw }, i) => {
    let text = raw;
    if (op !== "same") text = text.length > PEEK_CHANGED ? `${text.slice(0, PEEK_CHANGED)}…` : text;
    else {
      const [hasBefore, hasAfter] = [i > 0, i < pieces.length - 1 || !isAnyChanged]; // 바뀐 글이 앞에 · 뒤에 있다
      const head = text.split("\n", 1)[0].slice(0, PEEK_SIDE);
      const tail = text.slice(text.lastIndexOf("\n") + 1).slice(-PEEK_SIDE);
      if (text.includes("\n") || text.length > PEEK_SIDE * (hasBefore && hasAfter ? 2 : 1)) text = `${hasBefore ? head : ""}…${hasAfter ? tail : ""}`;
    }
    return { op, text: text.replace(/\s*\t\s*/g, " · ") };
  });
}
