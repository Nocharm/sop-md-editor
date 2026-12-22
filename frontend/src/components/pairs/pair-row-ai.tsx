// 짝 보기 한 행의 AI 일 — 단추 칸(초안이면 확인 · 버리기, 번역 안 한 블록이면 AI 초안, 장 제목이면 이 장 확인)과 그 아래 줄(물음 · 못 만든 까닭 · 글이 바뀌었거나 서버가 건너뛴 알림). 행의 격자 안에 놓인다.
// 무엇을 할 수 있는지는 서버 값에서 온 work만 보고, 누르면 onRequest로 부탁한다(글쇠 Enter는 pair-table이 듣는다). 단추 칸은 두 글 칸과 따로라 확인해 단추가 사라져도 글이 다시 흐르지 않고, 두 번 눌러도 편집 화면으로 가지 않는다.
"use client";

import { useId } from "react";

import { Button } from "@/components/ui/button";
import { useT } from "@/lib/i18n";
import type { DraftTarget, PairRequest, RowWork } from "@/lib/pairs-model";

const NOTE_CLASS = "col-span-full border-t border-line px-3 py-1.5 text-sm";

interface PairRowAiProps {
  blockId: string;
  index: number;
  drafts: DraftTarget[]; // 이 행에서 내가 확인할 초안 — 둘이면(두 쪽 모두 초안) 언어 이름을 붙인다
  work: RowWork;
  canTab: boolean; // 글쇠가 서는 행 — 다른 행의 단추는 Tab이 지나친다
  onRequest: (request: PairRequest) => void;
}

export function PairRowAi({ blockId, index, drafts, work, canTab, onRequest }: PairRowAiProps) {
  const t = useT();
  const askId = useId();
  const { makeLang, makeState, failure, isSettling, changed, chapterDrafts, ask } = work;
  const tabIndex = canTab ? 0 : -1;

  return (
    <>
      <div role="gridcell" className="border-l border-line px-2 py-1.5">
        {/* 화면보다 긴 표를 끝까지 읽은 자리에서도 누를 수 있게 머리 아래에 붙는다 — 글쇠가 선 행만(행마다 붙이면 1,700개를 굴릴 때마다 잰다) */}
        <div className={`flex flex-wrap items-center gap-1 ${canTab ? "sticky top-44" : ""}`}>
          {drafts.map(({ lang }) => (
            <span key={lang} className="flex flex-wrap items-center gap-1">
              {drafts.length > 1 ? <span className="basis-full text-xs text-ink-3">{t(`lang.${lang}`)}</span> : null}
              <Button
                size="sm"
                data-testid={`pairs-confirm-${index}-${lang}`}
                data-confirm={lang} // 여기서 친 Enter는 행에서 친 것처럼 다음 초안으로 간다 — 스페이스와 마우스는 이 행에 머문다
                title={t("pairs.ai.confirm-hint")}
                aria-keyshortcuts={canTab ? "Enter" : undefined}
                tabIndex={tabIndex}
                disabled={isSettling}
                onClick={(event) => onRequest({ type: "confirm", blockId, lang, isMovingOn: false, pressedAt: event.timeStamp })}
              >
                {t("pairs.ai.confirm")}
                {/* 지금 친 Enter가 이것을 확인할 때만(포커스가 행이나 이 단추에) — 자리는 늘 있어 옆 단추가 밀리지 않는다 */}
                <span aria-hidden="true" className="invisible ml-1 in-focus:visible">
                  ↵
                </span>
              </Button>
              <Button
                size="sm"
                variant="ghost"
                data-testid={`pairs-discard-${index}-${lang}`}
                data-asks={`discard-${lang}`} // 묻는 동안에도 꺼지지 않는다 — 취소하면 포커스가 여기로 돌아온다
                aria-expanded={ask?.trigger === `discard-${lang}`}
                tabIndex={tabIndex}
                disabled={isSettling}
                onClick={() => onRequest({ type: "ask-discard", blockId, lang })}
              >
                {t("pairs.ai.discard")}
              </Button>
            </span>
          ))}
          {makeLang !== null && makeState === "making" ? (
            <span data-testid={`pairs-making-${index}`} className="inline-flex h-7 items-center px-2 text-xs text-ink-3">
              {t("pairs.ai.making")}
            </span>
          ) : null}
          {makeLang !== null && makeState !== "making" ? (
            <Button
              size="sm"
              variant="ghost"
              data-testid={`pairs-make-${index}`}
              tabIndex={tabIndex}
              disabled={makeState === "blocked"}
              onClick={() => onRequest({ type: "make", blockId, lang: makeLang })}
            >
              {t("pairs.ai.make")}
            </Button>
          ) : null}
          {chapterDrafts > 0 ? (
            <Button
              size="sm"
              data-testid={`pairs-chapter-${index}`}
              data-asks="chapter"
              aria-expanded={ask?.trigger === "chapter"}
              className="whitespace-nowrap"
              tabIndex={tabIndex}
              onClick={() => onRequest({ type: "ask-chapter", blockId })}
            >
              {t("pairs.ai.chapter", { n: chapterDrafts })}
            </Button>
          ) : null}
        </div>
      </div>
      {ask ? (
        <div role="gridcell" data-testid={`pairs-ask-${index}`} className={`${NOTE_CLASS} flex flex-wrap items-center gap-2`}>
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
