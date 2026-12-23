// 짝 보기의 행을 보이게 굴리기와, 지금 읽을 만큼 보이는지 — 화면 위에 붙은 표의 머리(얇은 줄 + 언어 이름)가 가리는 만큼은 뺀다. 순수 DOM 함수.

const HEAD_ROOM = 112; // px — 붙은 머리가 가장 높을 때(얇은 줄 44 + 언어 이름 37)보다 넉넉히, 행의 scroll-mt-28과 같게. 줄이면 위로 옮겨 간 행이 머리 밑에 숨는다
const MIN_SEEN = 24; // px — 글 한 줄. 이만큼도 안 보이는 행은 읽을 수 없다

/** 읽을 만큼 보이는가 — 붙은 머리는 표에 하나뿐이라 문서에서 찾는다(data-pairs-head) */
export function isRowSeen(row: Element): boolean {
  const { top, bottom } = row.getBoundingClientRect();
  const headBottom = document.querySelector("[data-pairs-head]")?.getBoundingClientRect().bottom ?? 0;
  return Math.min(bottom, window.innerHeight) - Math.max(top, headBottom) >= Math.min(bottom - top, MIN_SEEN);
}

/** 창보다 긴 행은 첫머리부터 — 가운데나 가까운 끝에 맞추면 읽기 시작할 곳이 화면 밖이다 */
export function scrollToRow(row: Element, align: ScrollLogicalPosition): void {
  const isTall = row.getBoundingClientRect().height > window.innerHeight - HEAD_ROOM;
  row.scrollIntoView({ block: isTall ? "start" : align });
}

/** 다른 화면에서 이 행을 찾아왔을 때 — 이미 온전히 보이면 그대로 둔다 */
export function revealRow(row: Element): void {
  const { top, bottom } = row.getBoundingClientRect();
  if (top < HEAD_ROOM || bottom > window.innerHeight) scrollToRow(row, "center");
}
