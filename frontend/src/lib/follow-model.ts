// 크게 대조의 굴림 맞추기 계산(순수) — 같은 문단이 원본과 미리보기의 어디에 있는지의 짝을 기준으로, 한쪽이 선 자리에서 다른 쪽이 설 자리를 낸다. 사이는 높이의 비율로 잇는다(scroll-sync-model).
import { pickLongestOrder } from "./print-match";
import { findPreviewTop, findSourceLine, normalizeAnchors, type LineAnchor } from "./scroll-sync-model";

/** 문단 하나의 두 자리(저마다 굴림 칸 안의 px) */
export interface BesidePair {
  original: number;
  preview: number;
}

export type BesideSide = keyof BesidePair;

/** 굴림 칸의 지금 — bottom은 더 굴릴 수 있는 만큼 */
export interface PaneSpot {
  scrollTop: number;
  height: number;
  bottom: number;
}

const LAST_SHARE = 0.6; // 끝까지 갔을 때 마지막 문단을 칸의 어디쯤에 — 맨 아래에 걸치면 그 문단의 첫 줄만 보인다

/** 차례가 어긋난 짝(잘못 찾은 자리, 두 단의 문서)을 뺀 기준 — 하나가 멀리 튀어도 나머지는 남는다. 원본의 자리를 line, 미리보기의 자리를 top에 */
export function buildFollowAnchors(pairs: readonly BesidePair[]): LineAnchor[] {
  const sorted = pairs.map(({ original, preview }) => [original, preview] as const).sort(([a], [b]) => a - b);
  return normalizeAnchors(pickLongestOrder(sorted).map(([line, top]) => ({ line, top })));
}

/** from이 이렇게 섰을 때 다른 쪽이 설 자리 — 맨 위에 걸친 문단을 맨 위에. from이 끝까지 갔으면 다른 쪽도 마지막 문단이 보이게(글의 밀도가 달라 맨 위만 맞추면 끝이 안 보인다). 기준이 없으면 null */
export function findFollowTop(anchors: readonly LineAnchor[], from: BesideSide, spot: PaneSpot, otherHeight: number): number | null {
  const last = anchors.at(-1);
  if (!last) return null;
  const top = from === "preview" ? findSourceLine(anchors, spot.scrollTop) : findPreviewTop(anchors, spot.scrollTop);
  const isAtEnd = spot.scrollTop > 0 && spot.bottom <= 1; // 반올림 여유
  return isAtEnd ? Math.max(top, (from === "preview" ? last.line : last.top) - otherHeight * LAST_SHARE) : top;
}
