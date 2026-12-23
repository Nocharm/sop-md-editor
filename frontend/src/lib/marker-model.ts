// 표지를 글 곁에 두기(순수) — 사람이 치고 · 지우고 · 붙인 고침을, 블록 표지가 제 글에서 떨어지지 않는 고침으로 바꾼다.
// 표지가 떨어지면 저장이 새 id를 달아 두 언어의 짝과 의견의 닻이 끊기고, "AI 초안" 표시(D73)면 확인하지 않은 글이 표시를 잃는다(서버가 저장 때 한 번 더 본다 — backend app/dialect/draft_marks.py).
// 입력 도움일 뿐 판정이 아니다(표지 판정은 backend app/dialect/markers.py).
import type { Line, Text } from "@codemirror/state";

const DRAFT_MARK = " .ai-draft"; // backend DRAFT_MARK — AI가 쓰고 사람이 아직 확인하지 않은 글
// backend _MARKER_BODY와 같은 꼴 — id는 b- + 소문자 · 숫자 4–12자, 그 뒤에 번호 없음(제목만) · 초안 표시가 저마다 한 번, 차례는 상관없다. 그 밖의 글은 표지로 보지 않아 사람이
// 틀린 표지를 본다
export const MARKER_RE = /\{#b-[a-z0-9]{4,12}(?: \.no-number(?: \.ai-draft)?| \.ai-draft(?: \.no-number)?)?\}/g;
const MAX_ID_DRAWS = 20; // 새 id를 다시 뽑는 횟수 — 넷짜리 id가 스무 번 겹칠 일은 없고, 그래도 겹치면 저장이 바꾼다
const HEAD_ONLY_RE = /^[ \t>]*$/; // 들여쓰기 · 인용 머리뿐 — 빈 줄이거나, 표지 앞이면 표 · 울타리 위의 표지 줄
const BLOCK_HEAD_RE = /^[ \t>]*(?:(?:[-+*]|\d{1,9}[.)]|#{1,6})[ \t]+)*/; // 줄 앞의 들여쓰기 · 인용 · 목록 · 제목 표시
const BLOCK_START_RE = /^[ \t>]*(?:\||```|~~~)/; // 표 · 울타리의 첫 줄
const FENCE_RE = /^[ \t>]*(?:(?:[-+*]|\d{1,9}[.)])[ \t]+)*(`{3,}|~{3,})(.*)$/; // 울타리를 여닫는 줄 — 1 = 글자들, 2 = 그 뒤(닫는 줄은 비었다)

/** 줄 안의 표지 하나. 표지만 있는 줄이면 textEnd가 줄의 머리 끝이다 */
export interface LineMarker {
  textEnd: number; // 표지 앞 글의 끝(앞 공백은 뺀다)
  from: number;
  to: number;
  isDraft: boolean;
}

/** 표 · 울타리 바로 위의 표지 줄 */
export interface BlockMarker {
  line: Line;
  head: string; // 들여쓰기 · 인용 머리
  isDraft: boolean;
}

export interface TypedChange {
  from: number;
  to: number;
  text: string;
}

/** 자리를 옮긴 고침 하나 — 친 글의 [textFrom, textFrom + length)이 insert의 lead 뒤에 있다(커서를 따라 옮긴다) */
export interface PlacedChange {
  from: number;
  to: number;
  insert: string;
  lead: number;
  textFrom: number;
  length: number;
}

interface Span {
  from: number;
  to: number;
}

/** 표지 앞뒤의 지우기 글쇠가 할 일 — 커서만 옮기고 원래 글쇠에 맡기거나(isDone 거짓), 여기서 끝낸다 */
export interface KeyStep {
  cursor?: number;
  remove?: Span;
  isDone: boolean;
}

export function isBlankLine(text: string): boolean {
  return HEAD_ONLY_RE.test(text);
}

/** 그 줄의 표지들. 정규식에 앞 공백을 넣지 않는다 — 긴 공백 줄에서 시작 자리마다 끝까지 훑는다(4만 자에 몇 초) */
export function readLineMarkers(line: Line): LineMarker[] {
  if (!line.text.includes("{#b-")) return [];
  const headLength = BLOCK_HEAD_RE.exec(line.text)?.[0].length ?? 0;
  return [...line.text.matchAll(MARKER_RE)].map((found) => {
    let end = found.index;
    while (end > headLength && (line.text[end - 1] === " " || line.text[end - 1] === "\t")) end -= 1;
    const from = line.from + found.index;
    return { textEnd: line.from + end, from, to: from + found[0].length, isDraft: found[0].includes(DRAFT_MARK) };
  });
}

/** 제목 · 문단 줄 끝의 표지 — 글이 앞에 있고 뒤에는 공백뿐 */
export function readTextMarker(line: Line): LineMarker | null {
  const last = readLineMarkers(line).at(-1);
  if (!last || line.text.slice(last.to - line.from).trim() !== "" || isBlankLine(line.text.slice(0, last.from - line.from))) return null;
  return last;
}

/** number(1부터)째 줄이 표 · 울타리 위의 표지 줄이면 — 바로 아래 줄에 글이 있을 때만. 글을 다 지우고 홀로 남은 표지는 아니다 */
export function readBlockMarker(doc: Text, number: number): BlockMarker | null {
  if (number < 1 || number >= doc.lines) return null;
  const marker = readLoneMarker(doc.line(number));
  if (!marker || isBlankLine(doc.line(number + 1).text)) return null;
  const line = doc.line(number);
  return { line, head: line.text.slice(0, marker.from - line.from), isDraft: marker.isDraft };
}

function readLoneMarker(line: Line): LineMarker | null {
  const [first, ...others] = readLineMarkers(line);
  if (!first || others.length > 0) return null;
  const around = line.text.slice(0, first.from - line.from) + line.text.slice(first.to - line.from);
  return isBlankLine(around) ? first : null;
}

/** 표지가 끝내는 글의 시작 — 위로 이어진 줄까지. 빈 줄 · 다른 블록의 표지 · 상자 줄에서 멈추고, 제목 · 목록 항목은 그 줄에서 시작한다 */
function findTextStart(doc: Text, marker: LineMarker): number {
  let line = doc.lineAt(marker.from);
  const readHead = () => BLOCK_HEAD_RE.exec(line.text)?.[0] ?? "";
  while (line.number > 1 && isBlankLine(readHead())) {
    const above = doc.line(line.number - 1);
    if (isBlankLine(above.text) || readLineMarkers(above).length > 0 || /^[ \t>]*:::/.test(above.text)) break;
    line = above;
  }
  return line.from + readHead().length;
}

/** 울타리 안의 표지 모양 글은 표지가 아니라 코드다(backend LITERAL_BLOCKS) — 되돌리기가 서버가 넣은 표지 줄을 흐름도 안에 남기기도 하는데, 지키면 지울 길이 없다 */
function isInsideFence(doc: Text, number: number): boolean {
  let opened = "";
  for (let line = 1; line < number; line += 1) {
    const found = FENCE_RE.exec(doc.line(line).text);
    if (!found) continue;
    if (opened === "") opened = found[1];
    else if (found[1].startsWith(opened) && found[2].trim() === "") opened = "";
  }
  return opened !== "";
}

function findBlockEnd(doc: Text, block: BlockMarker): number {
  let last = doc.line(block.line.number + 1);
  while (last.number < doc.lines && !isBlankLine(doc.line(last.number + 1).text)) last = doc.line(last.number + 1);
  return last.to;
}

/**
 * [from, to)를 지울 때 남길 자리 — 제 글이 하나라도 남는 초안 표지(지우려면 글과 함께), 그리고 표지 줄을 아래 표 · 울타리나 위 글에 붙여 버릴 줄바꿈.
 * 표시 없는 표지는 사람이 골라 지우면 지워진다.
 */
export function listKept(doc: Text, from: number, to: number): Span[] {
  const kept: Span[] = [];
  const last = doc.lineAt(to).number;
  for (let number = doc.lineAt(from).number; number <= last; number += 1) {
    const line = doc.line(number);
    const block = readBlockMarker(doc, number);
    if (block) {
      const isTextLeft = to < findBlockEnd(doc, block);
      const isMarkerCut = from < line.to && to > line.from + block.head.length;
      const isGlued = from < line.from && !isBlankLine(doc.sliceString(doc.lineAt(from).from, from));
      if (isTextLeft && isMarkerCut && block.isDraft) kept.push({ from: isGlued ? line.from - 1 : Math.max(line.from, from), to: Math.min(line.to + 1, to) });
      else if (isTextLeft && !isMarkerCut && from <= line.to && to > line.to) kept.push({ from: line.to, to: line.to + 1 });
      else if (isGlued && to === line.from) kept.push({ from: line.from - 1, to: line.from });
      continue;
    }
    for (const marker of readLineMarkers(line)) {
      if (!marker.isDraft || from >= marker.to || to <= marker.from || findTextStart(doc, marker) >= Math.min(from, marker.textEnd)) continue;
      kept.push({ from: Math.max(from, marker.from > marker.textEnd ? marker.from - 1 : marker.from), to: marker.to }); // 앞 공백 하나와 함께
    }
  }
  return kept.filter((span) => !isInsideFence(doc, doc.lineAt(span.to).number));
}

/**
 * 붙여 넣은 글의 표지가 이미 원문에 있으면 새 id로 바꾼 글 — 원래 문단이 제 id(두 언어의 짝)를 지킨다. 저장이 바꾸게 두면 서버의 고침은 되돌리기 기록 밖이라,
 * 붙인 것을 되돌려도(Ctrl+Z) 서버가 넣은 표지가 남는다. id의 길이를 지켜 커서 자리는 그대로다.
 */
export function renewCopiedIds(doc: Text, { from, to, text }: TypedChange, drawId: (length: number) => string): string {
  if (!text.includes("{#b-")) return text;
  const readId = (marker: string) => marker.slice(2, marker.search(/[ }]/));
  const source = doc.toString();
  const taken = new Set([source.slice(0, from), source.slice(to)].flatMap((part) => (part.match(MARKER_RE) ?? []).map(readId))); // 붙인 표지마다 원문을 훑지 않는다
  return text.replace(MARKER_RE, (marker) => {
    const id = readId(marker);
    let next = id;
    for (let turn = 0; turn < MAX_ID_DRAWS && taken.has(next); turn += 1) next = "b-" + drawId(id.length - 2);
    taken.add(next);
    return marker.replace(id, () => next);
  });
}

/** 표지가 제 글 곁에 남게 고친 고침들(오름차순) — 그대로 두면 되면 null */
export function placeChange(doc: Text, change: TypedChange): PlacedChange[] | null {
  const { from, to, text } = change;
  const kept = to > from ? listKept(doc, from, to) : [];
  if (kept.length === 1 && kept[0].from <= from && kept[0].to >= to) return placeChange(doc, { from, to: from, text }) ?? [buildPlaced(from, from, text, 0)]; // 지울 것이 표지뿐이었다
  if (kept.length > 0) return placeAroundKept(doc, change, kept);
  if (text === "") return null;
  return (from === to ? placeOnMarkerLine(doc, change) : null) ?? placeUnderMarkerLine(doc, change) ?? placeAtTextEnd(doc, change);
}

function buildPlaced(from: number, to: number, text: string, textFrom: number, before = ""): PlacedChange {
  return { from, to, insert: before + text, lead: before.length, textFrom, length: text.length };
}

function splitFirstLine(text: string): [string, string] {
  const cut = text.indexOf("\n");
  return cut === -1 ? [text, ""] : [text.slice(0, cut), text.slice(cut)];
}

// 남길 자리를 비켜 지운다. 그 줄의 표지를 남기면 넣는 글의 첫 줄은 표지 앞에, 줄바꿈부터는 뒤에
function placeAroundKept(doc: Text, { from, to, text }: TypedChange, kept: readonly Span[]): PlacedChange[] {
  const isOwnMarker = readLineMarkers(doc.lineAt(from)).some((marker) => marker.to === kept[0].to && marker.from >= from - 1);
  const [head, rest] = isOwnMarker ? splitFirstLine(text) : [text, ""];
  const placed = [buildPlaced(Math.min(from, kept[0].from), kept[0].from, head, 0)];
  kept.forEach((span, index) => placed.push(buildPlaced(span.to, Math.max(span.to, kept[index + 1]?.from ?? to), index === 0 ? rest : "", head.length)));
  return placed;
}

// 줄 끝 표지의 앞뒤 — 표지 뒤에 친 글은 표지 앞으로, 글 끝에 넣은 줄바꿈(Enter · 여러 줄 붙여 넣기)부터는 표지 뒤로
function placeAtTextEnd(doc: Text, { from, to, text }: TypedChange): PlacedChange[] | null {
  const line = doc.lineAt(from);
  const marker = readTextMarker(line);
  if (!marker || to > Math.max(line.to, from)) return null;
  const [head, rest] = splitFirstLine(text);
  if (from >= marker.to) return head === "" ? null : [buildPlaced(marker.textEnd, marker.textEnd, head, 0), buildPlaced(from, to, rest, head.length)];
  if (rest === "" || to > marker.from || doc.sliceString(to, marker.from).trim() !== "") return null;
  return [buildPlaced(from, Math.max(from, Math.min(to, marker.textEnd)), head, 0), buildPlaced(line.to, line.to, rest, head.length)];
}

// 표 · 울타리 위의 표지 줄에 친 글(넣기 막대도) — 그 위에 새 줄로. 표지 줄은 제 줄에 홀로 있어야 아래 표의 표지다
function placeOnMarkerLine(doc: Text, { from, text }: TypedChange): PlacedChange[] | null {
  const block = readBlockMarker(doc, doc.lineAt(from).number);
  if (!block || (text.trim() === "" && !text.includes("\n"))) return null; // 들여쓰기는 그대로
  const body = text.trim() === "" ? "" : text.replace(/^\n+/, "");
  const isApart = text.startsWith("\n\n") && block.line.number > 1 && !isBlankLine(doc.line(block.line.number - 1).text); // 넣은 블록은 위 글과 빈 줄로 가른다
  const placed = buildPlaced(block.line.from, block.line.from, body, text.length - body.length, (isApart ? block.head + "\n" : "") + block.head);
  return [body.endsWith("\n") ? placed : { ...placed, insert: placed.insert + "\n" }];
}

// 표 · 울타리의 첫 줄에서 줄을 나눴다(맨 앞의 Enter · 설명을 치고 Enter) — 위로 갈라진 글을 표지 줄 위로 보내 표지가 표 바로 위에 남게
function placeUnderMarkerLine(doc: Text, { from, to, text }: TypedChange): PlacedChange[] | null {
  const line = doc.lineAt(from);
  const block = readBlockMarker(doc, line.number - 1);
  const cut = text.lastIndexOf("\n");
  if (!block || cut === -1 || to > line.to || !isBlankLine(text.slice(cut + 1)) || !BLOCK_START_RE.test(doc.sliceString(to, line.to))) return null;
  const before = doc.sliceString(line.from, from);
  if ((before + text).includes("|") || BLOCK_START_RE.test(before + text)) return null; // 표의 줄을 나눴거나 줄을 더 붙였다
  const above = buildPlaced(block.line.from, block.line.from, text.slice(0, cut), 0, before);
  return [{ ...above, insert: above.insert + "\n" }, buildPlaced(line.from, to, text.slice(cut + 1), cut + 1)];
}

/** Backspace — 표지 뒤에서는 글의 끝을 지우고, 글이 없는 표지는 표지를, 표 · 울타리의 첫 줄 앞에서는 표지 줄 위의 빈 줄을 지운다 */
export function stepBackspace(doc: Text, pos: number): KeyStep | null {
  const line = doc.lineAt(pos);
  const block = readBlockMarker(doc, line.number) ?? (isBlankLine(doc.sliceString(line.from, pos)) ? readBlockMarker(doc, line.number - 1) : null);
  if (block) {
    if (isInsideFence(doc, block.line.number)) return null;
    const above = block.line.number > 1 ? doc.line(block.line.number - 1) : null;
    if (!above) return { isDone: true };
    if (isBlankLine(above.text)) return { remove: { from: above.from, to: block.line.from }, isDone: true };
    return { cursor: readTextMarker(above)?.textEnd ?? above.to, isDone: true };
  }
  const markers = readLineMarkers(line);
  const lone = readLoneMarker(line);
  const marker = lone ?? markers.findLast(({ to }) => to <= pos && doc.sliceString(to, pos).trim() === "");
  if (!marker) return null;
  const isTextGone = findTextStart(doc, marker) >= marker.textEnd;
  if (isTextGone) return { remove: { from: lone && !line.text.includes(">") ? line.from : marker.textEnd, to: lone ? line.to : marker.to }, isDone: true };
  return { cursor: lone ? line.from : marker.textEnd, isDone: false }; // 홀로 다음 줄로 밀린 표지는 줄바꿈을 지워 글 뒤로 돌려보낸다
}

/**
 * 초안의 글만 잘라낼 때(Ctrl+X) 표시를 함께 실어 보낼 범위 — 표시를 두고 가면, 저장한 뒤 다른 곳에 붙인 글이 초안이었는지 서버도 모른다. 글을 다 잘랐으면 표지까지 넓힌
 * 범위이고, 일부면 그 범위 그대로에 새 표지가 든다(needsMarker — 남은 글이 제 표지를 지킨다). 한 낱말은 싣지 않는다: 수 하나를 옮겨 붙인 사람의 문단이 초안이 된다.
 */
export function planCut(doc: Text, from: number, to: number): (Span & { needsMarker: boolean }) | null {
  const line = doc.lineAt(from);
  const block = readBlockMarker(doc, line.number) ?? (isBlankLine(doc.sliceString(line.from, from)) ? readBlockMarker(doc, line.number - 1) : null);
  if (block?.isDraft && from > block.line.from && to >= findBlockEnd(doc, block)) return { from: block.line.from, to, needsMarker: false };
  const marker = findTextEndMarker(doc, to);
  if (!marker?.isDraft || to > marker.from) return null;
  const textStart = findTextStart(doc, marker);
  if (from <= textStart && to >= marker.textEnd) return { from, to: marker.to, needsMarker: false };
  return /\S\s+\S/.test(doc.sliceString(Math.max(from, textStart), to)) ? { from, to, needsMarker: true } : null;
}

// pos가 든 문단 · 제목을 끝내는 표지 — 아래로 이어진 줄에서
function findTextEndMarker(doc: Text, pos: number): LineMarker | null {
  for (let number = doc.lineAt(pos).number; number <= doc.lines && !isBlankLine(doc.line(number).text); number += 1) {
    const marker = readTextMarker(doc.line(number));
    if (marker) return marker;
  }
  return null;
}

/** Delete — 글 끝의 표지는 건너뛰어 그 뒤를 지우고, 표지 줄이 위 글이나 아래 표에 붙는 자리에서는 아무것도 하지 않는다 */
export function stepDelete(doc: Text, pos: number): KeyStep | null {
  const line = doc.lineAt(pos);
  if (readBlockMarker(doc, line.number)) return isInsideFence(doc, line.number) ? null : { isDone: true };
  const ahead = readLoneMarker(line) ? undefined : readLineMarkers(line).find((marker) => pos >= marker.textEnd && pos <= marker.from);
  const isRestBlank = doc.sliceString(ahead?.to ?? pos, line.to).trim() === "";
  if (isRestBlank && !isBlankLine(line.text) && readBlockMarker(doc, line.number + 1)) return { isDone: true };
  return ahead ? { cursor: isRestBlank ? line.to : ahead.to, isDone: false } : null;
}

const NO_NUMBER_MARK = " .no-number"; // backend NO_NUMBER_MARK — 조항 번호를 붙이지 않는 제목
const HEADING_LINE_RE = /^ {0,3}#{1,6}(?:[ \t]|$)/;

/** 그 줄의 제목에 "번호 없음"을 달거나 뗀다 — 제목이 아니면 null. 아직 저장하지 않아 표지가 없는 제목에는 표지째 단다 */
export function toggleNoNumber(line: Line, drawId: () => string): { from: number; to: number; insert: string } | null {
  if (!HEADING_LINE_RE.test(line.text)) return null;
  const marker = readTextMarker(line);
  if (!marker) return { from: line.to, to: line.to, insert: `${line.text.endsWith(" ") ? "" : " "}{#b-${drawId()}${NO_NUMBER_MARK}}` };
  const text = line.text.slice(marker.from - line.from, marker.to - line.from);
  const at = text.indexOf(NO_NUMBER_MARK);
  if (at !== -1) return { from: marker.from + at, to: marker.from + at + NO_NUMBER_MARK.length, insert: "" };
  const idEnd = marker.from + text.search(/[ }]/);
  return { from: idEnd, to: idEnd, insert: NO_NUMBER_MARK };
}
