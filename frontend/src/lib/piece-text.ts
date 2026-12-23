// 글 조각에 남은 마크다운 표시(순수) — 링크의 대괄호와 주소, 굵게의 별표가 어디인지. 초안 확인과 보고서의 수정안은 원문 조각을 그대로 다루니, 읽는 글과 표시를 가려 보이게 한다.
// 보기일 뿐 판정이 아니다 — 답이 링크를 지켰는지는 backend app/ai/replies.py가 본다.
import type { PairPiece } from "./api-report";

const SYNTAX_RE = /(?<!\\)\[([^[\]]+)\]\([^()\s]*\)|(?<!\\)\*\*/g; // [이름표](주소) · **

export interface PiecePart {
  text: string;
  isMarked: boolean; // 앱이 칠할 숫자 · 단위
  isSyntax: boolean; // 읽는 글이 아닌 표시
  isLink: boolean;
  isStrong: boolean;
}

type Range = readonly [from: number, to: number];

/** 글을 칠할 곳과 표시의 경계에서 나눈다 — 이어 붙이면 처음 글이다. 짝이 없는 **는 글이다 */
export function splitPiece({ text, marks }: Pick<PairPiece, "text" | "marks">): PiecePart[] {
  const [syntax, links, strongs]: Range[][] = [[], [], []];
  let opened: number | null = null;
  for (const found of text.matchAll(SYNTAX_RE)) {
    const [from, to] = [found.index, found.index + found[0].length];
    if (found[1] !== undefined) {
      const labelEnd = from + 1 + found[1].length;
      links.push([from + 1, labelEnd]);
      syntax.push([from, from + 1], [labelEnd, to]);
    } else if (opened === null) opened = from;
    else {
      strongs.push([opened + 2, from]);
      syntax.push([opened, opened + 2], [from, to]);
      opened = null;
    }
  }
  const cuts = [...new Set([0, text.length, ...[...marks, ...syntax, ...links, ...strongs].flat()])].sort((a, b) => a - b);
  const holds = (ranges: readonly Range[], from: number) => ranges.some(([start, end]) => start <= from && from < end);
  return cuts.slice(0, -1).map((from, index) => ({
    text: text.slice(from, cuts[index + 1]),
    isMarked: holds(marks, from),
    isSyntax: holds(syntax, from),
    isLink: holds(links, from),
    isStrong: holds(strongs, from),
  }));
}

/** 표시를 걷은 읽는 글 */
export function readPieceText(text: string): string {
  return splitPiece({ text, marks: [] }).map((part) => (part.isSyntax ? "" : part.text)).join("");
}
