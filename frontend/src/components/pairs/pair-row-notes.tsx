// 나란히 보기 한 행의 아래 줄 — 장을 한꺼번에 확인할지 · 버릴지 묻기, 제안하지 못한 까닭, 글이 바뀌었거나 서버가 건너뛴 알림. 없으면 아무것도 그리지 않는다.
"use client";

import { useId } from "react";

import { Button } from "@/components/ui/button";
import { useT } from "@/lib/i18n";
import type { PairRequest, RowWork } from "@/lib/pairs-model";

const NOTE_CLASS = "col-span-full border-t border-line px-3 py-1.5 text-sm";

interface PairRowNotesProps {
  index: number;
  work: RowWork;
  onRequest: (request: PairRequest) => void;
}

export function PairRowNotes({ index, work, onRequest }: PairRowNotesProps) {
  const t = useT();
  const askId = useId();
  const { ask, failure, changed } = work;
  return (
    <>
      {ask ? (
        <div role="gridcell" data-testid={`pairs-ask-${index}`} className={`${NOTE_CLASS} flex flex-wrap items-center gap-2 bg-sunken`}>
          <span id={askId}>
            {t(ask.action === "confirm" ? "pairs.ai.chapter-ask" : "pairs.ai.discard-ask", { n: ask.targets.length })}
            {ask.changedCount > 0 ? <span className="text-warn"> {t("pairs.ai.chapter-changed", { n: ask.changedCount })}</span> : null}
          </span>
          <Button size="sm" data-testid={`pairs-ask-yes-${index}`} aria-describedby={askId} onClick={() => onRequest({ type: "answer", isYes: true })}>
            {ask.action === "confirm" ? t("pairs.ai.chapter-yes", { n: ask.targets.length }) : t("pairs.ai.discard")}
          </Button>
          {/* 처음 포커스는 취소에 — 잇달아 친 Enter가 묻는 것을 지나치지 않게 */}
          <Button autoFocus size="sm" variant="ghost" data-testid={`pairs-ask-no-${index}`} aria-describedby={askId} onClick={() => onRequest({ type: "answer", isYes: false })}>
            {t("common.cancel")}
          </Button>
        </div>
      ) : null}
      {failure !== null ? (
        <p role="gridcell" data-testid={`pairs-failure-${index}`} className={`${NOTE_CLASS} text-warn`}>
          {t("pairs.ai.failed-row", { reason: t(`ai.reason.${failure}`) })}
        </p>
      ) : null}
      {changed !== null ? (
        <p role="gridcell" data-testid={`pairs-changed-${index}`} className={`${NOTE_CLASS} text-warn`}>
          {t(`pairs.ai.changed-row.${changed}`)}
        </p>
      ) : null}
    </>
  );
}
