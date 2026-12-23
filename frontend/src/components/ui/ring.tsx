// 고리 — 얼마나 됐는지를 한눈에. 가운데 글(퍼센트 …)은 부르는 쪽이 넣고, 수는 늘 곁의 글이 말한다(읽는 기계에는 숨긴다).
import type { ReactNode } from "react";

interface RingProps {
  share: number; // 0~1
  size: number; // px
  thickness: number; // px
  children?: ReactNode;
}

export function Ring({ share, size, thickness, children }: RingProps) {
  const radius = (size - thickness) / 2;
  const length = 2 * Math.PI * radius;
  const shown = Math.min(Math.max(share, 0), 1);
  return (
    <span aria-hidden="true" className="relative inline-flex shrink-0 items-center justify-center" style={{ width: size, height: size }}>
      <svg viewBox={`0 0 ${size} ${size}`} className="absolute inset-0 -rotate-90 fill-none">
        <circle cx={size / 2} cy={size / 2} r={radius} strokeWidth={thickness} className="stroke-accent-soft" />
        {shown > 0 ? (
          <circle cx={size / 2} cy={size / 2} r={radius} strokeWidth={thickness} strokeLinecap="round" strokeDasharray={`${length * shown} ${length}`} className="stroke-accent transition-[stroke-dasharray] duration-500" />
        ) : null}
      </svg>
      <span className="relative font-semibold tracking-tight tabular-nums">{children}</span>
    </span>
  );
}
