// 원본 Word의 문단이 출력물(PDF)의 어디에 찍혔는지 맞춘다(순수) — 종이 위에 지금 문단을 표시하고, 누른 자리의 문단을 찾는 근거다.
//
// 맞추는 글은 지금 원문이 아니라 **원본 Word의 문단 글**(보기용 사본, 자동 번호까지)이다. 둘은 같은 파일에서 나와 글자가 거의 같으니 들여온 뒤에 고친 문단도 제자리를 찾고,
// 블록이 되지 않은 문단(표지 · 버린 머리 행)까지 이어져 있어 앞뒤가 자리를 가른다. 블록 → 문단은 서버가 읽을 때 적은 표(marks)가 안다(original-model의 findPlace · findBlock).
//
// 차례: ① 글자를 접는다(빈칸 · 줄표 · 점 · 글머리표를 빼고, 합자 · 전각 · 대소문자를 한 꼴로) → ② 쪽마다 되풀이되는 머리말 · 꼬리말을 뺀다 → ③ 두 글에 한 번씩만 나오는 토막을 닻으로,
// 가장 긴 차례를 이루는 것부터 잇는다(차례가 어긋난 것은 다음 바퀴가 — 쪽을 넘는 표는 칸의 차례가 뒤섞이고, 묶인 칸의 글은 옆 칸들 뒤에 적히기도 한다) → ④ 짧거나 되풀이되는 글은
// 앞뒤로 이은 자리 사이에서 차례로 → ⑤ 문단마다 이어진 글자가 모자라면 자리를 주지 않는다. 틀린 자리보다 모르는 자리가 낫다: 화면이 바로 앞 문단을 점선으로 보인다.

/** 원본 Word의 문단 하나 — 문서 차례로 받는다 */
export interface WordParagraph {
  number: number; // 보기용 사본의 책갈피 p<n>
  text: string; // 자동 번호까지 든 글
  tables: readonly number[]; // 이 문단을 품은 표들, 바깥 것부터(번호는 부르는 쪽이 매긴다)
}

/** 종이에 찍힌 글 조각 — 한 줄이거나 그 일부. 자리는 종이의 왼쪽 위에서(pt) */
export interface PaperItem {
  text: string;
  left: number;
  top: number;
  width: number;
  height: number;
}

export interface PaperPage {
  width: number;
  height: number;
  items: readonly PaperItem[]; // PDF에 적힌 차례
}

export interface PaperBox {
  page: number; // 0부터
  left: number;
  top: number;
  width: number;
  height: number;
}

/** 문단 번호 → 찍힌 줄마다의 자리. 찾지 못한 문단은 없다 */
export type PaperPlaces = ReadonlyMap<number, readonly PaperBox[]>;

// --- ① 글자 접기 ---

// 종이와 파일에서 다르게 적히는 것 — 빈칸 · 제어 글자 · 기호 글꼴의 사설 글자 · 결합 부호 · 줄표(줄 끝의 하이픈까지) · 점(목차의 점선) · 물결 · 따옴표 · 글머리표
const DROPPED_RE = /[\s\p{C}\p{M}\p{Pd}\u{2212}.…·•∙‧・◦‣▪▫■□○●◆◇~∼_"'`´“”‘’]/u;

interface FoldedText {
  text: string;
  at: number[]; // 접은 글자마다 원래 글의 자리
}

/** 견줄 글자만 남긴다 — ﬁ → fi, Ａ → a, ㎖ → ml. 자리는 NFC로 모은 글에서 센다(맥에서 저장한 PDF는 한글을 자모로 푼다) */
export function foldText(source: string): FoldedText {
  const composed = source.normalize("NFC");
  let text = "";
  const at: number[] = [];
  for (let index = 0; index < composed.length; ) {
    const char = String.fromCodePoint(composed.codePointAt(index) ?? 0);
    for (const folded of char.normalize("NFKC").toLowerCase()) {
      if (DROPPED_RE.test(folded)) continue;
      text += folded;
      for (let unit = 0; unit < folded.length; unit += 1) at.push(index);
    }
    index += char.length;
  }
  return { text, at };
}

// --- ② 머리말 · 꼬리말 ---

const EVERY_FEW_PAGES = 2; // 홀수 · 짝수 쪽의 머리말이 따로면 한 쪽 건너 되풀이된다
const REPEATED_PAGES = 3; // Word의 머리말에 없는 글은 이만큼 되풀이될 때만 뺀다(쪽마다 다시 찍는 표의 머리 행) — 줄이면 두 언어의 같은 자리에 선 코드까지 빠진다
const MIN_KNOWN_LETTERS = 4; // 이보다 짧은 글은 Word의 머리말에 있어도 우연일 수 있다

function maskNumbers(text: string): string {
  return text.replace(/[\d#]+/g, "#"); // 쪽 번호만 다른 글("Page 3 of 6")을 같은 글로 — 사본의 머리말에는 쪽 번호가 "#"로 적혀 있다
}

function countIn(text: string, piece: string): number {
  let count = 0;
  for (let at = text.indexOf(piece); at !== -1; at = text.indexOf(piece, at + piece.length)) count += 1;
  return count;
}

/** 조각을 같은 높이의 같은 글끼리 — 수뿐인 글은 쪽과 함께 하나씩 느는 것(쪽 번호)끼리만 모은다: 장 번호 "4"와 "1"이 같은 높이에 선다고 되풀이가 아니다 */
function groupByPlace(pages: readonly PaperPage[]): Map<string, { text: string; places: { page: number; item: PaperItem }[] }> {
  const groups = new Map<string, { text: string; places: { page: number; item: PaperItem }[] }>();
  pages.forEach((page, index) => {
    for (const item of page.items) {
      const { text } = foldText(item.text);
      if (text === "") continue;
      const isNumber = !/\p{L}/u.test(text);
      const same = isNumber ? `+${Number.parseInt(text.replace(/^\D+/, ""), 10) - index}` : maskNumbers(text);
      const key = `${Math.round(item.top)}|${same}`;
      const group = groups.get(key) ?? { text: isNumber ? "" : same, places: [] };
      group.places.push({ page: index, item });
      groups.set(key, group);
    }
  });
  return groups;
}

/**
 * 쪽마다 되풀이되는 조각 — 같은 높이에서 가까운 쪽들에 되풀이되고, 본문에 적힌 것보다 종이에 더 많이 찍힌 글. 본문에도 그만큼 있으면("확인한다." 표의 "공통") 줄이 우연히 나란한 것이다.
 * body는 본문을 접은 글, margins는 Word의 머리말 · 꼬리말 글(여기 있는 글이면 두 쪽만 되풀이돼도 안다).
 */
function findFurniture(pages: readonly PaperPage[], body: string, margins: readonly string[]): ReadonlySet<PaperItem> {
  const known = margins.map((text) => maskNumbers(foldText(text).text)).join("\n");
  const groups = groupByPlace(pages);
  const printed = new Map<string, number>(); // 글 → 종이에 찍힌 수(높이가 달라도)
  for (const { text, places } of groups.values()) printed.set(text, (printed.get(text) ?? 0) + places.length);
  const maskedBody = maskNumbers(body);
  const found = new Set<PaperItem>();
  for (const { text, places } of groups.values()) {
    const needed = text.length >= MIN_KNOWN_LETTERS && known.includes(text) ? 2 : REPEATED_PAGES;
    const near = places.filter((place) => places.some(({ page }) => page !== place.page && Math.abs(page - place.page) <= EVERY_FEW_PAGES));
    if (new Set(near.map(({ page }) => page)).size < needed) continue;
    if (text !== "" && countIn(maskedBody, text) >= (printed.get(text) ?? 0)) continue;
    for (const { item } of near) found.add(item);
  }
  return found;
}

// --- ③ 닻 ---

const ANCHOR_LENGTHS = [24, 12, 8, 6]; // 접은 글자 수 — 긴 것부터: 짧은 닻은 이미 이은 것을 빼고 남은 글에서만 하나뿐이면 된다
const ROUNDS_PER_LENGTH = 2; // 둘째 바퀴는 차례가 어긋난 것

/** a에서 문단 하나가 차지한 자리 */
interface Stretch {
  start: number;
  end: number; // 뒤 자리
}

const MIN_INNER_LETTERS = 4; // 문단의 일부로 치는 가장 짧은 토막 — 더 짧으면("이다" · "1") 딴 글의 끝과 우연히 같을 수 있어, 문단(이나 조각) 하나를 통째로 채울 때만 잇는다

/** 두 글을 잇는 중인 것 — links[a]는 a의 글자와 짝인 b의 자리(-1이면 아직) */
class Alignment {
  readonly links: Int32Array;
  readonly taken: Uint8Array; // b의 글자가 이미 쓰였나
  private readonly owners: Int32Array; // a의 글자 → 그 문단(stretches의 번호)

  constructor(
    readonly a: string,
    readonly b: string,
    readonly stretches: readonly Stretch[],
  ) {
    this.links = new Int32Array(a.length).fill(-1);
    this.taken = new Uint8Array(b.length);
    this.owners = new Int32Array(a.length);
    stretches.forEach(({ start, end }, index) => this.owners.fill(index, start, end));
  }

  private canLink(a: number, b: number): boolean {
    return this.a[a] !== undefined && this.a[a] === this.b[b] && this.links[a] === -1 && this.taken[b] === 0;
  }

  link(a: number, b: number, length: number): void {
    for (let offset = 0; offset < length; offset += 1) {
      this.links[a + offset] = b + offset;
      this.taken[b + offset] = 1;
    }
  }

  /** 닻 하나를 문단마다 잇고, 같은 글이 이어지는 만큼 그 문단 안에서 늘린다 — 문단을 넘어 늘리면 앞 문단의 "…이다."까지 딴 문단의 것이 된다 */
  join(a: number, b: number, length: number): void {
    for (let at = a; at < a + length; at = this.stretches[this.owners[at]].end) {
      const { start, end } = this.stretches[this.owners[at]];
      const shift = b - a;
      let first = at;
      let last = Math.min(end, a + length); // 뒤 자리
      if (last - first < Math.min(MIN_INNER_LETTERS, end - start)) continue;
      while (first > start && this.canLink(first - 1, first - 1 + shift)) first -= 1;
      while (last < end && this.canLink(last, last + shift)) last += 1;
      for (let index = first; index < last; index += 1) if (this.canLink(index, index + shift)) this.link(index, index + shift, 1);
    }
  }

  isFree(b: number, length: number): boolean {
    return !this.taken.subarray(b, b + length).includes(1);
  }
}

/** 아직 이어지지 않은 글에서 한 번만 나오는 length자 토막 → 자리(여러 번이면 -1) */
function findSingles(text: string, length: number, isUsed: (index: number) => boolean): Map<string, number> {
  const places = new Map<string, number>();
  let free = 0; // 여기까지 이어진 쓰지 않은 글자 수
  for (let end = 0; end < text.length; end += 1) {
    free = isUsed(end) ? 0 : free + 1;
    if (free < length) continue;
    const start = end - length + 1;
    const piece = text.slice(start, end + 1);
    places.set(piece, places.has(piece) ? -1 : start);
  }
  return places;
}

/** b의 자리가 늘어나는 가장 긴 부분열 — pairs는 a의 차례 */
export function pickLongestOrder(pairs: readonly (readonly [number, number])[]): (readonly [number, number])[] {
  const tails: number[] = []; // 길이마다, 그 길이로 끝나는 것 가운데 b가 가장 작은 짝의 번호
  const before = new Int32Array(pairs.length).fill(-1);
  pairs.forEach(([, b], index) => {
    let low = 0;
    let high = tails.length;
    while (low < high) {
      const middle = (low + high) >> 1;
      if (pairs[tails[middle]][1] < b) low = middle + 1;
      else high = middle;
    }
    if (low > 0) before[index] = tails[low - 1];
    tails[low] = index;
  });
  const picked: (readonly [number, number])[] = [];
  for (let index = tails.at(-1) ?? -1; index >= 0; index = before[index]) picked.push(pairs[index]);
  return picked.reverse();
}

function joinAnchors(alignment: Alignment): void {
  for (const length of ANCHOR_LENGTHS) {
    for (let round = 0; round < ROUNDS_PER_LENGTH; round += 1) {
      const inA = findSingles(alignment.a, length, (index) => alignment.links[index] !== -1);
      const inB = findSingles(alignment.b, length, (index) => alignment.taken[index] !== 0);
      const pairs: [number, number][] = []; // inA가 a의 차례라 그대로 줄을 선다
      for (const [piece, a] of inA) {
        const b = inB.get(piece) ?? -1;
        if (a !== -1 && b !== -1) pairs.push([a, b]);
      }
      if (pairs.length === 0) break;
      for (const [a, b] of pickLongestOrder(pairs)) alignment.join(a, b, length);
    }
  }
}

// --- ④ 짧은 글 ---

/** b의 글자가 온 곳 */
interface Origin {
  page: number;
  item: PaperItem;
  at: number; // 조각 안의 자리
}

/** 아직 쓰지 않은 글에서 piece가 통째로 있는 자리 가운데 near에 가장 가까운 것 — 없으면 -1 */
function findNearest(alignment: Alignment, origins: readonly Origin[], piece: string, { from, to, near }: { from: number; to: number; near: number }): number {
  const room = alignment.b.slice(from, to); // 그 사이만 — 없는 글을 문서 끝까지 찾지 않게
  let found = -1;
  for (let index = room.indexOf(piece); index !== -1; index = room.indexOf(piece, index + 1)) {
    const at = from + index;
    const end = at + piece.length;
    const isWhole = origins[at - 1]?.item !== origins[at].item && origins[end]?.item !== origins[end - 1].item;
    if (!isWhole && piece.length < MIN_INNER_LETTERS) continue;
    if (alignment.isFree(at, piece.length) && (found === -1 || Math.abs(at - near) < Math.abs(found - near))) found = at;
  }
  return found;
}

/** 하나도 이어지지 않은 문단 — 먼저 앞뒤로 이은 자리 사이에서 차례로, 거기 없으면 그 쪽들 안에서 가장 가까운 것 */
function placeShortTexts(alignment: Alignment, origins: readonly Origin[]): void {
  const { stretches } = alignment;
  const pageEnds: number[] = []; // 쪽 → 그 쪽의 글이 끝나는 b의 자리
  origins.forEach(({ page }, index) => {
    pageEnds[page] = index + 1;
  });
  const findPageStart = (at: number) => pageEnds.slice(0, origins[Math.min(at, origins.length - 1)]?.page ?? 0).findLast((end) => end !== undefined) ?? 0;
  const findPageEnd = (at: number) => pageEnds[origins[Math.min(at, origins.length - 1)]?.page ?? 0] ?? 0;
  const next = new Int32Array(stretches.length + 1).fill(alignment.b.length); // 이 문단부터 뒤에서 처음 이어진 b의 자리
  for (let index = stretches.length - 1; index >= 0; index -= 1) {
    const { start, end } = stretches[index];
    next[index] = alignment.links.subarray(start, end).find((b) => b !== -1) ?? next[index + 1];
  }
  let reached = 0; // 앞 문단이 끝난 b의 자리
  stretches.forEach(({ start, end }, index) => {
    if (start === end) return;
    const own = alignment.links.subarray(start, end);
    if (!own.some((b) => b !== -1)) {
      const piece = alignment.a.slice(start, end);
      let at = findNearest(alignment, origins, piece, { from: reached, to: next[index + 1], near: reached });
      if (at === -1) at = findNearest(alignment, origins, piece, { from: findPageStart(reached), to: Math.max(findPageEnd(reached), findPageEnd(next[index + 1])), near: reached });
      if (at === -1) return;
      alignment.link(start, at, piece.length);
    }
    reached = (own.findLast((b) => b !== -1) ?? reached - 1) + 1;
  });
}

// --- ⑤ 문단마다의 자리 ---

const MIN_SHARE = 0.4; // 이어진 글자가 이보다 적으면 자리를 모르는 것으로 — 글꼴이 글자를 잃은 PDF는 반쯤만 읽힌다
const LONE_DISTANCE = 80; // 접은 글자 수 — 같은 문단의 다른 글에서 이보다 멀리 떨어진 짧은 토막은 우연히 이어진 것이다

interface Segment {
  b: number;
  length: number;
}

function listSegments(links: Int32Array): Segment[] {
  const segments: Segment[] = [];
  let last: Segment | null = null;
  for (const b of links) {
    if (b !== -1 && last && last.b + last.length === b) last.length += 1;
    else if (b !== -1) segments.push((last = { b, length: 1 }));
    else last = null;
  }
  return segments.filter(
    ({ b, length }, index) => length >= MIN_INNER_LETTERS || segments.length === 1 || segments.some((other, at) => at !== index && Math.abs(other.b - b) <= LONE_DISTANCE),
  );
}

const WIDE_RE = /[\u{1100}-\u{11ff}\u{2e80}-\u{a4cf}\u{ac00}-\u{d7ff}\u{f900}-\u{faff}\u{ff00}-\u{ff60}]/u;

/** 글의 폭을 어림한다 — 조각의 폭은 알지만 글자마다의 자리는 PDF가 알려 주지 않는다. 한글 · 한자는 로마자의 두 배 */
function measureLetters(text: string): number {
  let width = 0;
  for (const char of text) width += WIDE_RE.test(char) ? 2 : 1;
  return width;
}

function cutItem(page: number, item: PaperItem, first: number, last: number): PaperBox {
  const text = item.text.normalize("NFC");
  const isWholeStart = foldText(text.slice(0, first)).text === ""; // 앞뒤에 접힌 글자(글머리표 · 마침표)만 남았으면 조각째
  const isWholeEnd = foldText(text.slice(last + 1)).text === "";
  const whole = measureLetters(text) || 1;
  const before = isWholeStart ? 0 : measureLetters(text.slice(0, first)) / whole;
  const after = isWholeEnd ? 0 : measureLetters(text.slice(last + 1)) / whole;
  return { page, left: item.left + item.width * before, top: item.top, width: item.width * (1 - before - after), height: item.height };
}

function joinBoxes(one: PaperBox, other: PaperBox): PaperBox {
  const left = Math.min(one.left, other.left);
  const top = Math.min(one.top, other.top);
  const right = Math.max(one.left + one.width, other.left + other.width);
  const bottom = Math.max(one.top + one.height, other.top + other.height);
  return { page: one.page, left, top, width: right - left, height: bottom - top };
}

function isSameLine(one: PaperBox, other: PaperBox): boolean {
  const overlap = Math.min(one.top + one.height, other.top + other.height) - Math.max(one.top, other.top);
  return one.page === other.page && overlap > Math.min(one.height, other.height) / 3; // 첨자는 줄에서 반쯤 벗어난다
}

/** 줄마다 하나로 — 같은 줄의 조각(굵은 글 · 첨자)은 잇는다 */
function joinLines(boxes: readonly PaperBox[]): PaperBox[] {
  const lines: PaperBox[] = [];
  for (const box of boxes) {
    const at = lines.findIndex((line) => isSameLine(line, box));
    if (at === -1) lines.push(box);
    else lines[at] = joinBoxes(lines[at], box);
  }
  return lines;
}

/** 이어진 글자들이 온 조각마다의 자리 */
function listBoxes(segments: readonly Segment[], origins: readonly Origin[]): PaperBox[] {
  const spans = new Map<PaperItem, { page: number; first: number; last: number }>();
  for (const { b, length } of segments) {
    for (const { page, item, at } of origins.slice(b, b + length)) {
      const span = spans.get(item) ?? { page, first: at, last: at };
      spans.set(item, { page, first: Math.min(span.first, at), last: Math.max(span.last, at) });
    }
  }
  return Array.from(spans, ([item, { page, first, last }]) => cutItem(page, item, first, last));
}

/** 원본의 문단마다 종이에 찍힌 자리 — margins는 Word의 머리말 · 꼬리말 글(쪽마다 되풀이되는 것을 알아보는 데만 쓴다) */
export function matchPrint(paragraphs: readonly WordParagraph[], pages: readonly PaperPage[], margins: readonly string[] = []): PaperPlaces {
  let a = "";
  const stretches: Stretch[] = [];
  for (const { text } of paragraphs) {
    const start = a.length;
    a += foldText(text).text;
    stretches.push({ start, end: a.length });
  }
  const furniture = findFurniture(pages, a, margins);
  let b = "";
  const origins: Origin[] = [];
  pages.forEach((page, index) => {
    for (const item of page.items) {
      if (furniture.has(item)) continue;
      const folded = foldText(item.text);
      b += folded.text;
      for (const at of folded.at) origins.push({ page: index, item, at });
    }
  });
  const alignment = new Alignment(a, b, stretches);
  joinAnchors(alignment);
  placeShortTexts(alignment, origins);

  const places = new Map<number, PaperBox[]>();
  paragraphs.forEach(({ number }, index) => {
    const { start, end } = stretches[index];
    const segments = listSegments(alignment.links.subarray(start, end));
    const letters = segments.reduce((sum, { length }) => sum + length, 0);
    if (letters > 0 && letters >= (end - start) * MIN_SHARE) places.set(number, joinLines(listBoxes(segments, origins)));
  });
  return places;
}

// --- 화면이 묻는 것 ---

/** 원본의 글 가운데 종이에서 찾은 몫(0 ~ 1) — 낮으면 글자가 없는 PDF(스캔)거나 다른 문서의 것이다. 글이 없는 문서면 1 */
export function measureFit(places: PaperPlaces, paragraphs: readonly WordParagraph[]): number {
  let [found, all] = [0, 0];
  for (const { number, text } of paragraphs) {
    const letters = foldText(text).text.length;
    all += letters;
    if (places.has(number)) found += letters;
  }
  return all === 0 ? 1 : found / all;
}

/** 표시할 상자 — 쪽마다 하나(쪽을 넘는 문단은 둘). isTable이면 그 문단이 든 표 전체 */
export function findMarks(places: PaperPlaces, paragraphs: readonly WordParagraph[], number: number, isTable: boolean): PaperBox[] {
  const table = isTable ? paragraphs.find((paragraph) => paragraph.number === number)?.tables.at(-1) : undefined;
  const numbers = table === undefined ? [number] : paragraphs.filter(({ tables }) => tables.includes(table)).map((paragraph) => paragraph.number);
  const marks = new Map<number, PaperBox>();
  for (const box of numbers.flatMap((each) => places.get(each) ?? [])) {
    const mark = marks.get(box.page);
    marks.set(box.page, mark ? joinBoxes(mark, box) : box);
  }
  return Array.from(marks.values()).sort((one, other) => one.page - other.page);
}

const PRESS_REACH = 16; // pt — 글에서 이만큼 떨어진 여백까지는 그 글을 누른 것으로 친다. 늘리면 머리말을 눌러도 본문의 첫 문단이 된다

function measureDistance(box: PaperBox, left: number, top: number): number {
  const across = Math.max(box.left - left, 0, left - (box.left + box.width));
  const down = Math.max(box.top - top, 0, top - (box.top + box.height));
  return Math.hypot(across, down);
}

/** 종이의 그 자리(pt)에 찍힌 문단 — 여백이면 가장 가까운 것, 멀면 null */
export function findPressedParagraph(places: PaperPlaces, page: number, left: number, top: number): number | null {
  let found: number | null = null;
  let nearest = PRESS_REACH;
  for (const [number, boxes] of places) {
    for (const box of boxes) {
      const distance = box.page === page ? measureDistance(box, left, top) : Infinity;
      if (distance >= nearest) continue;
      found = number;
      nearest = distance;
    }
  }
  return found;
}

/** 누른 문단이 든 바깥 표 안의 딴 표들의 문단 — 들여오면 그 표는 바깥 표 뒤의 딴 블록이 된다(original-model의 findBlock) */
export function listInnerParagraphs(paragraphs: readonly WordParagraph[], number: number): ReadonlySet<number> {
  const own = paragraphs.find((paragraph) => paragraph.number === number)?.tables ?? [];
  const inner = own.length === 0 ? [] : paragraphs.filter(({ tables }) => tables[0] === own[0] && tables.some((table) => !own.includes(table)));
  return new Set(inner.map((paragraph) => paragraph.number));
}
