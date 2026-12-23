// Word 파일 받기 단추 — 들여온 원래 파일을 인증 헤더로 받아 저장한다. 그리지 못한 문서 · 도형은 이것으로 Word에서 본다.
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { describeApiError } from "@/lib/api";
import { fetchOriginalFile } from "@/lib/api-original";
import { useT } from "@/lib/i18n";
import { useFileSave } from "@/lib/use-file-save";

interface OriginalDownloadProps {
  importId: number;
}

export function OriginalDownload({ importId }: OriginalDownloadProps) {
  const t = useT();
  const saveFile = useFileSave();
  const [isBusy, setIsBusy] = useState(false);
  const [failure, setFailure] = useState<unknown>(null);

  async function handleClick() {
    setIsBusy(true);
    setFailure(null);
    try {
      const { blob, fileName } = await fetchOriginalFile(importId);
      saveFile(blob, fileName ?? `import-${importId}.docx`);
    } catch (error) {
      setFailure(error);
    } finally {
      setIsBusy(false);
    }
  }

  return (
    <>
      {failure ? (
        <span data-testid="original-download-error" role="alert" className="text-xs text-danger">
          {t("original.download-failed", { reason: describeApiError(failure, t) })}
        </span>
      ) : null}
      <Button size="sm" variant="ghost" className="px-1.5!" data-testid="original-download" disabled={isBusy} aria-busy={isBusy} aria-label={t("original.download")} title={t(isBusy ? "original.download-busy" : "original.download")} onClick={() => void handleClick()}>
        <Icon name="download" />
      </Button>
    </>
  );
}
