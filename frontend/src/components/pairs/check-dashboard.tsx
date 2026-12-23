// 나란히 보기의 대시보드(설계 S32) — 얼마나 점검했는지의 고리, 볼 까닭 넷의 수(누르면 다음 그 행으로), 장마다의 막대. 돌리는 동안에는 고리 대신 넓은 진행 칸이 선다. 수는 서버가 보낸 것(AiState)과 행에서 센 것(pair-progress)이고, 할 수 있는 일은 AiState만 본다.
"use client";

import Link from "next/link";
import { useMemo, type ReactNode } from "react";

import { Button, buttonClass } from "@/components/ui/button";
import { IconTile, type TileTone } from "@/components/ui/icon-tile";
import { Icon, type IconName } from "@/components/ui/icons";
import { Menu } from "@/components/ui/menu";
import { Ring } from "@/components/ui/ring";
import { Tag } from "@/components/ui/tag";
import { buildCheckPlan, buildDraftPlan, countDone, estimateSecondsLeft, isWaitingForRoom, type AiRun, type AiRunPlan } from "@/lib/ai-run-model";
import type { AiState } from "@/lib/api-ai";
import type { PairRow } from "@/lib/api-pairs";
import { useLang, useT, type Translate } from "@/lib/i18n";
import { MESSAGES } from "@/lib/i18n-messages";
import { buildChapterProgress, countLooks, listTopTopics, readShare, type LookKind } from "@/lib/pair-progress";
import { listSkipped, type PairView } from "@/lib/pairs-model";

const CARD = "rounded-md border border-line bg-surface";

const LOOKS: Record<LookKind, { icon: IconName; tone: TileTone }> = {
  untranslated: { icon: "translate", tone: "warn" },
  draft: { icon: "edit", tone: "accent" },
  suspect: { icon: "eye", tone: "warn" },
  differ: { icon: "warning", tone: "warn" },
};

/** 남은 때 — 어림이라 열 초씩, 한 분 반을 넘으면 분으로 */
function describeLeft(run: AiRun, t: Translate): string | null {
  if (isWaitingForRoom(run)) return t("rule.ai_busy");
  const seconds = estimateSecondsLeft(run);
  if (seconds === null) return null;
  return seconds > 90 ? t("pairs.run.minutes-left", { n: Math.round(seconds / 60) }) : t("pairs.run.seconds-left", { n: Math.max(10, Math.round(seconds / 10) * 10) });
}

function RunCard({ run, state, view, onStop }: { run: AiRun; state: AiState | null; view: PairView; onStop: () => void }) {
  const t = useT();
  const [done, isCheck] = [countDone(run), run.target.kind === "check"];
  const share = done / run.total;
  return (
    <section data-testid="pairs-run" className="flex flex-wrap items-center gap-x-6 gap-y-3 rounded-md border border-accent/40 bg-surface px-5 py-3.5">
      <Ring share={share} size={60} thickness={7}>
        <span className="text-sm">{Math.round(share * 100)}%</span>
      </Ring>
      <div className="flex flex-col">
        <h2 className="text-base font-semibold">{t(`pairs.run.${run.target.kind}`)}</h2>
        <span className="text-sm text-ink-2 tabular-nums">{t("pairs.share.count", { done, total: run.total })}</span>
      </div>
      <div className="flex min-w-60 flex-1 flex-col gap-2">
        <span role="progressbar" aria-label={t(`pairs.run.${run.target.kind}`)} aria-valuemin={0} aria-valuemax={run.total} aria-valuenow={done} className={`block h-2.5 overflow-hidden rounded-full bg-accent-soft ${done === 0 ? "animate-pulse" : ""}`}>
          <span className="block h-full rounded-full bg-accent transition-[width] duration-500" style={{ width: `${share * 100}%` }} />
        </span>
        <span className="flex flex-wrap items-center gap-1.5">
          {isCheck && state ? (
            <>
              <Tag tone="ok" icon="check">{t("pairs.run.fine", { n: state.check.seen - state.check.suspects })}</Tag>
              <Tag tone={state.check.suspects > 0 ? "warn" : "off"} icon="eye">{t("pairs.run.look", { n: state.check.suspects })}</Tag>
            </>
          ) : null}
          {view.failures.length > 0 ? <Tag tone="warn" icon="warning">{t("pairs.ai.failed", { n: view.failures.length })}</Tag> : null}
          <span className="ml-auto text-xs text-ink-3 tabular-nums">{describeLeft(run, t)}</span>
        </span>
      </div>
      <Button data-testid="pairs-ai-stop" onClick={onStop}>
        {t("pairs.ai.stop")}
      </Button>
    </section>
  );
}

interface ShareCardProps {
  rows: readonly PairRow[];
  state: AiState | null;
  untranslated: number;
  onStart: (plan: AiRunPlan) => void;
  isRunning: boolean;
}

function ShareCard({ rows, state, untranslated, onStart, isRunning }: ShareCardProps) {
  const t = useT();
  const { kind, done, total } = readShare(state, rows, untranslated);
  const share = total === 0 ? 1 : done / total;
  const plan = state?.is_on && state.can_check ? buildCheckPlan(state) : null;
  const skipped = state?.is_on ? listSkipped(state) : [];
  return (
    <section data-testid="pairs-share" data-kind={kind} className={`${CARD} col-span-2 flex items-center gap-5 px-5 py-3.5 lg:order-first xl:order-none xl:col-span-1 xl:row-span-2`}>
      <Ring share={share} size={84} thickness={9}>
        <span className="text-lg">{Math.floor(share * 100)}%</span>
      </Ring>
      <div className="flex min-w-0 flex-col items-start gap-1">
        <h2 className="text-base font-semibold">{t(`pairs.share.${kind}`)}</h2>
        <span className="text-sm text-ink-2 tabular-nums">{t("pairs.share.count", { done, total })}</span>
        {plan ? (
          <Button variant="accent" size="sm" data-testid="pairs-ai-check" title={t("pairs.ai.check-hint")} disabled={isRunning} onClick={() => onStart(plan)} className="my-0.5">
            {t("pairs.ai.check", { n: plan.total })}
          </Button>
        ) : null}
        {plan === null && kind === "check" && share === 1 ? <Tag tone="ok" icon="check">{t("pairs.share.all")}</Tag> : null}
        {skipped.length > 0 ? (
          <Menu
            testId="pairs-ai-skipped-list"
            label={t("pairs.ai.skipped-title")}
            panelClassName="w-[min(24rem,70vw)] p-3"
            trigger={(props) => (
              <button type="button" data-testid="pairs-ai-skipped" className="inline-flex items-center gap-0.5 rounded-md text-xs text-ink-2 hover:underline" {...props}>
                {t("pairs.ai.skipped", { n: skipped.reduce((sum, { count }) => sum + count, 0) })}
                <Icon name="chevron-down" className="size-3" />
              </button>
            )}
          >
            {() => (
              <ul className="flex flex-col gap-1.5 text-sm">
                {skipped.map(({ reason, count }) => (
                  <li key={reason} data-testid={`pairs-ai-skipped-${reason}`} className="flex justify-between gap-3">
                    <span>{`pairs.ai.skipped.${reason}` in MESSAGES.en ? t(`pairs.ai.skipped.${reason}`) : reason}</span>
                    <span className="tabular-nums">{count}</span>
                  </li>
                ))}
              </ul>
            )}
          </Menu>
        ) : null}
      </div>
    </section>
  );
}

interface LookTileProps {
  kind: LookKind;
  count: number;
  note: string; // 수 곁의 작은 글 — 없을 때는 "모두 있음" · "없음"
  onGo: (kind: LookKind) => void;
  children?: ReactNode; // 그 까닭을 푸는 단추
}

/** 칸 전체가 "다음 그 행으로"이고, 안의 단추만 그 위에 선다. 넓은 창에서는 넷이 둘씩 두 줄로 — 고리 · 장의 막대와 높이가 맞아 빈 자리가 없다 */
function LookTile({ kind, count, note, onGo, children }: LookTileProps) {
  const t = useT();
  const { icon, tone } = LOOKS[kind];
  return (
    <section className={`${CARD} relative flex min-w-0 flex-wrap content-start items-end justify-between gap-x-1.5 gap-y-1.5 px-3.5 py-3 ${count > 0 ? "hover:border-ink-4" : ""}`}>
      <button
        type="button"
        data-testid={`pairs-look-${kind}`}
        data-count={count}
        disabled={count === 0}
        title={count > 0 ? t("pairs.look.go") : undefined}
        onClick={() => onGo(kind)}
        className="flex min-w-0 flex-col gap-1.5 text-left after:absolute after:inset-0 after:content-['']"
      >
        <span className="flex items-center gap-2 text-sm">
          <IconTile name={icon} tone={count > 0 ? tone : "ok"} size="sm" />
          {t(`pairs.look.${kind}`)}
        </span>
        <span className="flex items-baseline gap-1.5">
          <b className={`text-[26px] leading-none font-semibold tracking-tight tabular-nums ${count === 0 ? "text-ink-3" : ""}`}>{count}</b>
          <span className="truncate text-xs text-ink-2">{note}</span>
        </span>
      </button>
      {children ? <span className="relative z-10 flex flex-wrap justify-end gap-1 empty:hidden">{children}</span> : null}
    </section>
  );
}

/** isBeside면 좁은 창에서 고리 칸의 곁에 선다 — 수의 칸 넷은 그 아래 한 줄 */
function ChaptersCard({ rows, isBeside, onGoTo }: { rows: readonly PairRow[]; isBeside: boolean; onGoTo: (blockId: string) => void }) {
  const t = useT();
  const [lang] = useLang();
  const chapters = useMemo(() => buildChapterProgress(rows, lang), [rows, lang]);
  if (chapters.length === 0) return null;
  return (
    <section aria-label={t("pairs.chapters")} data-testid="pairs-chapters" className={`${CARD} col-span-2 max-h-46 min-w-0 overflow-y-auto py-1.5 ${isBeside ? "lg:order-first xl:order-none xl:col-start-4" : "lg:max-xl:col-span-4 xl:col-start-3"} xl:col-end-auto xl:row-span-2 xl:row-start-1`}>
      <ul>
        {chapters.map(({ blockId, number, name, total, drafts, looks }) => {
          const left = drafts + looks;
          const width = (count: number) => ({ width: `${(count / total) * 100}%` });
          return (
            <li key={blockId}>
              <button
                type="button"
                data-testid={`pairs-chapter-bar-${blockId}`}
                title={t("pairs.chapter.title", { done: total - left, drafts, looks })}
                onClick={() => onGoTo(blockId)}
                className="grid w-full grid-cols-[1.25rem_minmax(0,1fr)_minmax(5rem,1fr)_1.75rem] items-center gap-x-2 px-4 py-px text-left text-[13px] hover:bg-hover"
              >
                <b className="font-semibold tabular-nums">{number}</b>
                <span className="truncate">{name}</span>
                <span aria-hidden="true" className="flex h-2 gap-0.5 overflow-hidden rounded-full bg-line">
                  {total > left ? <span className="bg-ink-4" style={width(total - left)} /> : null}
                  {drafts > 0 ? <span className="bg-accent" style={width(drafts)} /> : null}
                  {looks > 0 ? <span className="bg-warn-mark" style={width(looks)} /> : null}
                </span>
                {left > 0 ? (
                  <b className="text-right font-semibold tabular-nums">{left}</b>
                ) : (
                  <span className="flex justify-end text-status-published-ink">
                    <Icon name="check" className="size-3.5" />
                    <span className="sr-only">{t("pairs.chapter.done")}</span>
                  </span>
                )}
              </button>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

interface CheckDashboardProps {
  rows: readonly PairRow[];
  state: AiState | null; // 아직 못 읽었으면 null
  run: AiRun | null;
  view: PairView;
  draftsHref: string; // 한 문단씩 크게 확인하는 화면
  onStart: (plan: AiRunPlan) => void;
  onStop: () => void;
  onLook: (kind: LookKind) => void;
  onGoTo: (blockId: string) => void;
}

export function CheckDashboard({ rows, state, run, view, draftsHref, onStart, onStop, onLook, onGoTo }: CheckDashboardProps) {
  const t = useT();
  const counts = useMemo(() => countLooks(rows), [rows]);
  const topics = useMemo(() => listTopTopics(rows), [rows]);
  const isRunning = run?.status === "running";
  const isWide = isRunning && run.total > 1; // 한 문단만 다시 시킨 것이면 그 행이 말한다 — 위가 들썩이지 않게
  const plans = state?.is_on ? view.writable.flatMap((lang) => buildDraftPlan(state, lang) ?? []) : [];
  const drafts = view.writable.length > 0 ? view.draftCount : counts.draft;
  const describe = (count: number, none: string) => t(count > 0 ? "pairs.look.unit" : none);
  return (
    <div className="flex flex-col gap-3">
      {isWide ? <RunCard run={run} state={state} view={view} onStop={onStop} /> : null}
      <div className={`grid grid-cols-2 gap-3 lg:grid-cols-4 ${isWide ? "xl:grid-cols-[repeat(2,minmax(0,1fr))_minmax(0,1.5fr)]" : "xl:grid-cols-[minmax(0,1.15fr)_repeat(2,minmax(0,1fr))_minmax(0,1.35fr)]"}`}>
        {isWide ? null : <ShareCard rows={rows} state={state} untranslated={counts.untranslated} onStart={onStart} isRunning={isRunning} />}
        <LookTile kind="untranslated" count={counts.untranslated} note={describe(counts.untranslated, "pairs.look.untranslated.none")} onGo={onLook}>
          {plans.map((plan) =>
            plan.target.kind === "draft" ? (
              <Button key={plan.target.lang} size="sm" data-testid={`pairs-ai-draft-${plan.target.lang}`} disabled={isRunning} onClick={() => onStart(plan)}>
                {t("pairs.ai.draft", { n: plan.total, lang: plan.target.lang.toUpperCase() })}
              </Button>
            ) : null,
          )}
        </LookTile>
        <LookTile kind="draft" count={drafts} note={describe(drafts, "pairs.look.none")} onGo={onLook}>
          {view.writable.length > 0 && drafts > 0 ? (
            <Link href={draftsHref} data-testid="pairs-open-drafts" className={buttonClass("secondary", "sm")}>
              {t("pairs.open-drafts")}
            </Link>
          ) : null}
        </LookTile>
        <LookTile kind="suspect" count={counts.suspect} note={describe(counts.suspect, "pairs.look.none")} onGo={onLook} />
        <LookTile kind="differ" count={counts.differ} note={counts.differ > 0 ? topics.map((topic) => t(`pairs.topic.${topic}`)).join(" · ") : t("pairs.look.none")} onGo={onLook} />
        <ChaptersCard rows={rows} isBeside={!isWide} onGoTo={onGoTo} />
      </div>
    </div>
  );
}
