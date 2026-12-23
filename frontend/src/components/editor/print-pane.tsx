// 출력물(PDF) 보기 — 작성자가 Word에서 저장한 종이를 그대로 그려 대조하게 한다(S14). 커서가 선 문단을 종이에서도 표시하며 따라가고, 종이를 누르면 원문의 그 문단으로 간다.
// 종이는 pdf.js가 그리고(print-render), 문단의 자리는 원본 Word의 글과 종이의 글을 맞춰 안다(print-match). 자리를 모르는 문단은 바로 앞 문단을 점선으로 — 원본 Word 칸과 같은 말이다.
"use client";

import { useState, type MouseEvent } from "react";

import { Button } from "@/components/ui/button";
import { ApiError, describeApiError } from "@/lib/api";
import type { DocLang } from "@/lib/api-documents";
import { fetchAllMarks } from "@/lib/api-original";
import type { BlockInfo } from "@/lib/api-preview";
import { useT } from "@/lib/i18n";
import { findBlock, findOwnParagraph, findPlace, listBlockIds } from "@/lib/original-model";
import { findMarks, findPressedParagraph, listInnerParagraphs, type PaperBox } from "@/lib/print-match";
import { CSS_PER_POINT, formatPercent, PAGE_GAP, stepZoom } from "@/lib/print-model";
import { UnreadablePrintError, type PrintDocument } from "@/lib/print-render";
import type { Box } from "@/lib/reveal-model";
import { useApiResource } from "@/lib/use-api-resource";
import { useCompareFollow } from "@/lib/use-compare-follow";
import { usePrintCanvas, usePrintPaper } from "@/lib/use-print-paper";
import { usePrintView, usePrintZoom, type PrintTrace } from "@/lib/use-print-view";

const MARK_PADDING = 3; // px — 표시가 글자에 붙지 않게
const LOW_FIT = 0.5; // 원본의 글 가운데 종이에서 찾은 몫이 이보다 적으면 다른 문서의 PDF일 수 있다고 알린다 — 같은 문서면 거의 1이다

interface PrintPageProps {
  print: PrintDocument;
  page: number;
  box: Box;
  scale: number;
  isNear: boolean;
  marks: readonly PaperBox[]; // 이 종이의 것만
  note: string | null; // 표시가 그 문단의 자리가 아닐 때 그렇다는 말
  onPress: (page: number, left: number, top: number) => void; // 종이의 자리(pt)
}

function PrintPage({ print, page, box, scale, isNear, marks, note, onPress }: PrintPageProps) {
  const t = useT();
  const [slot, setSlot] = useState<HTMLDivElement | null>(null);
  const isFailed = usePrintCanvas(slot, print, page, scale, isNear);
  const k = scale * CSS_PER_POINT;

  function handleClick(event: MouseEvent<HTMLDivElement>) {
    const paper = event.currentTarget.getBoundingClientRect();
    onPress(page, (event.clientX - paper.left) / k, (event.clientY - paper.top) / k);
  }

  return (
    <div data-testid={`print-page-${page + 1}`} onClick={handleClick} style={{ width: box.width, height: box.height }} className="relative mx-auto shrink-0 cursor-pointer bg-surface shadow-paper">
      <div ref={setSlot} role="img" aria-label={t("print.page", { page: page + 1 })} className="absolute inset-0" />
      {isFailed ? (
        <p role="status" className="absolute inset-x-0 top-6 text-center text-sm text-danger">
          {t("print.page-failed")}
        </p>
      ) : null}
      {marks.map((mark) => (
        <div
          key={`${mark.left} ${mark.top}`}
          data-testid="print-mark"
          data-near={note !== null || undefined}
          title={note ?? undefined}
          style={{
            left: mark.left * k - MARK_PADDING,
            top: mark.top * k - MARK_PADDING,
            width: mark.width * k + MARK_PADDING * 2,
            height: mark.height * k + MARK_PADDING * 2,
          }}
          className={`absolute border-2 border-accent ${note === null ? "bg-accent-soft mix-blend-multiply" : "border-dashed"}`} // 곱해서 칠한다 — 종이의 글이 그대로 읽힌다
        />
      ))}
    </div>
  );
}

interface PrintPaneProps {
  importId: number;
  lang: DocLang; // 지금 고치는 원문의 언어
  isActive: boolean; // 이 칸이 보인다 — 처음 보일 때 받아 연다
  cursorBlockId: string | null;
  readBlocks: () => BlockInfo[];
  onSelectLine: (line: number) => void; // 원문의 그 줄로
  beside: HTMLElement | null; // 나란히 선 미리보기의 굴림 칸 — 크게 대조일 때만
}

export function PrintPane(props: PrintPaneProps) {
  const t = useT();
  const { print, error, trace, traceError, retry } = usePrintView(props.importId, props.isActive);

  if (error !== null) {
    const isUnanswered = error instanceof ApiError; // 열지 못한 파일은 다시 해도 같다 — 칸 머리의 메뉴로 다른 파일을 올린다
    return (
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <p data-testid="print-error" role="alert" className="text-sm text-danger">
          {error instanceof UnreadablePrintError ? t(`print.${error.problem}`) : t("print.failed", { reason: describeApiError(error, t) })}
        </p>
        {isUnanswered && error.status !== 404 ? (
          <Button size="sm" data-testid="print-retry" onClick={retry}>
            {t("original.retry")}
          </Button>
        ) : null}
      </div>
    );
  }
  return (
    <div data-testid="print-pane" aria-busy={!print} data-traced={trace !== null} className="flex h-full min-h-0 flex-col gap-2">
      {traceError ? (
        <p data-testid="print-trace-error" role="status" className="text-xs text-warn">
          {t("print.no-follow", { reason: describeApiError(traceError, t) })}
        </p>
      ) : null}
      {trace && trace.fit < LOW_FIT ? (
        <p data-testid="print-misfit" role="status" className="text-xs text-warn">
          {t("print.misfit")}
        </p>
      ) : null}
      {print ? (
        <PrintPaper {...props} print={print} trace={trace} />
      ) : (
        <p data-testid="print-loading" className="text-sm text-ink-3">
          {t("print.loading")}
        </p>
      )}
    </div>
  );
}

interface PrintPaperProps extends PrintPaneProps {
  print: PrintDocument;
  trace: PrintTrace | null; // 아직 맞추는 중이면 null — 종이는 먼저 보인다
}

function PrintPaper({ importId, lang, isActive, cursorBlockId, readBlocks, onSelectLine, beside, print, trace }: PrintPaperProps) {
  const t = useT();
  const marks = useApiResource(String(importId), () => fetchAllMarks(importId));
  const [scroller, setScroller] = useState<HTMLDivElement | null>(null);
  const [zoom, setZoom] = usePrintZoom();
  const target = findTarget();
  const paper = usePrintPaper({ scroller, pages: print.pages, zoom, isActive, marks: target.boxes, markKey: target.key });
  const { scales, layout, current, near } = paper;
  const holdBeside = useCompareFollow({ preview: isActive ? beside : null, scroller, events: scroller, moveOriginal: paper.moveTo, findTop: findBlockTop, markKey: target.key });

  /** 커서가 선 문단의 자리 — 들여온 뒤에 썼거나 종이에서 찾지 못한 문단이면 바로 앞 문단의 것 */
  function findTarget(): { boxes: PaperBox[]; key: string | null; note: string | null } {
    const blocks = readBlocks();
    const places = trace?.places;
    const place = marks.data && places && cursorBlockId !== null ? findPlace(marks.data, lang, listBlockIds(blocks), cursorBlockId, (paragraph) => places.has(paragraph)) : null;
    if (!place || !trace || !marks.data) return { boxes: [], key: null, note: null };
    const isTable = blocks.find(({ id }) => id === place.blockId)?.kind === "table";
    const isOwn = place.blockId === cursorBlockId;
    const isImported = findPlace(marks.data, lang, [cursorBlockId ?? ""], cursorBlockId ?? "") !== null; // 가져온 문단인데 종이에서 찾지 못했다
    return {
      boxes: findMarks(trace.places, trace.paragraphs, place.paragraph, isTable),
      key: `${place.paragraph}${isTable ? "-table" : ""}`,
      note: isOwn ? null : t(isImported ? "print.near" : "original.near"),
    };
  }

  /** 그 블록이 온 문단의 굴림 칸 안 자리 — 나란히 선 미리보기와 굴림을 맞추는 기준 */
  function findBlockTop(blockId: string): number | null {
    const paragraph = marks.data && findOwnParagraph(marks.data, lang, blockId);
    const box = paragraph === null ? undefined : trace?.places.get(paragraph)?.[0];
    return box ? layout[box.page].top + box.top * scales[box.page] * CSS_PER_POINT : null;
  }

  async function handlePress(page: number, left: number, top: number) {
    paper.holdStill();
    holdBeside();
    const linked = await print.findLinkedPage(page, left, top).catch(() => null); // 문서 안 링크(목차)만 따라간다
    if (linked !== null) {
      paper.showPage(linked);
      return;
    }
    const paragraph = trace && findPressedParagraph(trace.places, page, left, top);
    if (!trace || !marks.data || paragraph === null) return;
    const blocks = readBlocks();
    const blockId = findBlock(marks.data, lang, listBlockIds(blocks), paragraph, listInnerParagraphs(trace.paragraphs, paragraph));
    const block = blocks.find(({ id }) => id !== null && id === blockId);
    if (block) onSelectLine(block.line_start);
  }

  const scale = scales[current] ?? 1;
  return (
    <>
      {marks.error ? (
        <p data-testid="print-marks-error" role="status" className="text-xs text-warn">
          {t("print.no-follow", { reason: describeApiError(marks.error, t) })}
        </p>
      ) : null}
      <div className="relative min-h-0 flex-1">
        <div
          ref={setScroller}
          data-testid="print-scroller"
          role="region"
          aria-label={t("original.view.print")}
          tabIndex={0} // 글쇠로도 굴린다
          className="h-full overflow-x-auto overflow-y-scroll rounded-md border border-line bg-desk" // 세로 막대는 늘 — 막대가 생겼다 없어지면 폭 맞춤이 끝없이 흔들린다
        >
          <div className="flex w-max min-w-full flex-col" style={{ padding: PAGE_GAP, gap: PAGE_GAP }}>
            {print.pages.map((_, page) => (
              <PrintPage
                key={page}
                print={print}
                page={page}
                box={layout[page]}
                scale={scales[page]}
                isNear={page >= near[0] && page <= near[1]}
                marks={target.boxes.filter((mark) => mark.page === page)}
                note={target.note}
                onPress={(...place) => void handlePress(...place)}
              />
            ))}
          </div>
        </div>
        <div className="absolute right-4 bottom-3 flex items-center gap-2 rounded-md border border-line bg-surface px-1 py-0.5 text-xs text-ink-2 shadow-lg">
          <div role="group" aria-label={t("print.zoom")} className="flex items-center">
            <Button size="sm" variant="ghost" data-testid="print-zoom-out" aria-label={t("print.zoom-out")} title={t("print.zoom-out")} onClick={() => setZoom(stepZoom(scale, -1))}>
              −
            </Button>
            <span data-testid="print-zoom" className="min-w-10 text-center tabular-nums">
              {formatPercent(scale)}
            </span>
            <Button size="sm" variant="ghost" data-testid="print-zoom-in" aria-label={t("print.zoom-in")} title={t("print.zoom-in")} onClick={() => setZoom(stepZoom(scale, 1))}>
              +
            </Button>
            <Button size="sm" variant="ghost" data-testid="print-fit" aria-pressed={zoom === "fit"} className="aria-pressed:bg-accent-soft aria-pressed:text-accent-soft-ink" onClick={() => setZoom("fit")}>
              {t("print.fit")}
            </Button>
          </div>
          <span data-testid="print-page-count" className="px-1.5 tabular-nums">
            {t("print.page-count", { page: current + 1, total: print.pages.length })}
          </span>
        </div>
      </div>
    </>
  );
}
