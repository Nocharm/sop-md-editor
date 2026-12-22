// 원문 머리 칸(front matter)이 어디까지인가 — 저장된 글의 그 칸이 바뀌었는지 볼 때만 쓴다. 문서 번호 · 제목 · Rev.가 무엇인지는 서버가 읽는다.

const OPEN_RE = /^-{3,}/;
const CLOSE_RE = /\n(?: {0,3}(-{3,})|\.{3})[ \t]*(?=\n|$)/g;

/** 여는 줄부터 닫는 줄 앞까지의 글. 머리 칸이 없거나 닫히지 않았으면 빈 글 — 서버의 파서(mdit front_matter)도 그런 글은 본문으로 읽는다 */
export function readFrontMatterText(source: string): string {
  const open = OPEN_RE.exec(source);
  if (!open) return "";
  for (const close of source.matchAll(CLOSE_RE)) {
    if (close[1] === undefined || close[1].length >= open[0].length) return source.slice(0, close.index); // 여는 줄보다 짧은 ---는 닫지 않는다
  }
  return "";
}
