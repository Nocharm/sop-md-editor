// 나란히 보기에서 알릴 것 — 끝나거나 멈춘 돌리기의 한마디, 글이 바뀌어 다시 볼 행, 제안하지 못한 문단의 목록, 안 된 까닭. 없으면 보이지 않는다.
// 진행과 점검의 수는 role="status"의 숨은 글로도 둔다 — 화면을 읽어 주는 프로그램이 답이 올 때마다 말하고, 그 자리는 글이 비어도 늘 있어야 말로 전해진다.
"use client";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { Menu } from "@/components/ui/menu";
import { countDone, describeAiError, isWaitingForRoom, type AiRun } from "@/lib/ai-run-model";
import { describeApiError } from "@/lib/api";
import type { AiState } from "@/lib/api-ai";
import { readBlockText } from "@/lib/block-text";
import { useT, type Translate } from "@/lib/i18n";
import { LANG_ORDER, pickOtherLang } from "@/lib/lang-switch-model";
import type { FailedRow, PairView } from "@/lib/pairs-model";
import { toSingleLine } from "@/lib/review-model";
import type { SettleFailure } from "@/lib/use-pair-work";

/** 멈췄거나 못 하게 됐으면 얼마나 했는지 적지 않는다 — 끊긴 묶음이 들어갔을 수 있어 수가 틀릴 수 있다. 남은 수는 다시 읽은 단추에 있다 */
function describeRun(run: AiRun, state: AiState | null, t: Translate): string | null {
  if (run.status === "failed") return null; // 까닭이 따로 있다
  if (run.status === "stopped") return t(run.target.kind === "check" ? "pairs.ai.stopped-check" : "pairs.ai.stopped");
  const progress = t(`pairs.ai.progress.${run.target.kind}`, { done: countDone(run), total: run.total });
  const unasked = run.target.kind === "check" ? (state?.check.unseen ?? 0) : 0; // 서버가 센 안 본 짝 — 답에 없었거나 그사이 글이 바뀐 것까지, 다 본 것처럼 끝나지 않게
  if (run.status === "done") return [progress, t("pairs.ai.done"), ...(unasked > 0 ? [t("pairs.ai.check-left", { n: unasked })] : [])].join(" · ");
  return isWaitingForRoom(run) ? `${progress} · ${t("rule.ai_busy")}` : progress;
}

/** 번역 점검의 수를 말로 — 자동 번역이 꺼진 서버는 이미 있는 의심만 */
function describeCheckSummary(state: AiState, t: Translate): string {
  const { suspects, seen, unseen } = state.check;
  return state.is_on ? t("pairs.ai.check-summary", { suspects, seen, unseen }) : t("pairs.ai.check-summary-off", { suspects, unseen });
}

/** 제안하지 못한 행을 알아볼 글 — 옮길 원문은 다른 언어 쪽에 있다. HTML은 읽기만 하고 화면에 넣지 않는다 */
function readFailedText({ row, lang }: FailedRow): string {
  const other = pickOtherLang(LANG_ORDER, lang);
  const html = (other && row[other]?.html) ?? row[lang]?.html ?? "";
  return toSingleLine(readBlockText(new DOMParser().parseFromString(html, "text/html").body)) || row.block_id;
}

interface CheckNotesProps {
  state: AiState | null;
  stateError: unknown;
  run: AiRun | null;
  view: PairView;
  settleFailure: SettleFailure | null;
  dismissFailure: unknown; // "문제없음"을 닫지 못한 까닭, 없으면 null
  onGoTo: (blockId: string) => void;
}

export function CheckNotes({ state, stateError, run, view, settleFailure, dismissFailure, onGoTo }: CheckNotesProps) {
  const t = useT();
  const { failures, changedIds } = view;
  const runText = run ? describeRun(run, state, t) : null;
  const isOver = run !== null && run.status !== "running";
  const errors: readonly (readonly [string, string])[] = [
    ...(run?.error ? [["pairs-ai-error", describeAiError(run.error, t)] as const] : []),
    ...(settleFailure ? [["pairs-ai-settle-error", describeAiError(settleFailure.error, t, `pairs.ai.${settleFailure.action}-failed`)] as const] : []),
    ...(dismissFailure !== null ? [["pairs-ai-dismiss-error", describeAiError(dismissFailure, t, "pairs.ai.dismiss-failed")] as const] : []),
    ...(state === null && stateError ? [["pairs-ai-state-error", t("pairs.ai.state-error", { reason: describeApiError(stateError, t) })] as const] : []),
  ];
  const hasLine = (isOver && runText !== null) || changedIds.length > 0 || failures.length > 0;
  return (
    <div className={hasLine || errors.length > 0 ? "flex flex-col gap-1 text-sm" : "sr-only"}>
      <p role="status" data-testid="pairs-ai-progress" className="sr-only">
        {runText}
      </p>
      {state ? (
        <p role="status" data-testid="pairs-ai-check-summary" data-suspects={state.check.suspects} className="sr-only">
          {describeCheckSummary(state, t)}
        </p>
      ) : null}
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        {isOver && runText !== null ? (
          <span aria-hidden="true" data-testid="pairs-run-over" className="inline-flex items-center gap-1.5 text-ink-2">
            <Icon name={run.status === "done" ? "check" : "clock"} className="size-3.5" />
            {runText}
          </span>
        ) : null}
        {failures.length > 0 ? (
          <Menu
            testId="pairs-ai-failed-list"
            label={t("pairs.ai.failed-title")}
            panelClassName="max-h-[50vh] w-[min(32rem,70vw)] overflow-auto"
            trigger={(props) => (
              <Button size="sm" variant="ghost" data-testid="pairs-ai-failed" className="text-warn" {...props}>
                {t("pairs.ai.failed", { n: failures.length })}
                <Icon name="chevron-down" className="size-3.5" />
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
                  className="flex w-full flex-col gap-0.5 rounded-md px-2 py-1.5 text-left hover:bg-hover"
                >
                  <span className="w-full truncate">{readFailedText(failed)}</span>
                  <span className="text-xs text-warn">{t(`ai.reason.${failed.reason}`)}</span>
                </button>
              ))
            }
          </Menu>
        ) : null}
        <p role="status" data-testid="pairs-ai-changed" className="text-warn">
          {changedIds.length > 0 ? t("pairs.ai.changed", { n: changedIds.length }) : null}
        </p>
        {changedIds.length > 0 ? (
          <Button size="sm" variant="ghost" data-testid="pairs-ai-changed-show" onClick={() => onGoTo(changedIds[0])}>
            {t("pairs.ai.show")}
          </Button>
        ) : null}
      </div>
      {errors.map(([testId, text]) => (
        <p key={testId} role="alert" data-testid={testId} className="text-danger">
          {text}
        </p>
      ))}
    </div>
  );
}
