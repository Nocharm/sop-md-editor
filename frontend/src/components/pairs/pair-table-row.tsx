// 짝 보기 표의 한 행 — 두 언어 칸(칸 두 번 누름은 그 자리를 편집 화면으로)과 AI 일(pair-row-ai), 고른 행에는 검사. 검사 · 초안은 서버가 보낸 값을 그린다.
// 왼쪽 막대는 막음 danger · 경고 warn(막대 쪽 모서리 직각), 확인하지 않은 AI 초안이면 긴 점선, 닫지 않은 AI 의심이면 짧은 점(dotted)이고 행 아래 의심 한 줄(pair-suspect-note)이 붙는다. memo — 묶음 하나가 와도 바뀐 행만 다시 그려지게, props는 글 · 수 · 참거짓이거나 그대로인 객체여야 한다.
"use client";

import { memo } from "react";

import { PreviewHtml } from "@/components/preview-html";
import type { DocLang } from "@/lib/api-documents";
import type { PairRow } from "@/lib/api-pairs";
import { describeCheck } from "@/lib/check-model";
import { useT } from "@/lib/i18n";
import { LANG_ORDER } from "@/lib/lang-switch-model";
import { hasDraft, hasOpenSuspect, listRowDrafts, type PairRequest, type RowWork } from "@/lib/pairs-model";
import { revealRow } from "@/lib/row-view";
import { isFocusFree } from "@/lib/use-focus-move";

import { PairRowAi } from "./pair-row-ai";
import { PairSuspectNote } from "./pair-suspect-note";

/** 표의 격자 — 머리와 행이 같은 것을 쓴다. 단추 칸은 폭이 정해져 있어 행마다 글 칸의 폭이 같다(11rem — 영어의 "Confirm chapter (120)"이 한 줄에 드는 폭) */
export const PAIR_GRID = {
  read: "grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)]",
  work: "grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)_11rem]",
} as const;

// 초안 표시는 칸의 꼬리표와 왼쪽 점선이 맡는다 — 미리보기가 블록에 스스로 그리는 같은 표시(preview.css [data-ai-draft])는 겹치지 않게 거둔다. preview.css는 층 밖이라 !가 있어야 이긴다
const CELL_CLASS = "flex min-w-0 items-start gap-2 px-3 py-2 [&>.md-doc]:min-w-0 [&>.md-doc]:flex-1 [&_[data-ai-draft]]:outline-none! [&_[data-ai-draft]]:after:content-none! [&_table[data-ai-draft]]:before:content-none!";

interface PairTableRowProps extends RowWork {
  row: PairRow;
  index: number;
  isSelected: boolean;
  isTabStop: boolean; // Tab이 서는 행 — 고른 행, 고른 것이 없으면 첫 행
  isArrival: boolean; // 주소의 ?block이 가리킨 행
  writable: readonly DocLang[]; // 내가 확인 · 버리기를 할 수 있는 언어 — 비었으면 단추 칸이 없다
  onRequest: (request: PairRequest) => void;
}

function pickBand(row: PairRow): string {
  const isDraft = hasDraft(row);
  const style = isDraft ? "[border-left-style:dashed]" : "";
  if (row.issues.some((issue) => issue.severity === "block")) return `border-l-danger ${style}`;
  if (row.issues.length > 0 || isDraft) return `border-l-warn ${style}`;
  // AI 의심은 경고도 막음도 아니다 — 색이 아니라 점(dotted)과 행 아래 "의심" 꼬리표로 가른다(초안은 dashed)
  return hasOpenSuspect(row) ? "border-l-ink-2 [border-left-style:dotted]" : "border-l-transparent";
}

/** ?block으로 온 행이 그려질 때 한 번(함수가 모듈에 하나라 다시 그릴 때는 불리지 않는다) — 그사이 사람이 다른 곳을 쓰고 있으면 포커스를 빼앗지 않는다 */
function arriveAtRow(element: HTMLDivElement | null): void {
  if (!element) return;
  revealRow(element);
  if (isFocusFree()) element.focus({ preventScroll: true });
}

export const PairTableRow = memo(function PairTableRow({ row, index, isSelected, isTabStop, isArrival, writable, onRequest, ...work }: PairTableRowProps) {
  const t = useT();
  const { block_id: blockId, issues } = row;
  return (
    <div
      ref={isArrival ? arriveAtRow : undefined}
      role="row"
      aria-selected={isSelected}
      tabIndex={isTabStop ? 0 : -1}
      data-testid={`pairs-row-${index}`}
      data-row-id={blockId}
      data-selected={isSelected ? "true" : "false"}
      data-has-issues={issues.length > 0 ? "true" : "false"}
      data-suspect={row.suspect === null ? "none" : row.suspect.dismissed_by === null ? "open" : "dismissed"}
      onClick={() => onRequest({ type: "select", blockId })}
      className={`scroll-mt-44 scroll-mb-4 border-b border-l-4 border-b-line last:border-b-0 focus-visible:-outline-offset-2! ${pickBand(row)} ${isSelected ? "bg-accent-soft" : ""}`}
    >
      {blockId === "front-matter" ? <p className="px-3 pt-1 text-xs text-ink-3">{t("pairs.front-matter")}</p> : null}
      <div className={writable.length > 0 ? PAIR_GRID.work : PAIR_GRID.read}>
        {LANG_ORDER.map((lang, column) => {
          const side = row[lang];
          return (
            <div
              key={lang}
              role="gridcell"
              data-testid={`${side ? "pairs-cell" : "pairs-missing"}-${index}-${lang}`}
              title={t("pairs.open-hint")}
              onDoubleClick={() => onRequest({ type: "open", blockId, lang })}
              className={`${CELL_CLASS} ${column > 0 ? "border-l border-line" : ""} ${side ? "" : "bg-sunken text-sm text-ink-3"}`}
            >
              {side ? <PreviewHtml html={side.html} onFollow={(linkedId) => onRequest({ type: "follow", blockId: linkedId })} /> : t("pairs.missing")}
              {side?.is_draft ? (
                <span data-testid={`pairs-draft-${index}-${lang}`} title={t("pairs.ai.tag-hint")} className="shrink-0 rounded-sm border border-warn px-1 text-xs text-warn">
                  {t("pairs.ai.label")}
                  <span className="sr-only"> — {t("pairs.ai.tag-hint")}</span>
                </span>
              ) : null}
            </div>
          );
        })}
        {writable.length > 0 ? (
          <PairRowAi blockId={blockId} index={index} drafts={listRowDrafts(row, writable)} work={work} canTab={isTabStop} onRequest={onRequest} />
        ) : null}
      </div>
      {row.suspect ? <PairSuspectNote blockId={blockId} index={index} suspect={row.suspect} canDismiss={work.canDismiss} isClosing={work.isClosing} canTab={isTabStop} onRequest={onRequest} /> : null}
      {isSelected && issues.length > 0 ? (
        <ul data-testid={`pairs-issues-${index}`} className="flex flex-col gap-1 border-t border-line px-3 py-2 text-sm">
          {issues.map((issue, position) => (
            <li key={position} className={issue.severity === "block" ? "text-danger" : "text-ink-2"}>
              <span className="mr-2 text-xs text-ink-3">{t(`lang.${issue.lang}`)}</span>
              {describeCheck(issue, t)}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
});
