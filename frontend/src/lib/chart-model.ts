// 작은 그래프들의 셈(순수) — 세로축 눈금 · 추세선의 점 · 말풍선의 자리. 색과 꼴은 components/charts가, 글은 부르는 쪽이 정한다.

const MAX_GAPS = 4; // 눈금 사이의 수 — 늘리면 가로줄이 막대보다 눈에 띈다

/** 세로 막대 하나 */
export interface ChartColumn {
  key: string;
  value: number;
  name: string; // 말풍선과 낭독의 이름 — "12-22 화"
  text: string; // 값을 글로 — "15명"
  tick?: string; // 가로축에 적을 글, 없으면 비운다
  isFaint?: boolean; // 흐리게 — 주말처럼 나란히 견줄 날이 아닌 것
}

/** 0에서 가장 큰 값을 덮는 데까지 — 1 · 2 · 5와 그 열 배들로. 수를 세는 그래프라 1보다 잘게 나누지 않는다 */
export function buildTicks(max: number): number[] {
  const rough = Math.max(max, 1) / MAX_GAPS;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = Math.max(1, ([1, 2, 5].find((unit) => unit * power >= rough) ?? 10) * power);
  return Array.from({ length: Math.ceil(Math.max(max, 1) / step) + 1 }, (_, index) => index * step);
}

/** 추세선의 점 — 바닥은 늘 0이다. 가장 작은 값을 바닥으로 두면 작은 흔들림이 큰 오르내림으로 보인다 */
export function placeSparkPoints(values: readonly number[], width: number, height: number): { x: number; y: number }[] {
  const max = Math.max(1, ...values);
  const gap = values.length > 1 ? width / (values.length - 1) : 0;
  return values.map((value, index) => ({ x: index * gap, y: height - (value / max) * height }));
}

/** 말풍선을 막대 가운데(0~100%)에서 옆으로 옮길 몫(제 너비의 %) — 양 끝에서는 그래프 밖으로 나가지 않게 안쪽으로 눕힌다 */
export function getTipShift(center: number): number {
  if (center < 8) return -12;
  return center > 92 ? -88 : -50;
}
