// 나란히 보기의 얇은 줄 — 대시보드가 굴러 사라지면 화면 위에 붙어 따라온다: 작은 고리와 수, 볼 까닭의 칩(누르면 다음 그 행), 몇째 행인지와 이전 · 다음, 돌리는 중이면 진행과 멈춤.
"use client";

import { Button } from "@/components/ui/button";
import { IconButton } from "@/components/ui/icon-button";
import { Ring } from "@/components/ui/ring";
import { tagClass } from "@/components/ui/tag";
import { countDone, type AiRun } from "@/lib/ai-run-model";
import type { AiState } from "@/lib/api-ai";
import type { PairRow } from "@/lib/api-pairs";
import { useT } from "@/lib/i18n";
import { countLooks, LOOK_KINDS, readShare, type LookKind } from "@/lib/pair-progress";

const KIND_TONES = { untranslated: "warn", draft: "accent", suspect: "warn", differ: "warn" } as const;

interface CheckBarProps {
  rows: readonly PairRow[];
  state: AiState | null;
  run: AiRun | null;
  draftCount: number;
  position: string | null; // "15개 중 2번째" — 볼 행을 고르지 않았으면 null
  canStep: { previous: boolean; next: boolean };
  onStep: (direction: 1 | -1, isByMouse: boolean) => void;
  onLook: (kind: LookKind) => void;
  onStop: () => void;
}

export function CheckBar({ rows, state, run, draftCount, position, canStep, onStep, onLook, onStop }: CheckBarProps) {
  const t = useT();
  const counts = { ...countLooks(rows), draft: draftCount };
  const isRunning = run?.status === "running" && run.total > 1;
  const share = isRunning ? { done: countDone(run), total: run.total } : readShare(state, rows, counts.untranslated);
  return (
    <div data-testid="pairs-bar" className="flex h-11 items-center gap-2 border-b border-line bg-surface px-4 text-sm shadow-sm">
      <Ring share={share.total === 0 ? 1 : share.done / share.total} size={22} thickness={4} />
      <b className="mr-1 font-semibold tabular-nums">
        {share.done} / {share.total}
      </b>
      {isRunning ? (
        <>
          <span className="text-ink-2">{t(`pairs.run.${run.target.kind}`)}</span>
          <Button size="sm" data-testid="pairs-bar-stop" onClick={onStop}>
            {t("pairs.ai.stop")}
          </Button>
        </>
      ) : (
        LOOK_KINDS.filter((kind) => counts[kind] > 0).map((kind) => (
          <button key={kind} type="button" data-testid={`pairs-bar-${kind}`} title={t("pairs.look.go")} onClick={() => onLook(kind)} className={`${tagClass(KIND_TONES[kind])} hover:border-current`}>
            {t(`pairs.look.${kind}`)} <span className="tabular-nums">{counts[kind]}</span>
          </button>
        ))
      )}
      <span className="ml-auto text-xs text-ink-3 tabular-nums">{position}</span>
      <IconButton icon="chevron-up" label={t("pairs.prev")} tipSide="below" data-testid="pairs-bar-prev" disabled={!canStep.previous} onClick={(event) => onStep(-1, event.detail > 0)} />
      <IconButton icon="chevron-down" label={t("pairs.next")} tipSide="left" data-testid="pairs-bar-next" disabled={!canStep.next} onClick={(event) => onStep(1, event.detail > 0)} />
    </div>
  );
}
