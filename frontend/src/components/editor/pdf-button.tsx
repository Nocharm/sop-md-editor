// PDF 받기 단추 — 판의 PDF 한 파일(두 언어면 영어 → 한국어 세트)을 인증 헤더로 받아 서버가 지은 이름으로 저장한다(초안은 DRAFT 물자국). 받는 동안 막고, 실패는 까닭을.
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { IconButton } from "@/components/ui/icon-button";
import { Icon } from "@/components/ui/icons";
import { describeApiError } from "@/lib/api";
import { fetchRevisionPdf } from "@/lib/api-preview";
import { useT } from "@/lib/i18n";
import type { FlushResult } from "@/lib/use-autosave";
import { useFileSave } from "@/lib/use-file-save";

interface PdfButtonProps {
  revisionId: number;
  isDraft: boolean; // 초안 PDF에는 서버가 DRAFT 물자국을 찍는다 — 단추에도 알린다
  flush?: () => Promise<FlushResult>; // 서버는 저장된 글로 조판한다 — 받기 앞에서 친 글을 먼저 보낸다
  look?: "full" | "short" | "icon"; // short는 "PDF"만(편집 화면의 머리), icon은 목록의 줄 — 온전한 이름은 툴팁과 aria-label에
}

export function PdfButton({ revisionId, isDraft, flush, look = "full" }: PdfButtonProps) {
  const t = useT();
  const saveFile = useFileSave();
  const [isBusy, setIsBusy] = useState(false);
  const [failure, setFailure] = useState<unknown>(null);

  async function handleClick() {
    setIsBusy(true);
    setFailure(null);
    try {
      const saved = flush ? await flush() : { ok: true as const };
      if (!saved.ok) {
        setFailure(saved.failure);
        return;
      }
      const { blob, fileName } = await fetchRevisionPdf(revisionId);
      saveFile(blob, fileName ?? `revision-${revisionId}.pdf`);
    } catch (error) {
      setFailure(error);
    } finally {
      setIsBusy(false);
    }
  }

  let label = t(isDraft ? "editor.pdf.download-draft" : "editor.pdf.download");
  if (isBusy) label = t("editor.pdf.busy");
  return (
    <>
      {look === "icon" ? (
        <IconButton icon="pdf" label={label} data-testid={`pdf-download-${revisionId}`} disabled={isBusy} aria-busy={isBusy} onClick={handleClick} />
      ) : (
        <Button data-testid="pdf-download" disabled={isBusy} aria-busy={isBusy} aria-label={label} title={look === "short" ? label : undefined} onClick={handleClick}>
          <Icon name="download" />
          {look === "short" && !isBusy ? t("editor.pdf.short") : label}
        </Button>
      )}
      {failure ? (
        <span data-testid="pdf-error" role="alert" className="text-xs text-danger">
          {t("editor.pdf.failed", { reason: describeApiError(failure, t) })}
        </span>
      ) : null}
    </>
  );
}
