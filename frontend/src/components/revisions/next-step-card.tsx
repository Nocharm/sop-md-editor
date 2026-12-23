// 지금 할 일 카드 — 단계 하나를 큰 글 한 줄과 까닭 한 줄로, 오른쪽에 그 일을 하는 단추(부르는 쪽이 넣는다). 할 수 없는 사람에게는 같은 자리에 지금 모습을 적는다(설계 S18).
"use client";

import type { ReactNode } from "react";

import type { RevisionDetail } from "@/lib/api-documents";
import { useT, type Translate } from "@/lib/i18n";
import { countOpenThreads, findNextStep, type NextStep } from "@/lib/next-step-model";
import { formatShortDate } from "@/lib/review-model";
import { useKstToday } from "@/lib/use-kst-today";

import { EquisRecheck } from "./equis-recheck";

function describeBody(step: NextStep, revision: RevisionDetail, canAct: boolean, today: string, t: Translate): string {
  if (!canAct && (step === "write" || step === "check-word")) {
    return t("next-step.written-by", { names: [...new Set(revision.sources.map((source) => source.author_name || source.author_login))].join(", ") });
  }
  const match = revision.equis_match ?? null;
  if (step === "review") {
    const count = countOpenThreads(revision);
    const due = revision.review.round?.due_on ?? null;
    const open = count === 0 ? t("next-step.review.none") : t("next-step.review.count", { count });
    return due === null ? open : `${t("next-step.review.due", { due: formatShortDate(due, today) })} · ${open}`;
  }
  if (step === "register" && !revision.equis) return t("next-step.register.by-hand");
  if (match && step === "wait-approval") return t("next-step.wait-approval.body", { version: match.version, status: match.status });
  if (match && step === "publish") {
    const found = t("next-step.publish.body", { version: match.version, status: match.status });
    return match.approved_on && match.effective_on ? `${found} ${t("revision.dates", { approved: match.approved_on, effective: match.effective_on })}` : found;
  }
  return t(`next-step.${step}.body`);
}

interface NextStepCardProps {
  revision: RevisionDetail;
  onChecked: () => void; // EQUIS를 다시 물었다 — 판을 다시 읽는다
  children: ReactNode; // 단추
}

export function NextStepCard({ revision, onChecked, children }: NextStepCardProps) {
  const t = useT();
  const today = useKstToday();
  const step = findNextStep(revision);
  const canAct = step !== "done" && revision.actions.length > 0; // 판 단추가 하나라도 있는 사람이 이 판을 끌고 가는 사람이다(서버 판정)
  const isWaiting = step === "register" || step === "wait-approval";
  return (
    <section
      data-testid="next-step"
      data-step={step}
      aria-label={t("next-step.label")}
      className={`flex flex-wrap items-center gap-x-6 gap-y-3 rounded-md border px-5 py-4 ${canAct ? "border-accent bg-accent-soft/35" : "border-line-2 bg-sunken"}`}
    >
      <div className="min-w-0 flex-[1_1_24rem]">
        <h2 className="text-lg leading-snug font-semibold tracking-tight">{canAct ? t("next-step.mine", { what: t(`next-step.${step}.do`) }) : t(`next-step.${step}.state`)}</h2>
        <p className="mt-0.5 text-sm text-ink-2">{describeBody(step, revision, canAct, today, t)}</p>
        {isWaiting && revision.equis ? <EquisRecheck info={revision.equis} onChecked={onChecked} /> : null}
      </div>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </section>
  );
}
