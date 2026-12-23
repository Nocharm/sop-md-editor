// 출력물 보기의 순수 계산 — 배율(맞춤 · 단계), 종이마다의 자리, 지금 보는 쪽과 그려 둘 쪽. 길이는 화면 px, 종이의 크기는 pt.
import type { Box } from "./reveal-model";

export interface PaperSize {
  width: number; // pt
  height: number;
}

/** "fit"이면 종이마다 칸 폭에, 수면 그 배율로(1 = 100 %) */
export type PrintZoom = "fit" | number;

export const CSS_PER_POINT = 96 / 72; // 100 %일 때 1 pt의 화면 px
export const PAGE_GAP = 16; // px — 종이 둘레와 사이
const ZOOM_STEPS = [0.5, 0.67, 0.75, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2, 2.5, 3];
const MAX_FIT = 2; // 칸이 아주 넓어도 종이를 이보다 크게 늘리지 않는다
const MIN_FIT = 0.2;

/** 종이의 배율 — 맞춤은 종이마다 따로 잰다: 가로 종이 한 장 때문에 세로 종이까지 작아지지 않게(원본 Word 칸과 같다). room을 모르면 100 % */
export function pickScale(zoom: PrintZoom, pageWidth: number, room: number): number {
  if (zoom !== "fit") return zoom;
  const free = room - PAGE_GAP * 2;
  if (free <= 0 || pageWidth <= 0) return 1;
  return Math.min(Math.max(free / (pageWidth * CSS_PER_POINT), MIN_FIT), MAX_FIT);
}

/** 지금 배율에서 한 단계 — 맞춤의 어중간한 배율에서도 바로 위 · 아래 단계로 간다. 끝이면 그대로 */
export function stepZoom(scale: number, direction: 1 | -1): number {
  const slack = 0.005; // 75 %와 74.9 %를 같은 단계로
  if (direction === 1) return ZOOM_STEPS.find((step) => step > scale + slack) ?? ZOOM_STEPS[ZOOM_STEPS.length - 1];
  return ZOOM_STEPS.findLast((step) => step < scale - slack) ?? ZOOM_STEPS[0];
}

export function formatPercent(scale: number): string {
  return `${Math.round(scale * 100)}%`;
}

/** 위에서 아래로 놓은 종이마다의 자리(굴림 칸 안) — 가로는 칸이 가운데 놓는다 */
export function layOutPages(pages: readonly PaperSize[], scales: readonly number[]): Box[] {
  let top = PAGE_GAP;
  return pages.map((page, index) => {
    const k = scales[index] * CSS_PER_POINT;
    const box = { top, left: 0, width: page.width * k, height: page.height * k };
    top += box.height + PAGE_GAP;
    return box;
  });
}

/** 그 높이에 걸린 종이 — 종이 사이면 바로 위의 것, 비었으면 0 */
export function findPageAt(layout: readonly Box[], y: number): number {
  const found = layout.findLastIndex(({ top }) => top <= y);
  return Math.max(found, 0);
}

/** 그려 둘 종이(첫 · 끝 번호) — 보이는 곳과 그 위아래 한 화면. 200쪽 문서가 캔버스 200개를 쥐지 않게 */
export function findNearPages(layout: readonly Box[], scrollTop: number, height: number): readonly [number, number] {
  return [findPageAt(layout, scrollTop - height), findPageAt(layout, scrollTop + height * 2)];
}

const MAX_CANVAS_PIXELS = 16_000_000; // 캔버스 하나의 화소 — RGBA로 64 MB. A4를 화소 배율 2로 300 %까지 그대로 그리고, 넘으면 덜 또렷하게 그린다

/** 캔버스의 화소 배율 — 화면의 것 그대로, 너무 큰 종이만 줄인다 */
export function pickPixelRatio(width: number, height: number, screenRatio: number): number {
  const area = width * height;
  return area > 0 ? Math.min(screenRatio, Math.sqrt(MAX_CANVAS_PIXELS / area)) : screenRatio;
}
