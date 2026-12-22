// 짝 보기의 AI 줄 — 언어마다 초안 만들기, 확인할 초안 수(누르면 다음 초안으로), 돌리는 동안의 진행 · 멈춤 · 못 만든 것, 알림이 달린 행의 수(누르면 그 첫 행으로), 안 된 까닭. 수와 할 수 있는 일은 서버가 보낸 AiState만 그린다.
// 진행은 role="status"에 둬 화면을 읽어 주는 프로그램이 답이 올 때마다 말한다 — 그 자리는 글이 비어도 늘 있어야 말로 전해진다. AI가 꺼졌으면 만들기만 없고 확인할 초안은 그대로다.
"use client";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { Menu } from "@/components/ui/menu";
import { buildDraftPlan, countDone, describeAiError, isWaitingForRoom, type AiRun, type AiRunPlan } from "@/lib/ai-run-model";
import { describeApiError } from "@/lib/api";
import type { AiState } from "@/lib/api-ai";
import { readBlockText } from "@/lib/block-text";
import { useT, type Translate } from "@/lib/i18n";
import { LANG_ORDER, pickOtherLang } from "@/lib/lang-switch-model";
import type { FailedRow, PairView } from "@/lib/pairs-model";
import { toSingleLine } from "@/lib/review-model";
import type { SettleFailure } from "@/lib/use-pair-work";

interface AiBarProps {
  state: AiState | null; // 아직 못 읽었으면 null
  stateError: unknown;
  run: AiRun | null;
  view: PairView;
  settleFailure: SettleFailure | null;
  onStart: (plan: AiRunPlan) => void;
  onStop: () => void;
  onGoTo: (blockId: string) => void;
  onNextDraft: () => void;
}

/** 멈췄거나 못 하게 됐으면 얼마나 했는지 적지 않는다 — 끊긴 묶음이 들어갔을 수 있어 수가 틀릴 수 있다. 남은 수는 다시 읽은 만들기 단추에 있다 */
function describeRun(run: AiRun, t: Translate): string | null {
  if (run.status === "failed") return null; // 까닭이 아래에 있다
  if (run.status === "stopped") return t("pairs.ai.stopped");
  const progress = t(`pairs.ai.progress.${run.target.kind}`, { done: countDone(run), total: run.total });
  if (run.status === "done") return `${progress} · ${t("pairs.ai.done")}`;
  return isWaitingForRoom(run) ? `${progress} · ${t("rule.ai_busy")}` : progress;
}

/** 못 만든 행을 알아볼 글 — 옮길 원문은 다른 언어 쪽에 있다. HTML은 읽기만 하고 화면에 넣지 않는다 */
function readFailedText({ row, lang }: FailedRow): string {
  const other = pickOtherLang(LANG_ORDER, lang);
  const html = (other && row[other]?.html) ?? row[lang]?.html ?? "";
  return toSingleLine(readBlockText(new DOMParser().parseFromString(html, "text/html").body)) || row.block_id;
}

export function AiBar({ state, stateError, run, view, settleFailure, onStart, onStop, onGoTo, onNextDraft }: AiBarProps) {
  const t = useT();
  const { writable, draftCount, failures, changedIds } = view;
  const isRunning = run?.status === "running";
  const plans = state?.is_on ? writable.map((lang) => ({ lang, plan: buildDraftPlan(state, lang) })) : [];
  const hasPlan = plans.some(({ plan }) => plan !== null);
  const isStateUnread = state === null && Boolean(stateError);
  const isEmpty = !hasPlan && draftCount === 0 && run === null && changedIds.length === 0 && settleFailure === null && !isStateUnread;

  return (
    <div data-testid="pairs-ai" role="group" aria-label={t("pairs.ai.label")} className={isEmpty ? "" : "flex flex-col gap-1 border-b border-line py-1.5 pr-3 pl-4 text-sm"}>
      <div className="flex flex-wrap items-center gap-2">
        {isEmpty ? null : <span className="text-xs font-semibold text-ink-3">{t("pairs.ai.label")}</span>}
        {plans.map(({ lang, plan }) =>
          plan ? (
            <Button key={lang} size="sm" data-testid={`pairs-ai-draft-${lang}`} disabled={isRunning} onClick={() => onStart(plan)}>
              {t("pairs.ai.draft", { n: plan.total, lang: t(`lang.${lang}`) })}
            </Button>
          ) : null,
        )}
        <span role="status" className="ml-auto">
          {draftCount > 0 ? (
            <Button size="sm" variant="ghost" data-testid="pairs-ai-next" title={t("pairs.ai.next-hint")} onClick={onNextDraft}>
              {t("pairs.ai.to-confirm", { n: draftCount })}
            </Button>
          ) : null}
        </span>
      </div>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <p role="status" data-testid="pairs-ai-progress">
          {run ? describeRun(run, t) : null}
        </p>
        <p role="status" data-testid="pairs-ai-changed" className="order-last text-warn">
          {changedIds.length > 0 ? t("pairs.ai.changed", { n: changedIds.length }) : null}
        </p>
        {changedIds.length > 0 ? (
          <Button size="sm" variant="ghost" data-testid="pairs-ai-changed-show" className="order-last" onClick={() => onGoTo(changedIds[0])}>
            {t("pairs.ai.show")}
          </Button>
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
      {isStateUnread ? (
        <p role="alert" data-testid="pairs-ai-state-error" className="text-danger">
          {t("pairs.ai.state-error", { reason: describeApiError(stateError, t) })}
        </p>
      ) : null}
    </div>
  );
}
