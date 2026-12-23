// 지금 할 일 카드 — 단계의 그림과 큰 글 한 줄, 그 아래 아는 것을 칩으로(기한 · 남은 의견 · EQUIS의 상태와 날짜), 오른쪽에 그 일을 하는 단추(부르는 쪽이 넣는다). 할 수 없는 사람에게는 같은 자리에 지금 모습을 적는다(설계 S18 · S33).
"use client";

import type { ReactNode } from "react";

import { IconTile, type TileTone } from "@/components/ui/icon-tile";
import type { IconName } from "@/components/ui/icons";
import { Tag } from "@/components/ui/tag";
import type { RevisionDetail } from "@/lib/api-documents";
import { useT } from "@/lib/i18n";
import { countOpenThreads, findNextStep, type NextStep } from "@/lib/next-step-model";
import { countDaysLeft, formatShortDate } from "@/lib/review-model";
import { useKstToday } from "@/lib/use-kst-today";

import { EquisRecheck } from "./equis-recheck";
import { RevisionDates } from "./revision-dates";

const STEP_ICONS: Record<NextStep, IconName> = {
  "check-word": "compare",
  write: "edit",
  review: "chat",
  confirm: "lock",
  register: "upload",
  "wait-approval": "clock",
  publish: "check",
  done: "check",
};

/** 그 단계에서 아는 것 — 칩이거나, 칩으로 말할 것이 없으면 한 줄 */
function StepFacts({ step, revision, canAct, onChecked }: { step: NextStep; revision: RevisionDetail; canAct: boolean; onChecked: () => void }) {
  const t = useT();
  const today = useKstToday();
  const { equis = null, equis_match: match = null } = revision;

  if (!canAct && (step === "write" || step === "check-word")) {
    return <Tag icon="person">{t("next-step.written-by", { names: [...new Set(revision.sources.map((source) => source.author_name || source.author_login))].join(", ") })}</Tag>;
  }
  if (step === "review") {
    const count = countOpenThreads(revision);
    const due = revision.review.round?.due_on ?? null;
    return (
      <>
        {due === null ? null : (
          <Tag tone={countDaysLeft(due, today) < 0 ? "bad" : "plain"} icon="calendar">
            {t("next-step.review.due", { due: formatShortDate(due, today) })}
          </Tag>
        )}
        <Tag tone={count === 0 ? "ok" : "accent"} icon="chat">
          {count === 0 ? t("next-step.review.none") : t("next-step.review.count", { count })}
        </Tag>
      </>
    );
  }
  if (match && step === "publish") {
    return (
      <>
        <Tag tone="ok" icon="check">{`EQUIS ${match.version} ${match.status}`}</Tag>
        <RevisionDates dates={match} />
      </>
    );
  }
  if (equis && (step === "register" || step === "wait-approval")) {
    return (
      <>
        {match ? <Tag tone="accent" icon="clock">{`EQUIS ${match.version} ${match.status}`}</Tag> : null}
        <Tag testId="equis-delay" icon="clock" title={t("equis.delay.why")}>
          {t("equis.delay")}
        </Tag>
        <EquisRecheck info={equis} onChecked={onChecked} />
      </>
    );
  }
  return <span className="text-sm text-ink-2">{t(step === "register" ? "next-step.register.by-hand" : `next-step.${step}.body`)}</span>;
}

interface NextStepCardProps {
  revision: RevisionDetail;
  onChecked: () => void; // EQUIS를 다시 물었다 — 판을 다시 읽는다
  children: ReactNode; // 단추
}

export function NextStepCard({ revision, onChecked, children }: NextStepCardProps) {
  const t = useT();
  const step = findNextStep(revision);
  const canAct = step !== "done" && revision.actions.length > 0; // 판 단추가 하나라도 있는 사람이 이 판을 끌고 가는 사람이다(서버 판정)
  let tone: TileTone = canAct ? "accent" : "plain";
  if (step === "done") tone = "ok";
  return (
    <section
      data-testid="next-step"
      data-step={step}
      aria-label={t("next-step.label")}
      className={`flex flex-wrap items-center gap-x-6 gap-y-3 rounded-md border px-5 py-4 ${canAct ? "border-accent bg-accent-soft/35" : "border-line-2 bg-sunken"}`}
    >
      <div className="flex min-w-0 flex-[1_1_24rem] items-center gap-4">
        <IconTile name={STEP_ICONS[step]} tone={tone} />
        <div className="min-w-0">
          <h2 className="text-lg leading-snug font-semibold tracking-tight">{canAct ? t(`next-step.${step}.do`) : t(`next-step.${step}.state`)}</h2>
          <div className="mt-1 flex flex-wrap items-center gap-1.5">
            <StepFacts step={step} revision={revision} canAct={canAct} onChecked={onChecked} />
          </div>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">{children}</div>
    </section>
  );
}
