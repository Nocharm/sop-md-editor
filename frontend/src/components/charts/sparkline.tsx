// 작은 추세선 — 큰 숫자 곁에서 오르내림만 보인다. 축이 없어 값은 label이 말한다(낭독, 올리면 브라우저의 설명).
import { placeSparkPoints } from "@/lib/chart-model";

const WIDTH = 84;
const HEIGHT = 20;
const EDGE = 6; // 끝점(반지름 4)과 그 둘레의 흰 고리(2)가 잘리지 않게

interface SparklineProps {
  values: readonly number[]; // 오래된 것부터
  label: string;
}

export function Sparkline({ values, label }: SparklineProps) {
  const points = placeSparkPoints(values, WIDTH, HEIGHT);
  const last = points.at(-1);
  if (!last) return null;
  return (
    <svg role="img" aria-label={label} viewBox={`${-EDGE} ${-EDGE} ${WIDTH + EDGE * 2} ${HEIGHT + EDGE * 2}`} width={WIDTH + EDGE * 2} height={HEIGHT + EDGE * 2} fill="none" className="shrink-0">
      <title>{label}</title>
      <polyline points={points.map(({ x, y }) => `${x},${y}`).join(" ")} strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" className="stroke-accent/50" />
      {/* 고리는 점 바깥에만 — 선을 먼저 그리고 그 위를 채운다 */}
      <circle cx={last.x} cy={last.y} r={4} strokeWidth={4} paintOrder="stroke" className="fill-accent stroke-surface" />
    </svg>
  );
}
