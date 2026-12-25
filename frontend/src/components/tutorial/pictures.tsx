// 튜토리얼 카드의 그림 — 작성자는 편집기와 할 일 카드, 검토자는 문서에 단 수정 제안. 장식이라 읽는 기계에는 숨긴다. 색은 토큰만, 그림 속 낱말은 화면 언어를 따른다.
"use client";

import type { ReactNode } from "react";

import type { PracticeRole } from "@/lib/api-practice";
import { useT } from "@/lib/i18n";

function Canvas({ children }: { children: ReactNode }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 260 132" className="block w-full">
      {children}
    </svg>
  );
}

function Line({ x, y, width, tone = "fill-line-2", thick = 4 }: { x: number; y: number; width: number; tone?: string; thick?: number }) {
  return <rect x={x} y={y} width={width} height={thick} rx={thick / 2} className={tone} />;
}

function AuthorPicture() {
  const t = useT();
  return (
    <Canvas>
      <rect x="14" y="14" width="122" height="104" rx="3" className="fill-surface stroke-line-2" />
      <text x="24" y="33" fontSize="10" className="fill-accent font-bold">4</text>
      <text x="34" y="33" fontSize="10" className="fill-ink font-bold">{t("tutorial.pic.chapter")}</text>
      <Line x={24} y={82} width={78} />
      <Line x={24} y={92} width={60} />
      <Line x={24} y={102} width={84} />
      <rect x="20" y="42" width="110" height="24" rx="3" strokeWidth="2.4" className="fill-surface stroke-accent" />
      <Line x={28} y={52} width={64} tone="fill-ink-2" />
      <rect x="95" y="48" width="1.8" height="12" className="fill-accent" />
      <path d="M130 54h22" strokeWidth="1.6" className="stroke-accent" />
      <rect x="152" y="30" width="94" height="66" rx="3" className="fill-primary" />
      <rect x="152" y="30" width="4" height="66" className="fill-accent" />
      <text x="164" y="48" fontSize="8" className="fill-on-primary/70">2 / 10</text>
      <text x="164" y="62" fontSize="10" className="fill-on-primary font-bold">{t("tutorial.pic.write")}</text>
      <Line x={164} y={70} width={62} thick={3} tone="fill-on-primary/35" />
      <Line x={164} y={77} width={48} thick={3} tone="fill-on-primary/35" />
      <rect x="210" y="82" width="28" height="9" rx="2" className="fill-on-primary" />
      <text x="224" y="89" fontSize="6.5" textAnchor="middle" className="fill-primary font-bold">{t("tutorial.next")}</text>
    </Canvas>
  );
}

function ReviewerPicture() {
  const t = useT();
  return (
    <Canvas>
      <rect x="24" y="12" width="104" height="108" rx="2" className="fill-surface stroke-line-2" />
      <text x="34" y="31" fontSize="9.5" className="fill-ink font-bold">{`5.3 ${t("tutorial.pic.clause")}`}</text>
      <Line x={34} y={40} width={82} />
      <rect x="31" y="50" width="66" height="11" rx="2" className="fill-review-mark" />
      <Line x={34} y={53.5} width={60} tone="fill-status-draft-ink" />
      <Line x={34} y={68} width={74} />
      <path d="M34 82h26v12h-26zM82 82h26v12h-26zM60 88h20M76 85l4 3-4 3" className="fill-none stroke-ink-3" />
      <Line x={34} y={104} width={58} />
      <path d="M98 55h42" strokeDasharray="2 2.5" className="stroke-status-draft-ink" />
      <rect x="140" y="28" width="104" height="54" rx="4" className="fill-surface stroke-status-draft-ink" />
      <text x="150" y="44" fontSize="9" className="fill-ink font-bold">{t("review.suggestion")}</text>
      <Line x={150} y={52} width={40} tone="fill-danger-line" />
      <Line x={194} y={52} width={38} tone="fill-status-published-line" />
      <Line x={150} y={62} width={70} />
      <Line x={150} y={70} width={46} />
      <rect x="180" y="92" width="64" height="19" rx="3" className="fill-primary" />
      <text x="212" y="105" fontSize="9.5" textAnchor="middle" className="fill-on-primary font-semibold">{t("tutorial.pic.done")}</text>
    </Canvas>
  );
}

export function RolePicture({ role }: { role: PracticeRole }) {
  return role === "author" ? <AuthorPicture /> : <ReviewerPicture />;
}
