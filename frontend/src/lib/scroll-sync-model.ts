// 원문 ↔ 미리보기 굴림 맞추기 계산 — 미리보기 블록의 원문 줄(data-line)과 높이를 기준으로 두고 그 사이를 줄 비율로 잇는다.

export interface LineAnchor {
  line: number; // 원문 줄(0부터, 소수면 줄 안 비율)
  top: number; // 미리보기 굴림 자리(px)
}

/** 줄 차례로 놓고 줄과 높이가 모두 앞보다 커지는 기준만 남긴다 — 겹친 블록(목록 안 문단 · 표 줄)이 거꾸로 가거나 0으로 나누지 않게 */
export function normalizeAnchors(anchors: readonly LineAnchor[]): LineAnchor[] {
  const sorted = [...anchors].sort((a, b) => a.line - b.line);
  const kept: LineAnchor[] = [];
  for (const anchor of sorted) {
    const last = kept.at(-1);
    if (!last || (anchor.line > last.line && anchor.top > last.top)) kept.push(anchor);
  }
  return kept;
}

// anchors[i - 1][key] < value <= anchors[i][key]인 i(1 ≤ i < 길이) — 기준이 늘어나는 차례라 이분 탐색
function findSegmentEnd(anchors: readonly LineAnchor[], key: keyof LineAnchor, value: number): number {
  let low = 1;
  let high = anchors.length - 1;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (anchors[middle][key] < value) low = middle + 1;
    else high = middle;
  }
  return low;
}

function interpolate(anchors: readonly LineAnchor[], from: keyof LineAnchor, to: keyof LineAnchor, value: number): number {
  if (anchors.length === 0) return 0;
  const first = anchors[0];
  const last = anchors[anchors.length - 1];
  if (value <= first[from]) return first[to];
  if (value >= last[from]) return last[to];
  const end = findSegmentEnd(anchors, from, value);
  const a = anchors[end - 1];
  const b = anchors[end];
  return a[to] + ((b[to] - a[to]) * (value - a[from])) / (b[from] - a[from]);
}

/** 원문 줄 → 미리보기 굴림 자리. anchors는 normalizeAnchors를 거친 것 */
export function findPreviewTop(anchors: readonly LineAnchor[], line: number): number {
  return interpolate(anchors, "line", "top", line);
}

/** 미리보기 굴림 자리 → 원문 줄(0부터, 내림) */
export function findSourceLine(anchors: readonly LineAnchor[], top: number): number {
  return Math.floor(interpolate(anchors, "top", "line", top));
}

const REVEAL_MARGIN_PX = 24; // 글 한 줄쯤 — 칸 끝에 걸친 줄은 보인 것으로 치지 않는다

/**
 * 커서 줄의 글(미리보기 자리 y)이 칸 안에 보이게 할 굴림 자리 — 이미 보이면 null.
 * 보이지 않으면 원문의 그 줄과 같은 높이(besideTop, 원문 칸 위에서 px)에 나란히 세운다.
 */
export function findRevealTop(y: number, pane: { scrollTop: number; height: number }, besideTop: number): number | null {
  const isSeen = y >= pane.scrollTop && y + REVEAL_MARGIN_PX <= pane.scrollTop + pane.height;
  if (isSeen) return null;
  return Math.max(0, y - Math.min(Math.max(besideTop, REVEAL_MARGIN_PX), Math.max(REVEAL_MARGIN_PX, pane.height - REVEAL_MARGIN_PX * 2)));
}
