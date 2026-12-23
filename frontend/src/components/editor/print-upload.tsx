// 출력물 PDF 올리기 상자 — 원본 Word 칸의 "출력물(PDF)"에 아직 파일이 없을 때. 끌어 놓거나 고르면 바로 올린다. 올릴 수 없는 사람에게는 한 문장만 보인다.
"use client";

import { useRef, useState, type DragEvent } from "react";

import { Button } from "@/components/ui/button";
import { describeApiError } from "@/lib/api";
import type { PrintFile } from "@/lib/api-documents";
import { useT, type Translate } from "@/lib/i18n";
import { describePrintProblem, MAX_IMPORT_MB, PDF_ACCEPT } from "@/lib/import-model";
import { PickedFileReadError } from "@/lib/picked-file";
import { usePrintUpload, type PrintUploadFailure } from "@/lib/use-print-upload";

export function describePrintFailure(failure: PrintUploadFailure, t: Translate): string {
  if ("problem" in failure) return describePrintProblem(failure.problem, t);
  if (failure.error instanceof PickedFileReadError) return t("imports.upload.read-failed");
  return t("print.upload-failed", { reason: describeApiError(failure.error, t) });
}

interface PrintUploadProps {
  importId: number;
  canChange: boolean; // 서버 판정(actions의 change_print)
  onUploaded: (print: PrintFile) => void;
}

export function PrintUpload({ importId, canChange, onUploaded }: PrintUploadProps) {
  const t = useT();
  const inputRef = useRef<HTMLInputElement>(null);
  const [isOver, setIsOver] = useState(false);
  const { isBusy, failure, upload } = usePrintUpload(importId, onUploaded);

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setIsOver(false);
    const [file] = Array.from(event.dataTransfer.files);
    if (file) void upload(file);
  }

  if (!canChange) {
    return (
      <p data-testid="print-none" className="text-sm text-ink-3">
        {t("print.none")}
      </p>
    );
  }
  return (
    <div
      data-testid="print-dropzone"
      aria-busy={isBusy}
      onDragOver={(event) => {
        event.preventDefault();
        setIsOver(true);
      }}
      onDragLeave={() => setIsOver(false)}
      onDrop={handleDrop}
      className={`flex h-full flex-col items-center justify-center gap-3 rounded-md border border-dashed p-6 text-center text-sm ${isOver ? "border-accent bg-accent-soft" : "border-line-2 bg-sunken"}`}
    >
      <p className="max-w-md text-ink-2">{t("print.hint")}</p>
      <p className="text-xs text-ink-3">{t("print.drop", { max: MAX_IMPORT_MB })}</p>
      <input
        ref={inputRef}
        type="file"
        hidden
        accept={PDF_ACCEPT}
        data-testid="print-file-input"
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (file) void upload(file);
          event.target.value = ""; // 같은 파일을 다시 골라도 바뀜이 오게 — 읽기는 이미 시작했다
        }}
      />
      <Button data-testid="print-choose" disabled={isBusy} onClick={() => inputRef.current?.click()}>
        {t(isBusy ? "print.uploading" : "print.choose")}
      </Button>
      {failure ? (
        <p data-testid="print-upload-error" role="alert" className="max-w-md text-danger">
          {describePrintFailure(failure, t)}
        </p>
      ) : null}
    </div>
  );
}
