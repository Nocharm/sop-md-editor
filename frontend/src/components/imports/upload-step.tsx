// 새 문서 창의 "Word에서" — 파일 끌어 놓기 · 고르기, 올리기 앞 검사(.doc · 25 MB), 읽는 동안(60초까지)의 안내와 멈춤. 읽기가 끝나면 미리보기 화면(/import/<id>)으로 간다.
"use client";

import { useRouter } from "next/navigation";
import { useRef, useState, type DragEvent, type RefObject } from "react";

import { Button } from "@/components/ui/button";
import { describeApiError } from "@/lib/api";
import { uploadImport } from "@/lib/api-imports";
import { useT } from "@/lib/i18n";
import { checkImportFile, describeFileProblem, formatFileSize, MAX_IMPORT_MB } from "@/lib/import-model";
import { isAnswerLost } from "@/lib/review-errors";
import { useIntervalWhile } from "@/lib/use-interval";

interface UploadStepProps {
  initialFile?: File | null;
  isFromEditor?: boolean; // 편집기에 놓은 파일 — 이 문서는 바뀌지 않는다고 알린다
  abortRef: RefObject<AbortController | null>; // 창을 닫으면 부모가 끊는다 — 닫은 뒤 늦은 답이 화면을 옮기지 않게
}

export function UploadStep({ initialFile = null, isFromEditor = false, abortRef }: UploadStepProps) {
  const t = useT();
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(initialFile);
  const [isOver, setIsOver] = useState(false);
  const [isReading, setIsReading] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState<unknown>(null);
  const [isStopped, setIsStopped] = useState(false);
  const [dropNote, setDropNote] = useState<"one-file" | null>(null);
  useIntervalWhile(isReading, 1000, () => setSeconds((count) => count + 1));

  const problem = file ? checkImportFile(file) : null;

  function chooseFile(files: FileList | readonly File[] | null | undefined) {
    const list = Array.from(files ?? []);
    if (list.length === 0) return;
    setDropNote(list.length > 1 ? "one-file" : null);
    setFile(list[0]);
    setError(null);
    setIsStopped(false);
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setIsOver(false);
    if (!isReading) chooseFile(event.dataTransfer.files);
  }

  async function handleRead() {
    if (!file || problem !== null) return;
    const controller = new AbortController();
    abortRef.current = controller;
    setIsReading(true);
    setSeconds(0);
    setError(null);
    setIsStopped(false);
    try {
      const view = await uploadImport(file, controller.signal);
      router.push(`/import/${view.id}`);
    } catch (caught) {
      setIsReading(false);
      if (controller.signal.aborted) setIsStopped(true);
      else setError(caught);
    }
  }

  return (
    <div className="flex flex-col gap-3 text-sm">
      {isFromEditor ? (
        <p data-testid="import-from-editor" className="text-ink-2">
          {t("imports.upload.from-editor")}
        </p>
      ) : null}
      <div
        data-testid="import-dropzone"
        onDragOver={(event) => {
          event.preventDefault();
          setIsOver(true);
        }}
        onDragLeave={() => setIsOver(false)}
        onDrop={handleDrop}
        className={`flex flex-col items-start gap-2 rounded-md border border-dashed p-4 ${isOver ? "border-accent bg-accent-soft" : "border-line-2 bg-surface"}`}
      >
        <p className="text-ink-2">{t("imports.upload.hint", { max: MAX_IMPORT_MB })}</p>
        <p data-testid="import-doc-note" className="text-xs text-ink-3">
          {t("imports.upload.doc-note")}
        </p>
        <input
          ref={inputRef}
          type="file"
          hidden
          accept=".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          data-testid="import-file-input"
          onChange={(event) => {
            chooseFile(event.target.files);
            event.target.value = ""; // 같은 파일을 다시 골라도 바뀜이 오게
          }}
        />
        <Button data-testid="import-choose" disabled={isReading} onClick={() => inputRef.current?.click()}>
          {file ? t("imports.upload.choose-other") : t("imports.upload.choose")}
        </Button>
      </div>
      {dropNote ? (
        <p data-testid="import-one-file" role="status" className="text-warn">
          {t("imports.upload.one-file")}
        </p>
      ) : null}
      {file ? (
        <p data-testid="import-file" className="[overflow-wrap:anywhere]">
          {file.name} <span className="text-ink-3">({formatFileSize(file.size)})</span>
        </p>
      ) : null}
      {problem ? (
        <p data-testid="import-file-problem" role="alert" className="text-danger">
          {describeFileProblem(problem, t)}
        </p>
      ) : null}
      {error ? (
        <p data-testid="import-read-error" role="alert" className="text-danger">
          {isAnswerLost(error) ? t("imports.upload.answer-lost") : describeApiError(error, t)}
        </p>
      ) : null}
      {isStopped ? (
        <p data-testid="import-read-stopped" role="status" className="text-ink-2">
          {t("imports.upload.stopped")}
        </p>
      ) : null}
      {isReading ? (
        <p data-testid="import-reading" role="status" className="text-ink-2">
          {t("imports.upload.reading", { seconds })}
        </p>
      ) : null}
      <div className="flex gap-2">
        {isReading ? (
          <Button data-testid="import-read-stop" onClick={() => abortRef.current?.abort()}>
            {t("imports.upload.stop")}
          </Button>
        ) : (
          <Button variant="primary" data-testid="import-read" disabled={!file || problem !== null} onClick={handleRead}>
            {t("imports.upload.read")}
          </Button>
        )}
      </div>
    </div>
  );
}
