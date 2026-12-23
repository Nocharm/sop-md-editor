// 다른 낱말의 자리 찾기 — 서버가 알린 낱말(숫자 "30" · 의심의 "Do not")이 화면의 글에서 어디인지. DOM은 읽기만 한다.

/** 숫자는 더 긴 숫자의 가운데가 아니어야 한다 — "20"을 "120"이나 "20.5"에서 칠하지 않게 */
function isWhole(text: string, start: number, end: number): boolean {
  if (!/^[\d.,]+$/.test(text.slice(start, end))) return true;
  return !/[\d.]/.test(text.charAt(start - 1)) && !/^(\d|[.,]\d)/.test(text.slice(end, end + 2));
}

/** 낱말마다 그 글에 선 자리 모두 — 글 노드 하나 안에서만 찾는다(꾸밈 글이 가른 낱말은 칠하지 않는다) */
export function findWordRanges(root: Element, words: readonly string[]): Range[] {
  const wanted = words.filter((word) => word.trim() !== "");
  if (wanted.length === 0) return [];
  const ranges: Range[] = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const text = node.textContent ?? "";
    if (node.parentElement?.closest(".md-number")) continue; // 조항 번호는 글이 아니다
    for (const word of wanted) {
      for (let at = text.indexOf(word); at !== -1; at = text.indexOf(word, at + word.length)) {
        if (!isWhole(text, at, at + word.length)) continue;
        const range = document.createRange();
        range.setStart(node, at);
        range.setEnd(node, at + word.length);
        ranges.push(range);
      }
    }
  }
  return ranges;
}
