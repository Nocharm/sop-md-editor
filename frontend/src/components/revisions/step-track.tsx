// 작성에서 발행까지 — 다섯 단계를 한 줄로(설계 S18). 어디까지 왔는지는 서버(steps)가 정하고, 아래 작은 글은 그 단계에서 남은 것(상태 이름 · 검토 차수 · EQUIS 버전)이다.
"use client";

import { Icon } from "@/components/ui/icons";
import type { RevisionDetail, RevisionStep } from "@/lib/api-documents";
import { useT, type Translate } from "@/lib/i18n";

const MARK_CLASS: Record<RevisionStep["state"], string> = {
  done: "bg-primary text-on-primary",
  now: "bg-accent text-on-accent",
  todo: "border-[1.5px] border-line-2 text-ink-3",
  skipped: "border-[1.5px] border-line-2 text-ink-3",
};

function describeStep(step: RevisionStep, revision: RevisionDetail, t: Translate): string {
  if (step.state === "now") return t("step.now");
  if (step.state === "skipped") return t("step.skipped");
  if (step.key === "write") return t("revision.state.draft");
  if (step.key === "confirm") return t("revision.state.frozen");
  if (step.key === "publish") return t("revision.state.published");
  if (step.key === "review") return step.state === "done" && revision.review.closed_no !== null ? t("step.review-done", { no: revision.review.closed_no }) : t("step.optional");
  if (step.state === "todo") return "";
  return revision.equis_match ? `${revision.equis_match.version} ${revision.equis_match.status}` : t("step.done");
}

export function StepTrack({ revision }: { revision: RevisionDetail }) {
  const t = useT();
  return (
    <ol data-testid="step-track" aria-label={t("step.label")} className="grid grid-cols-2 gap-x-4 gap-y-3.5 rounded-md border border-line bg-surface px-5 py-4 sm:grid-cols-3 lg:grid-cols-5">
      {revision.steps.map((step, index) => (
        <li
          key={step.key}
          data-testid={`step-${step.key}`}
          data-state={step.state}
          aria-current={step.state === "now" ? "step" : undefined}
          className="grid grid-cols-[1.75rem_minmax(0,1fr)] items-center gap-2.5"
        >
          <span className={`inline-flex size-7 items-center justify-center rounded-full text-sm font-semibold transition-colors duration-(--dur-slow) ${MARK_CLASS[step.state]}`}>
            {step.state === "done" ? <Icon name="check" className="size-3.5" /> : step.state === "skipped" ? <span aria-hidden="true">-</span> : index + 1}
          </span>
          <span className="min-w-0 leading-snug">
            <span className={`block text-sm font-semibold ${step.state === "todo" || step.state === "skipped" ? "text-ink-3" : ""}`}>{t(`step.${step.key}`)}</span>
            <span className={`block text-xs ${step.state === "now" ? "font-semibold text-accent-soft-ink" : "text-ink-3"}`}>{describeStep(step, revision, t)}</span>
          </span>
        </li>
      ))}
    </ol>
  );
}
