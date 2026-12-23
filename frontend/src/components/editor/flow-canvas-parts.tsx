// 흐름도 그림 칸에 얹는 것들 — 고른 화살표의 도구(판단의 답 · 글 · 끼우기 · 지우기), 빠진 것 알림, 확대 단추. React Flow를 들이지 않는다: 자리와 배율은 그림 칸(flow-canvas)이 준다.
"use client";

import type { ReactNode } from "react";

import { Icon, type IconName } from "@/components/ui/icons";
import type { FlowGraph } from "@/lib/api-flowchart";
import type { Issue } from "@/lib/api-preview";
import { START_ZOOM } from "@/lib/flow-geometry";
import { countEnds, MAX_FLOW_TEXT_LENGTH } from "@/lib/flow-model";
import { useT } from "@/lib/i18n";

const FLOAT_CLASS = "rounded-md border border-line-2 bg-surface shadow-md";
export const TOOL_CLASS = "inline-flex size-7 items-center justify-center rounded-md text-ink-2 hover:bg-hover hover:text-ink aria-pressed:bg-accent-soft aria-pressed:text-accent-soft-ink";
const POPOVER_WIDTH = 264; // px

interface ArrowToolsProps {
  at: { x: number; y: number }; // 칸 안의 자리(px) — 화살표 가운데
  paneWidth: number;
  isDecision: boolean; // 판단에서 나가는 화살표 — 답을 고른다
  answers: readonly string[]; // 원문의 언어로
  text: string;
  onType: (text: string) => void;
  onInsert: () => void;
  onDelete: () => void;
}

/** 고른 화살표 곁의 도구 — 판단이면 답 둘을 바로 고르고, 다른 답은 그 자리에 쓴다 */
export function ArrowTools({ at, paneWidth, isDecision, answers, text, onType, onInsert, onDelete }: ArrowToolsProps) {
  const t = useT();
  const left = Math.min(Math.max(at.x - POPOVER_WIDTH / 2, 8), Math.max(paneWidth - POPOVER_WIDTH - 8, 8));
  return (
    <div data-testid="flow-arrow-tools" role="group" aria-label={t(isDecision ? "flow.answer" : "flow.arrow")} style={{ left, top: at.y + 14, width: POPOVER_WIDTH }} className={`nodrag nopan absolute z-10 flex flex-col gap-2 p-2.5 text-sm ${FLOAT_CLASS}`}>
      <div className="flex items-center gap-1">
        <b className="flex-1 font-semibold">{t(isDecision ? "flow.answer" : "flow.arrow")}</b>
        <button type="button" data-testid="flow-arrow-tools-insert" title={t("flow.arrow-insert")} aria-label={t("flow.arrow-insert")} onClick={onInsert} className={TOOL_CLASS}>
          <Icon name="plus" />
        </button>
        <button type="button" data-testid="flow-arrow-tools-delete" title={t("flow.arrow-delete")} aria-label={t("flow.arrow-delete")} onClick={onDelete} className={TOOL_CLASS}>
          <Icon name="trash" />
        </button>
      </div>
      <div className="flex gap-1.5">
        {isDecision
          ? answers.map((answer) => (
              <button
                key={answer}
                type="button"
                data-testid={`flow-answer-${answers.indexOf(answer)}`}
                aria-pressed={text.trim() === answer}
                onClick={() => onType(answer)}
                className="h-8 rounded-md border border-line-2 px-3 hover:bg-hover aria-pressed:border-accent aria-pressed:bg-accent-soft aria-pressed:font-semibold aria-pressed:text-accent-soft-ink"
              >
                {answer}
              </button>
            ))
          : null}
        <input
          data-testid="flow-arrow-tools-text"
          aria-label={t("flow.answer-own")}
          placeholder={t(isDecision ? "flow.answer-own" : "flow.arrow-placeholder")}
          value={isDecision && answers.includes(text.trim()) ? "" : text.replaceAll("\n", " ")} // 고른 답은 단추가 보인다
          maxLength={MAX_FLOW_TEXT_LENGTH}
          onChange={(event) => onType(event.target.value)}
          className="h-8 min-w-0 flex-1 rounded-md border border-line-2 bg-surface px-2"
        />
      </div>
    </div>
  );
}

interface CheckItem {
  key: string;
  isOk: boolean;
  text: string;
  boxId: string | null; // 누르면 갈 상자
}

const GAP_CODES = [
  ["branch", "flowchart_branch"],
  ["unlinked", "flowchart_unlinked"],
  ["empty", "flowchart_box_empty"],
] as const;

/** 시작 · 끝의 수와, 서버 검사가 찾은 빠진 것 — 누르면 그 상자로. 막지는 않는다(적용한 뒤 문서의 검사에도 같은 것이 남는다) */
export function FlowChecklist({ graph, issues, onSelectBox }: { graph: FlowGraph; issues: readonly Issue[]; onSelectBox: (id: string) => void }) {
  const t = useT();
  const { starts, ends } = countEnds(graph);
  const items: CheckItem[] = [
    { key: "starts", isOk: starts === 1, text: t("flow.check.starts", { count: starts }), boxId: null },
    { key: "ends", isOk: ends >= 1, text: t("flow.check.ends", { count: ends }), boxId: null },
    ...GAP_CODES.flatMap(([key, code]) => {
      const found = issues.filter((issue) => issue.code === code);
      const count = code === "flowchart_box_empty" ? Number(found[0]?.args.count ?? 0) : found.length;
      if (count === 0 && key === "empty") return []; // 글이 빈 상자는 있을 때만 알린다
      const id = found[0]?.args.id;
      return [{ key, isOk: count === 0, text: t(count === 0 ? `flow.check.${key}-ok` : `flow.check.${key}`, { count }), boxId: typeof id === "string" ? id : null }];
    }),
  ];
  return (
    <ul data-testid="flow-checklist" aria-label={t("flow.check")} className={`absolute bottom-3 left-3 z-10 flex max-w-[calc(100%-13rem)] flex-wrap items-center gap-x-4 gap-y-1 px-3 py-2 text-xs ${FLOAT_CLASS}`}>
      {items.map(({ key, isOk, text, boxId }) => {
        const body: ReactNode = (
          <>
            <Icon name={isOk ? "check" : "warning"} className={`size-3.5 ${isOk ? "text-status-published-ink" : "text-warn"}`} />
            {text}
          </>
        );
        return (
          <li key={key} data-testid={`flow-check-${key}`} data-ok={String(isOk)}>
            {!isOk && boxId !== null ? (
              <button type="button" onClick={() => onSelectBox(boxId)} className="inline-flex items-center gap-1.5 font-medium text-warn hover:underline">
                {body}
              </button>
            ) : (
              <span className={`inline-flex items-center gap-1.5 ${isOk ? "text-ink-2" : "font-medium text-warn"}`}>{body}</span>
            )}
          </li>
        );
      })}
    </ul>
  );
}

interface ZoomPillProps {
  zoom: number;
  onZoomIn: () => void;
  onZoomOut: () => void;
  onFit: () => void;
}

/** 100%는 미리보기와 같은 크기다 */
export function ZoomPill({ zoom, onZoomIn, onZoomOut, onFit }: ZoomPillProps) {
  const t = useT();
  const buttons: [string, IconName, () => void][] = [
    ["zoom-out", "minus", onZoomOut],
    ["zoom-in", "plus", onZoomIn],
  ];
  const [out, into] = buttons.map(([key, icon, onClick]) => (
    <button key={key} type="button" data-testid={`flow-${key}`} title={t(`flow.${key}`)} aria-label={t(`flow.${key}`)} onClick={onClick} className="inline-flex size-8 items-center justify-center hover:bg-hover">
      <Icon name={icon} className="size-3" />
    </button>
  ));
  return (
    <div role="group" aria-label={t("flow.zoom")} className={`absolute right-3 bottom-3 z-10 flex items-center overflow-hidden text-xs ${FLOAT_CLASS}`}>
      {out}
      <span data-testid="flow-zoom" className="w-11 text-center tabular-nums">
        {Math.round((zoom / START_ZOOM) * 100)}%
      </span>
      {into}
      <button type="button" data-testid="flow-zoom-fit" onClick={onFit} className="h-8 border-l border-line px-3 hover:bg-hover">
        {t("flow.zoom-fit")}
      </button>
    </div>
  );
}
