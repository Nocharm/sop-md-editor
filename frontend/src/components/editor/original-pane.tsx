// 원래 Word 칸 — 들여온 판의 원래 문서를 원문 옆에 그려 대조하게 한다(D67). 커서가 선 블록의 문단을 표시하며 따라가고, 문단을 누르면 원문의 그 블록으로 간다.
// 그리지 못하면 까닭만 보인다 — 칸 머리의 받기 단추(original-download)로 Word에서 연다.
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { ApiError, describeApiError } from "@/lib/api";
import type { DocLang } from "@/lib/api-documents";
import { fetchAllMarks } from "@/lib/api-original";
import type { BlockInfo } from "@/lib/api-preview";
import { useT } from "@/lib/i18n";
import { findBlock, findOwnParagraph, findPlace, listBlockIds } from "@/lib/original-model";
import { findScroller, FRAME_HTML, FRAME_SANDBOX, measureParagraphTop, type DrawnOriginal, type OriginalTarget, type PressedPlace } from "@/lib/original-render";
import { useApiResource } from "@/lib/use-api-resource";
import { useCompareFollow } from "@/lib/use-compare-follow";
import { useOriginalFrame } from "@/lib/use-original-frame";
import { useOriginalView } from "@/lib/use-original-view";

interface OriginalFrameProps {
  original: DrawnOriginal;
  isActive: boolean;
  target: OriginalTarget | null;
  onPress: (place: PressedPlace) => void;
  beside: HTMLElement | null; // 나란히 선 미리보기 — 크게 대조일 때만
  findParagraph: (blockId: string) => number | null;
}

function OriginalFrame({ original, isActive, target, onPress, beside, findParagraph }: OriginalFrameProps) {
  const t = useT();
  const [doc, setDoc] = useState<Document | null>(null);
  const labels = { shape: t("original.shape"), picture: t("original.picture"), altered: t("original.altered"), redrawn: t("original.redrawn") };
  const moveTo = useOriginalFrame({ doc, original, isActive, target, onPress: handlePress, labels });
  const holdStill = useCompareFollow({
    preview: isActive ? beside : null,
    scroller: doc && findScroller(doc),
    events: doc,
    moveOriginal: moveTo,
    findTop: (blockId) => {
      const paragraph = findParagraph(blockId);
      return doc && paragraph !== null ? measureParagraphTop(doc, paragraph) : null;
    },
    markKey: target && String(target.paragraph),
  });

  function handlePress(place: PressedPlace) {
    holdStill();
    onPress(place);
  }

  return (
    <iframe
      data-testid="original-frame"
      title={t("original.tab")}
      sandbox={FRAME_SANDBOX}
      srcDoc={FRAME_HTML}
      onLoad={(event) => setDoc(event.currentTarget.contentDocument)}
      className="h-full w-full rounded-md border border-line"
    />
  );
}

interface OriginalPaneProps {
  importId: number;
  lang: DocLang; // 지금 고치는 원문의 언어
  isActive: boolean; // 이 칸이 보인다 — 처음 보일 때 받아 그린다
  cursorBlockId: string | null;
  readBlocks: () => BlockInfo[];
  onSelectLine: (line: number) => void; // 원문의 그 줄로
  beside: HTMLElement | null; // 나란히 선 미리보기의 굴림 칸 — 크게 대조일 때만
}

export function OriginalPane({ importId, lang, isActive, cursorBlockId, readBlocks, onSelectLine, beside }: OriginalPaneProps) {
  const t = useT();
  const { original, isPlain, error, retry } = useOriginalView(importId, isActive);
  const marks = useApiResource(String(importId), () => fetchAllMarks(importId));

  function findTarget(): OriginalTarget | null {
    if (!marks.data || cursorBlockId === null) return null;
    const blocks = readBlocks();
    const place = findPlace(marks.data, lang, listBlockIds(blocks), cursorBlockId);
    if (!place) return null;
    const isTable = blocks.find(({ id }) => id === place.blockId)?.kind === "table";
    return { paragraph: place.paragraph, isTable, note: place.blockId === cursorBlockId ? null : t("original.near") };
  }

  function handlePress({ paragraph, inner }: PressedPlace) {
    const blocks = readBlocks();
    const blockId = marks.data && findBlock(marks.data, lang, listBlockIds(blocks), paragraph, inner);
    const block = blocks.find(({ id }) => id !== null && id === blockId);
    if (block) onSelectLine(block.line_start);
  }

  if (error !== null) {
    const isUnanswered = error instanceof ApiError; // 그리지 못한 문서는 다시 해도 같다
    return (
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <p data-testid="original-error" role="alert" className="text-sm text-danger">
          {isUnanswered ? t("original.failed", { reason: describeApiError(error, t) }) : t("original.draw-failed")}
        </p>
        {isUnanswered && error.status !== 404 ? (
          <Button size="sm" data-testid="original-retry" onClick={retry}>
            {t("original.retry")}
          </Button>
        ) : null}
      </div>
    );
  }
  return (
    <div data-testid="original-pane" aria-busy={!original} className="flex h-full min-h-0 flex-col gap-2">
      {marks.error ? (
        <p data-testid="original-marks-error" role="status" className="text-xs text-warn">
          {t("original.no-follow", { reason: describeApiError(marks.error, t) })}
        </p>
      ) : null}
      {isPlain ? (
        <p data-testid="original-plain" role="status" className="text-xs text-warn">
          {t("original.plain")}
        </p>
      ) : null}
      {original ? (
        <div className="min-h-0 flex-1">
          <OriginalFrame
            key={importId}
            original={original}
            isActive={isActive}
            target={findTarget()}
            onPress={handlePress}
            beside={beside}
            findParagraph={(blockId) => marks.data && findOwnParagraph(marks.data, lang, blockId)}
          />
        </div>
      ) : (
        <p data-testid="original-loading" className="text-sm text-ink-3">
          {t("original.loading")}
        </p>
      )}
    </div>
  );
}
