// 미리보기의 글자 ↔ 원문의 글자 — 서버가 준 표(`texts`)에서 자리만 찾는다. 순수 함수, 자리는 모두 UTF-16이고 원문은 그 미리보기를 보낸 때의 글이다(그 뒤 친 글은 use-preview가 옮긴다).
import type { Text } from "@codemirror/state";

import type { TextPlace } from "./api-preview";

/** 그린 블록의 글 안의 한 자리 */
export interface TextSpot {
  line: number; // 블록의 첫 줄(data-line)
  offset: number;
  length: number; // 그 블록 글의 길이 — 서버가 센 글과 같은지 본다
}

/** 그 자리의 글자가 온 원문 자리. 표시(`**` · 링크)에 맞닿으면 앞 글자 쪽 — 이어 치면 앞의 글에 붙는다 */
export function findSourcePos(places: readonly TextPlace[], { line, offset, length }: TextSpot): number | null {
  const place = places.find((item) => item.line === line);
  if (!place || place.length !== length || place.spans.length === 0) return null; // 그린 글이 원문의 글과 다르다(이름표의 번호가 새로 매겨진 링크)
  const [at, size, from, to] = place.spans.findLast(([start]) => start < offset) ?? place.spans[0];
  if (offset <= at) return from;
  if (offset >= at + size) return to;
  return size === to - from ? from + offset - at : from;
}

/** 원문의 그 자리에 그려진 글 — 줄 머리의 `#` · 줄 끝의 표지처럼 보이지 않는 자리면 그 줄의 가장 가까운 글자, 글이 없는 줄이면 null */
export function findTextSpot(places: readonly TextPlace[], doc: Text, pos: number): TextSpot | null {
  const place = places.findLast(({ spans }) => spans.length > 0 && doc.lineAt(spans[0][2]).from <= pos);
  if (!place || pos > doc.lineAt(place.spans[place.spans.length - 1][3]).to) return null;
  const { line, length, spans } = place;
  const found = spans.findLast(([, , from]) => from <= pos);
  if (!found) return { line, length, offset: spans[0][0] };
  const [at, size, from, to] = found;
  return { line, length, offset: pos >= to ? at + size : at + (size === to - from ? pos - from : 0) };
}

const WORD_RE = /[\p{L}\p{M}\p{N}_]+(?:[-./][A-Za-z0-9][\p{L}\p{M}\p{N}_]*)*/gu; // 문장 부호는 낱말이 아니다("연다."의 "연다") — 숫자 · 기호 사이의 것은 낱말 안이다("0.5" · "P-101")

/** 그 자리에 걸친 낱말의 처음과 끝 — 빈칸 · 부호 사이면 null */
export function findWordAt(text: string, offset: number): { start: number; end: number } | null {
  for (const { index, 0: word } of text.matchAll(WORD_RE)) {
    if (index > offset) return null;
    if (offset <= index + word.length) return { start: index, end: index + word.length };
  }
  return null;
}
