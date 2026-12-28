// 나란히 보기 표의 한 행 — 두 언어 칸(칸 두 번 누름은 그 자리를 편집 화면으로), 칸마다의 칩과 단추(pair-cell-side), 의심 한 줄과 묻는 줄, 고른 행에는 검사의 온전한 말. 검사 · 초안은 서버가 보낸 값을 그린다.
// 왼쪽 띠(띠 쪽 모서리 직각)는 막음 danger · 볼 것 warn · 확인할 번역 accent — 무엇인지는 칩이 말로 한다. memo — 묶음 하나가 와도 바뀐 행만 다시 그려지게, props는 글 · 수 · 참거짓이거나 그대로인 객체여야 한다.
"use client";

import { memo } from "react";

import { PreviewHtml } from "@/components/preview-html";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import type { DocLang } from "@/lib/api-documents";
import type { PairRow } from "@/lib/api-pairs";
import { describeCheck } from "@/lib/check-model";
import { useT } from "@/lib/i18n";
import { LANG_ORDER } from "@/lib/lang-switch-model";
import { listIssueChips, listLookKinds } from "@/lib/pair-progress";
import { type PairRequest, type RowWork } from "@/lib/pairs-model";
import { drawBar } from "@/lib/motion";
import { revealRow } from "@/lib/row-view";
import { isFocusFree } from "@/lib/use-focus-move";

import { PairCellSide } from "./pair-cell-side";
import { PairRowNotes } from "./pair-row-notes";
import { PairSuspectNote } from "./pair-suspect-note";

/** 표의 격자 — 머리와 행이 같은 것을 쓴다 */
export const PAIR_GRID = "grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)]";

// 초안 표시는 칸의 꼬리표와 왼쪽 띠가 맡는다 — 미리보기가 블록에 스스로 그리는 같은 표시(preview.css [data-ai-draft])는 겹치지 않게 거둔다. preview.css는 층 밖이라 !가 있어야 이긴다
const CELL_CLASS = "flex min-w-0 items-start gap-3 px-3 py-2 [&>.md-doc]:min-w-0 [&>.md-doc]:flex-1 [&_[data-ai-draft]]:outline-none! [&_[data-ai-draft]]:after:content-none! [&_table[data-ai-draft]]:before:content-none!";

interface PairTableRowProps extends RowWork {
  row: PairRow;
  index: number;
  isSelected: boolean;
  isTabStop: boolean; // Tab이 서는 행 — 고른 행, 고른 것이 없으면 첫 행
  isArrival: boolean; // 주소의 ?block이 가리킨 행
  writable: readonly DocLang[]; // 내가 확인 · 버리기를 할 수 있는 언어
  onRequest: (request: PairRequest) => void;
}

function pickBand(row: PairRow): string {
  if (row.issues.some((issue) => issue.severity === "block")) return "border-l-danger";
  const kinds = listLookKinds(row);
  if (kinds.some((kind) => kind !== "draft")) return "border-l-warn-mark";
  return kinds.length > 0 ? "border-l-accent" : "border-l-transparent";
}

/** ?block으로 온 행이 그려질 때 한 번(함수가 모듈에 하나라 다시 그릴 때는 불리지 않는다) — 그사이 사람이 다른 곳을 쓰고 있으면 포커스를 빼앗지 않는다 */
function arriveAtRow(element: HTMLDivElement | null): void {
  if (!element) return;
  revealRow(element);
  drawBar(element);
  if (isFocusFree()) element.focus({ preventScroll: true });
}

export const PairTableRow = memo(function PairTableRow({ row, index, isSelected, isTabStop, isArrival, writable, onRequest, ...work }: PairTableRowProps) {
  const t = useT();
  const { block_id: blockId, issues } = row;
  const chips = listIssueChips(row);
  return (
    <div
      ref={isArrival ? arriveAtRow : undefined}
      role="row"
      aria-selected={isSelected}
      tabIndex={isTabStop ? 0 : -1}
      data-testid={`pairs-row-${index}`}
      data-row-id={blockId}
      data-picked={isSelected}
      data-selected={isSelected ? "true" : "false"}
      data-has-issues={issues.length > 0 ? "true" : "false"}
      data-suspect={row.suspect === null ? "none" : row.suspect.dismissed_by === null ? "open" : "dismissed"}
      onClick={() => onRequest({ type: "select", blockId })}
      className={`reveal-row relative scroll-mt-28 scroll-mb-4 border-b border-l-4 border-b-line last:border-b-0 focus-visible:-outline-offset-2! ${pickBand(row)} ${isSelected ? "bg-accent-soft/60" : "hover:bg-hover/60"}`}
    >
      {blockId === "front-matter" ? <p className="px-3 pt-1 text-xs text-ink-3">{t("pairs.front-matter")}</p> : null}
      <div className={PAIR_GRID}>
        {LANG_ORDER.map((lang, column) => {
          const side = row[lang];
          return (
            <div
              key={lang}
              role="gridcell"
              data-lang={lang}
              data-testid={`${side ? "pairs-cell" : "pairs-missing"}-${index}-${lang}`}
              title={t("pairs.open-hint")}
              onDoubleClick={() => onRequest({ type: "open", blockId, lang })}
              className={`${CELL_CLASS} ${column > 0 ? "border-l border-line" : ""} ${side ? "" : "bg-sunken text-sm text-ink-3"}`}
            >
              {side ? <PreviewHtml html={side.html} onFollow={(linkedId) => onRequest({ type: "follow", blockId: linkedId })} /> : <span className="flex-1">{t("pairs.missing")}</span>}
              {column === LANG_ORDER.length - 1 && work.chapterDrafts > 0 ? (
                // 장 제목의 줄 — 이 장의 것을 한꺼번에. 여느 단추와 달리 늘 보인다: 이 줄이 하는 일이다
                <Button
                  size="sm"
                  data-testid={`pairs-chapter-${index}`}
                  data-asks="chapter"
                  aria-expanded={work.ask?.trigger === "chapter"}
                  className="shrink-0 whitespace-nowrap"
                  tabIndex={isTabStop ? 0 : -1}
                  onClick={() => onRequest({ type: "ask-chapter", blockId })}
                  onDoubleClick={(event) => event.stopPropagation()}
                >
                  <Icon name="checks" className="size-3.5" />
                  {t("pairs.ai.chapter", { n: work.chapterDrafts })}
                </Button>
              ) : null}
              <PairCellSide blockId={blockId} index={index} lang={lang} side={side} chips={chips.filter((chip) => chip.lang === lang)} isWritable={writable.includes(lang)} work={work} canTab={isTabStop} onRequest={onRequest} />
            </div>
          );
        })}
        <PairRowNotes index={index} work={work} onRequest={onRequest} />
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
