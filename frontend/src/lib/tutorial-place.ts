// 튜토리얼 카드를 놓을 자리 — 밝힌 곳을 덮지 않고 창 안에 다 들어가는 첫째 쪽(오른쪽 · 왼쪽 · 아래 · 위), 없으면 밝힌 곳에서 먼 아래 구석. 순수 — 재는 것은 use-tutorial.ts.

export interface Box {
  left: number;
  top: number;
  width: number;
  height: number;
}

export interface Size {
  width: number;
  height: number;
}

const GAP = 16; // px — 밝힌 곳과 카드 사이
const EDGE = 16; // px — 창 가장자리
const TOP_OFFSET = 5; // px — 밝은 테의 두께만큼 위로

const clamp = (value: number, max: number) => Math.min(Math.max(value, EDGE), Math.max(max, EDGE));

export function placeCard(target: Box | null, card: Size, view: Size): { left: number; top: number } {
  const right = view.width - card.width - EDGE; // 카드의 왼쪽이 갈 수 있는 끝
  const bottom = view.height - card.height - EDGE;
  if (target === null) return { left: Math.max(right, EDGE), top: Math.max(bottom, EDGE) };
  const besideTop = clamp(target.top - TOP_OFFSET, bottom); // 위 끝을 맞춘다 — 가운데로 맞추면 도구 줄을 밝힐 때 문서 제목을 덮는다
  const besideLeft = clamp(target.left, right);
  const sides = [
    { left: target.left + target.width + GAP, top: besideTop },
    { left: target.left - card.width - GAP, top: besideTop },
    { left: besideLeft, top: target.top + target.height + GAP },
    { left: besideLeft, top: target.top - card.height - GAP },
  ];
  const fits = ({ left, top }: { left: number; top: number }) => left >= EDGE && left <= right && top >= EDGE && top <= bottom;
  const isOnRight = target.left + target.width / 2 > view.width / 2;
  return sides.find(fits) ?? { left: isOnRight ? EDGE : Math.max(right, EDGE), top: Math.max(bottom, EDGE) };
}

/** 둘이 겹친 곳 — 없으면 null */
export function intersect(a: Box, b: Box): Box | null {
  const left = Math.max(a.left, b.left);
  const top = Math.max(a.top, b.top);
  const width = Math.min(a.left + a.width, b.left + b.width) - left;
  const height = Math.min(a.top + a.height, b.top + b.height) - top;
  return width > 0 && height > 0 ? { left, top, width, height } : null;
}
