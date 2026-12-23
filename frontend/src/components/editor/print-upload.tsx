// 출력물 PDF 올리기 단추 — PDF가 아직 없을 때 꺼진 PDF 탭 곁에(설계 S23). 고르면 바로 올린다. 원본 칸에 끌어 놓아도 같은 일을 한다(original-side).
"use client";

import { useRef } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { describeApiError } from "@/lib/api";
import { useT, type Translate } from "@/lib/i18n";
import { describePrintProblem, MAX_IMPORT_MB, PDF_ACCEPT } from "@/lib/import-model";
import { PickedFileReadError } from "@/lib/picked-file";
import type { PrintUploadFailure } from "@/lib/use-print-upload";

export function describePrintFailure(failure: PrintUploadFailure, t: Translate): string {
  if ("problem" in failure) return describePrintProblem(failure.problem, t);
  if (failure.error instanceof PickedFileReadError) return t("imports.upload.read-failed");
  return t("print.upload-failed", { reason: describeApiError(failure.error, t) });
}

interface PrintUploadProps {
  isBusy: boolean;
  failure: PrintUploadFailure | null;
  onPick: (file: File) => void;
}

export function PrintUpload({ isBusy, failure, onPick }: PrintUploadProps) {
  const t = useT();
  const inputRef = useRef<HTMLInputElement>(null);
  return (
    <>
      <input
        ref={inputRef}
        type="file"
        hidden
        accept={PDF_ACCEPT}
        data-testid="print-file-input"
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (file) onPick(file);
          event.target.value = ""; // 같은 파일을 다시 골라도 바뀜이 오게 — 읽기는 이미 시작했다
        }}
      />
      <Button size="sm" data-testid="print-choose" disabled={isBusy} aria-busy={isBusy} title={t("print.hint", { max: MAX_IMPORT_MB })} onClick={() => inputRef.current?.click()}>
        <Icon name="upload" className="size-3.5" />
        {t(isBusy ? "print.uploading" : "print.choose")}
      </Button>
      {failure ? (
        <span data-testid="print-upload-error" role="alert" className="text-xs text-danger">
          {describePrintFailure(failure, t)}
        </span>
      ) : null}
    </>
  );
}
