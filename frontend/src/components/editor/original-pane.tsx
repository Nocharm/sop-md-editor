// 원래 Word 칸 — 들여온 판의 원래 문서를 원문 옆에 그려 대조하게 한다(D67). 커서가 선 블록의 문단을 표시하며 따라가고, 문단을 누르면 원문의 그 블록으로 간다.
// 그리지 못하면 까닭만 보인다 — 칸 머리의 받기 단추(original-download)로 Word에서 연다.
"use client";

import { useState } from "react";

import { ApiError, describeApiError } from "@/lib/api";
import type { DocLang } from "@/lib/api-documents";
import { fetchOriginalMarks } from "@/lib/api-original";
import type { BlockInfo } from "@/lib/api-preview";
import { useT } from "@/lib/i18n";
import { findBlock, findParagraph, type OriginalMarks } from "@/lib/original-model";
import { FRAME_HTML, FRAME_SANDBOX, type DrawnOriginal, type OriginalTarget, type PressedPlace } from "@/lib/original-render";
import { useApiResource } from "@/lib/use-api-resource";
import { useOriginalFrame } from "@/lib/use-original-frame";
import { useOriginalView } from "@/lib/use-original-view";

async function loadMarks(importId: number): Promise<OriginalMarks> {
  const [en, ko] = await Promise.all([fetchOriginalMarks(importId, "en"), fetchOriginalMarks(importId, "ko")]);
  return { en, ko };
}

interface OriginalFrameProps {
  original: DrawnOriginal;
  isActive: boolean;
  target: OriginalTarget | null;
  onPress: (place: PressedPlace) => void;
}

function OriginalFrame({ original, isActive, target, onPress }: OriginalFrameProps) {
  const t = useT();
  const [doc, setDoc] = useState<Document | null>(null);
  useOriginalFrame({ doc, original, isActive, target, onPress, labels: { shape: t("original.shape"), picture: t("original.picture"), altered: t("original.altered") } });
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
}

export function OriginalPane({ importId, lang, isActive, cursorBlockId, readBlocks, onSelectLine }: OriginalPaneProps) {
  const t = useT();
  const { original, isPlain, error } = useOriginalView(importId, isActive);
  const marks = useApiResource(String(importId), () => loadMarks(importId));

  function findTarget(): OriginalTarget | null {
    const paragraph = marks.data && cursorBlockId !== null ? findParagraph(marks.data, lang, cursorBlockId) : null;
    if (paragraph === null) return null;
    return { paragraph, isTable: readBlocks().find(({ id }) => id === cursorBlockId)?.kind === "table" };
  }

  function handlePress({ paragraph, inner }: PressedPlace) {
    const blocks = readBlocks();
    const ids = blocks.flatMap(({ id }) => (id === null ? [] : [id]));
    const blockId = marks.data && findBlock(marks.data, lang, ids, paragraph, inner);
    const block = blocks.find(({ id }) => id !== null && id === blockId);
    if (block) onSelectLine(block.line_start);
  }

  if (error !== null) {
    return (
      <p data-testid="original-error" role="alert" className="text-sm text-danger">
        {error instanceof ApiError ? t("original.failed", { reason: describeApiError(error, t) }) : t("original.draw-failed")}
      </p>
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
          <OriginalFrame key={importId} original={original} isActive={isActive} target={findTarget()} onPress={handlePress} />
        </div>
      ) : (
        <p data-testid="original-loading" className="text-sm text-ink-3">
          {t("original.loading")}
        </p>
      )}
    </div>
  );
}
