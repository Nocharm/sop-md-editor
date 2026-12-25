// 튜토리얼 카드 — 몇째 장면인지, 할 일 한 줄, 그림과 짧은 줄 셋까지. 되면 저절로 넘어가는 단계에는 "다음"이 없고 장면 건너뛰기만 있다.
"use client";

import { Button } from "@/components/ui/button";
import { IconButton } from "@/components/ui/icon-button";
import { Icon } from "@/components/ui/icons";
import { describeApiError } from "@/lib/api";
import { useT } from "@/lib/i18n";
import type { StepLine } from "@/lib/tutorial-scenes";
import type { Tutorial } from "@/lib/use-tutorial";

const LINE_TONES = { ok: "text-status-published-ink", warn: "text-warn", plain: "text-ink-2" } as const;
const NO_LINES: readonly StepLine[] = [];

export function TutorialCard({ tutorial }: { tutorial: Tutorial }) {
  const t = useT();
  const { place, scenes, scene, step, spot, isBusy, error } = tutorial;
  const detour = spot.isDetour ? step.detour : undefined;
  const shown = detour ?? step;
  const key = `tutorial.${place.role}.${scene.id}.${shown.id}`;
  const lines = spot.isAway ? NO_LINES : shown.lines;
  const hasNext = !step.isDone && !step.leadsTo && !step.isEnd;
  return (
    <section
      data-testid="tutorial-card"
      data-step={`${scene.id}-${shown.id}`}
      aria-label={t("tutorial.title")}
      className="fixed z-50 flex w-[340px] max-w-[calc(100vw-2rem)] flex-col gap-3 rounded-r-md border border-l-4 border-line-2 border-l-accent bg-surface p-4 text-ink shadow-xl transition-[left,top] duration-200 motion-reduce:transition-none"
      style={spot.card}
    >
      <header className="flex items-center gap-2 text-xs text-ink-2">
        <span data-testid="tutorial-place" className="font-semibold tabular-nums">
          {t("tutorial.place", { scene: place.scene, total: scenes.length })}
        </span>
        <span className="min-w-0 flex-1 truncate">{t(`tutorial.${place.role}.${scene.id}.name`)}</span>
        <IconButton icon="close" size="xs" tipSide="left" label={t("tutorial.quit")} data-testid="tutorial-quit" onClick={tutorial.quit} />
      </header>
      <span aria-hidden="true" className="flex gap-1">
        {scenes.map(({ id }, index) => (
          <span key={id} className={`h-1 flex-1 rounded-full ${index < place.scene ? "bg-accent" : "bg-line-2"}`} />
        ))}
      </span>
      <div role="status" className="flex flex-col gap-2">
        <h2 data-testid="tutorial-do" className="text-[17px] leading-snug font-bold tracking-tight">
          {t(spot.isAway ? "tutorial.away" : `${key}.do`)}
        </h2>
        {lines.length > 0 ? (
          <ul className="flex flex-col gap-1.5 text-sm leading-snug">
            {lines.map(({ icon, tone }, index) => (
              <li key={index} className={`grid grid-cols-[1.125rem_minmax(0,1fr)] gap-2 ${LINE_TONES[tone ?? "plain"]}`}>
                <Icon name={icon} className="mt-0.5 size-4" />
                {t(`${key}.${index + 1}`)}
              </li>
            ))}
          </ul>
        ) : null}
      </div>
      {error ? (
        <p role="alert" data-testid="tutorial-error" className="text-xs text-danger">
          {describeApiError(error, t)}
        </p>
      ) : null}
      <footer className="flex items-center gap-2">
        {step.isEnd ? null : (
          <Button size="sm" variant="ghost" data-testid="tutorial-skip" className="-ml-2.5" onClick={tutorial.skipScene}>
            {t("tutorial.skip")}
          </Button>
        )}
        <span className="flex-1" />
        {spot.isAway ? (
          <Button size="sm" variant="primary" data-testid="tutorial-back" onClick={tutorial.goBack}>
            {t("tutorial.back")}
          </Button>
        ) : detour ? (
          <Button size="sm" variant="primary" data-testid="tutorial-settle" disabled={isBusy} aria-busy={isBusy} onClick={() => void tutorial.settle()}>
            {t("tutorial.settle")}
          </Button>
        ) : step.isEnd ? (
          <Button size="sm" variant="primary" data-testid="tutorial-finish" onClick={tutorial.finish}>
            {t("tutorial.finish")}
          </Button>
        ) : hasNext ? (
          <Button size="sm" variant="primary" data-testid="tutorial-next" onClick={tutorial.next}>
            {t("tutorial.next")}
          </Button>
        ) : null}
      </footer>
    </section>
  );
}
