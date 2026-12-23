// 짝 보기의 AI 줄 — 언어마다 초안 만들기, 확인할 초안 수(누르면 다음 초안으로)와 한 문단씩 확인하는 화면으로 가는 단추, 돌리는 동안의 진행 · 멈춤 · 못 만든 것, 알림이 달린 행의 수(누르면 그 첫 행으로), 안 된 까닭. 수와 할 수 있는 일은 서버가 보낸 AiState만 그린다.
// 진행은 role="status"에 둬 화면을 읽어 주는 프로그램이 답이 올 때마다 말한다 — 그 자리는 글이 비어도 늘 있어야 말로 전해진다. AI가 꺼졌으면 만들기만 없고 확인할 초안은 그대로다.
"use client";

import Link from "next/link";

import { Button, buttonClass } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { Menu } from "@/components/ui/menu";
import { buildCheckPlan, buildDraftPlan, countDone, describeAiError, isWaitingForRoom, type AiRun, type AiRunPlan } from "@/lib/ai-run-model";
import { describeApiError } from "@/lib/api";
import type { AiState } from "@/lib/api-ai";
import { readBlockText } from "@/lib/block-text";
import { useT, type Translate } from "@/lib/i18n";
import { MESSAGES } from "@/lib/i18n-messages";
import { LANG_ORDER, pickOtherLang } from "@/lib/lang-switch-model";
import { listSkipped, type FailedRow, type PairView } from "@/lib/pairs-model";
import { toSingleLine } from "@/lib/review-model";
import type { SettleFailure } from "@/lib/use-pair-work";

interface AiBarProps {
  state: AiState | null; // 아직 못 읽었으면 null
  stateError: unknown;
  run: AiRun | null;
  view: PairView;
  settleFailure: SettleFailure | null;
  dismissFailure: unknown; // "문제없음"을 닫지 못한 까닭, 없으면 null
  onStart: (plan: AiRunPlan) => void;
  onStop: () => void;
  onGoTo: (blockId: string) => void;
  onNextDraft: () => void;
  draftsHref: string; // 한 문단씩 크게 확인하는 화면
}

/** 멈췄거나 못 하게 됐으면 얼마나 했는지 적지 않는다 — 끊긴 묶음이 들어갔을 수 있어 수가 틀릴 수 있다. 남은 수는 다시 읽은 만들기 단추에 있다 */
function describeRun(run: AiRun, state: AiState | null, t: Translate): string | null {
  if (run.status === "failed") return null; // 까닭이 아래에 있다
  if (run.status === "stopped") return t(run.target.kind === "check" ? "pairs.ai.stopped-check" : "pairs.ai.stopped");
  const progress = t(`pairs.ai.progress.${run.target.kind}`, { done: countDone(run), total: run.total });
  const unasked = run.target.kind === "check" ? (state?.check.unseen ?? 0) : 0; // 서버가 센 안 본 짝 — 답에 없었거나 그사이 글이 바뀐 것까지, 다 본 것처럼 끝나지 않게
  if (run.status === "done") return [progress, t("pairs.ai.done"), ...(unasked > 0 ? [t("pairs.ai.check-left", { n: unasked })] : [])].join(" · ");
  return isWaitingForRoom(run) ? `${progress} · ${t("rule.ai_busy")}` : progress;
}

/** 못 만든 행을 알아볼 글 — 옮길 원문은 다른 언어 쪽에 있다. HTML은 읽기만 하고 화면에 넣지 않는다 */
function readFailedText({ row, lang }: FailedRow): string {
  const other = pickOtherLang(LANG_ORDER, lang);
  const html = (other && row[other]?.html) ?? row[lang]?.html ?? "";
  return toSingleLine(readBlockText(new DOMParser().parseFromString(html, "text/html").body)) || row.block_id;
}

/** 번역 확인의 수 — 의심이 없는 짝에는 표시를 달지 않으니 본 수는 여기 머리에만 있다. AI가 꺼진 서버는 이미 있는 의심만 */
function describeCheckSummary(state: AiState, t: Translate): string {
  const { suspects, seen, unseen } = state.check;
  if (!state.is_on) return t("pairs.ai.check-summary-off", { suspects, unseen });
  return t("pairs.ai.check-summary", { suspects, seen, unseen });
}

export function AiBar({ state, stateError, run, view, settleFailure, dismissFailure, onStart, onStop, onGoTo, onNextDraft, draftsHref }: AiBarProps) {
  const t = useT();
  const { writable, draftCount, failures, changedIds } = view;
  const isRunning = run?.status === "running";
  const plans = state?.is_on ? writable.map((lang) => ({ lang, plan: buildDraftPlan(state, lang) })) : [];
  const checkPlan = state?.is_on && state.can_check ? buildCheckPlan(state) : null;
  const hasPlan = checkPlan !== null || plans.some(({ plan }) => plan !== null);
  const hasCheckRun = run?.target.kind === "check";
  // 읽기만 하는 사람 · 얼린 판은 본 짝이 0이어도 안 본 수가 있다. AI가 꺼졌으면 이미 있는 의심이 있을 때만
  const hasSummary = state !== null && !isRunning && (state.is_on ? state.check.seen > 0 || state.check.suspects > 0 || state.check.unseen > 0 || hasCheckRun : state.check.suspects > 0);
  const skipped = state?.is_on && hasSummary ? listSkipped(state) : [];
  const isStateUnread = state === null && Boolean(stateError);
  const isEmpty = !hasPlan && draftCount === 0 && run === null && changedIds.length === 0 && settleFailure === null && dismissFailure === null && !isStateUnread && !hasSummary;

  const hasButtons = hasPlan || draftCount > 0;
  const label = isEmpty ? null : <span className="text-xs font-semibold text-ink-3">{t("pairs.ai.label")}</span>;

  return (
    <div data-testid="pairs-ai" role="group" aria-label={t("pairs.ai.label")} className={isEmpty ? "" : "flex flex-col gap-1 border-b border-line py-1.5 pr-3 pl-4 text-sm"}>
      <div className="flex flex-wrap items-center gap-2">
        {hasButtons ? label : null}
        {plans.map(({ lang, plan }) =>
          plan ? (
            <Button key={lang} size="sm" data-testid={`pairs-ai-draft-${lang}`} disabled={isRunning} onClick={() => onStart(plan)}>
              {t("pairs.ai.draft", { n: plan.total, lang: t(`lang.${lang}`) })}
            </Button>
          ) : null,
        )}
        {checkPlan ? (
          <Button size="sm" data-testid="pairs-ai-check" title={t("pairs.ai.check-hint")} disabled={isRunning} onClick={() => onStart(checkPlan)}>
            {t("pairs.ai.check", { n: checkPlan.total })}
          </Button>
        ) : null}
        <span role="status" className="ml-auto">
          {draftCount > 0 ? (
            <span className="flex items-center gap-1.5">
              <Button size="sm" variant="ghost" data-testid="pairs-ai-next" title={t("pairs.ai.next-hint")} onClick={onNextDraft}>
                {t("pairs.ai.to-confirm", { n: draftCount })}
              </Button>
              <Link href={draftsHref} data-testid="pairs-open-drafts" className={buttonClass("accent", "sm")}>
                <Icon name="translate" />
                {t("report.open-drafts")}
              </Link>
            </span>
          ) : null}
        </span>
      </div>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        {hasButtons ? null : label}
        <p role="status" data-testid="pairs-ai-progress">
          {run ? describeRun(run, state, t) : null}
        </p>
        <p role="status" data-testid="pairs-ai-changed" className="order-last text-warn">
          {changedIds.length > 0 ? t("pairs.ai.changed", { n: changedIds.length }) : null}
        </p>
        {changedIds.length > 0 ? (
          <Button size="sm" variant="ghost" data-testid="pairs-ai-changed-show" className="order-last" onClick={() => onGoTo(changedIds[0])}>
            {t("pairs.ai.show")}
          </Button>
        ) : null}
        {hasSummary && state ? (
          <>
            <p role="status" data-testid="pairs-ai-check-summary" data-suspects={state.check.suspects}>
              {describeCheckSummary(state, t)}
            </p>
            <p data-testid="pairs-ai-check-note" className="text-xs text-ink-3">
              {t("pairs.ai.check-note")}
            </p>
          </>
        ) : null}
        {skipped.length > 0 ? (
          <Menu
            testId="pairs-ai-skipped-list"
            label={t("pairs.ai.skipped-title")}
            panelClassName="w-[min(26rem,70vw)] p-2"
            trigger={(props) => (
              <Button size="sm" variant="ghost" data-testid="pairs-ai-skipped" className="gap-1" {...props}>
                {t("pairs.ai.skipped", { n: skipped.reduce((sum, { count }) => sum + count, 0) })}
                <Icon name="chevron-down" />
              </Button>
            )}
          >
            {() => (
              <ul className="flex flex-col gap-1 text-sm">
                {skipped.map(({ reason, count }) => (
                  <li key={reason} data-testid={`pairs-ai-skipped-${reason}`} className="flex justify-between gap-3">
                    <span>{`pairs.ai.skipped.${reason}` in MESSAGES.en ? t(`pairs.ai.skipped.${reason}`) : reason}</span>
                    <span className="font-mono">{count}</span>
                  </li>
                ))}
              </ul>
            )}
          </Menu>
        ) : null}
        {isRunning ? (
          <span aria-hidden="true" className="h-1.5 w-40 overflow-hidden rounded-full bg-line">
            <span className="block h-full bg-accent" style={{ width: `${(countDone(run) / run.total) * 100}%` }} />
          </span>
        ) : null}
        {failures.length > 0 ? (
          <Menu
            testId="pairs-ai-failed-list"
            label={t("pairs.ai.failed-title")}
            panelClassName="max-h-[50vh] w-[min(32rem,70vw)] overflow-auto"
            trigger={(props) => (
              <Button size="sm" variant="ghost" data-testid="pairs-ai-failed" className="gap-1 text-warn" {...props}>
                {t("pairs.ai.failed", { n: failures.length })}
                <Icon name="chevron-down" />
              </Button>
            )}
          >
            {(close) =>
              failures.map((failed) => (
                <button
                  key={failed.row.block_id}
                  type="button"
                  data-testid={`pairs-ai-failed-${failed.row.block_id}`}
                  onClick={() => {
                    close();
                    onGoTo(failed.row.block_id);
                  }}
                  className="flex w-full flex-col gap-0.5 rounded-sm px-2 py-1.5 text-left hover:bg-hover"
                >
                  <span className="w-full truncate">{readFailedText(failed)}</span>
                  <span className="text-xs text-warn">{t(`ai.reason.${failed.reason}`)}</span>
                </button>
              ))
            }
          </Menu>
        ) : null}
        {isRunning ? (
          <Button size="sm" data-testid="pairs-ai-stop" className="ml-auto" onClick={onStop}>
            {t("pairs.ai.stop")}
          </Button>
        ) : null}
      </div>
      {run?.error ? (
        <p role="alert" data-testid="pairs-ai-error" className="text-danger">
          {describeAiError(run.error, t)}
        </p>
      ) : null}
      {settleFailure ? (
        <p role="alert" data-testid="pairs-ai-settle-error" className="text-danger">
          {describeAiError(settleFailure.error, t, `pairs.ai.${settleFailure.action}-failed`)}
        </p>
      ) : null}
      {dismissFailure !== null ? (
        <p role="alert" data-testid="pairs-ai-dismiss-error" className="text-danger">
          {describeAiError(dismissFailure, t, "pairs.ai.dismiss-failed")}
        </p>
      ) : null}
      {isStateUnread ? (
        <p role="alert" data-testid="pairs-ai-state-error" className="text-danger">
          {t("pairs.ai.state-error", { reason: describeApiError(stateError, t) })}
        </p>
      ) : null}
    </div>
  );
}
