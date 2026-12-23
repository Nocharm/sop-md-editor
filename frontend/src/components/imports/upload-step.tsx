// Word 올리기 — 새 문서 창의 "Word에서"와 다시 들여오기 창(revisionId)이 함께 쓴다. 파일 끌어 놓기 · 고르기, 올리기 앞 검사(.doc · 25 MB), 읽는 동안(줄 서기까지 90초)의 안내와 멈춤. 읽기가 끝나면 미리보기 화면(/import/<id>)으로 간다.
// 고르거나 놓는 순간 바이트 읽기를 시작한다(pickFile) — 회사 PC의 문서 보안(DRM)은 파일을 늦게 읽으면 거절한다(sop-archivist에서 겪음). 올리기는 그 바이트로 한다.
// 부품이 사라지면(탭을 옮김 · 창을 닫음) 요청을 끊고, 끊긴 요청의 답은 화면을 옮기지 않는다.
"use client";

import { useRouter } from "next/navigation";
import { useRef, useState, type DragEvent } from "react";

import { Button } from "@/components/ui/button";
import { describeApiError } from "@/lib/api";
import { uploadImport, uploadReimport } from "@/lib/api-imports";
import { useT } from "@/lib/i18n";
import { checkImportFile, describeFileProblem, formatFileSize, MAX_IMPORT_MB } from "@/lib/import-model";
import { buildUploadFile, pickFile, PickedFileReadError, type PickedFile } from "@/lib/picked-file";
import { isAnswerLost } from "@/lib/review-errors";
import { useAbortOnUnmount } from "@/lib/use-abort-on-unmount";
import { useIntervalWhile } from "@/lib/use-interval";

interface UploadStepProps {
  initialFile?: PickedFile | null;
  isFromEditor?: boolean; // 편집기에 놓은 파일 — 이 문서는 바뀌지 않는다고 알린다
  revisionId?: number; // 이 판에 다시 들여온다 — 없으면 새 문서를 만들 읽기
}

export function UploadStep({ initialFile = null, isFromEditor = false, revisionId }: UploadStepProps) {
  const t = useT();
  const router = useRouter();
  const inputRef = useRef<HTMLInputElement>(null);
  const controllerRef = useRef<AbortController | null>(null); // 읽는 중인 요청 하나 — 있으면 새로 시작하지 않는다
  useAbortOnUnmount(controllerRef);
  const [picked, setPicked] = useState<PickedFile | null>(initialFile);
  const [isOver, setIsOver] = useState(false);
  const [isReading, setIsReading] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState<unknown>(null);
  const [isStopped, setIsStopped] = useState(false);
  const [dropNote, setDropNote] = useState<"one-file" | null>(null);
  useIntervalWhile(isReading, 1000, () => setSeconds((count) => count + 1));

  const problem = picked ? checkImportFile(picked) : null;

  function chooseFile(files: FileList | readonly File[] | null | undefined) {
    const list = Array.from(files ?? []);
    if (list.length === 0) return;
    setDropNote(list.length > 1 ? "one-file" : null);
    setPicked(pickFile(list[0])); // 읽기는 여기서 시작한다
    setError(null);
    setIsStopped(false);
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setIsOver(false);
    if (!isReading) chooseFile(event.dataTransfer.files);
  }

  async function handleRead() {
    if (!picked || problem !== null || controllerRef.current !== null) return;
    const controller = new AbortController();
    controllerRef.current = controller;
    setIsReading(true);
    setSeconds(0);
    setError(null);
    setIsStopped(false);
    try {
      const file = await buildUploadFile(picked);
      const view = await (revisionId === undefined ? uploadImport(file, controller.signal) : uploadReimport(revisionId, file, controller.signal));
      if (controller.signal.aborted) return; // 끊은 뒤에 온 답 — 떠난 사람의 화면을 옮기지 않는다
      router.push(`/import/${view.id}`);
    } catch (caught) {
      controllerRef.current = null;
      setIsReading(false);
      if (controller.signal.aborted) setIsStopped(true);
      else setError(caught);
    }
  }

  function describeReadError(caught: unknown): string {
    if (caught instanceof PickedFileReadError) return t("imports.upload.read-failed");
    return isAnswerLost(caught) ? t("imports.upload.answer-lost") : describeApiError(caught, t);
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
            event.target.value = ""; // 같은 파일을 다시 골라도 바뀜이 오게 — 이미 읽기를 시작한 뒤라 지워도 바이트는 남는다
          }}
        />
        <Button data-testid="import-choose" disabled={isReading} onClick={() => inputRef.current?.click()}>
          {picked ? t("imports.upload.choose-other") : t("imports.upload.choose")}
        </Button>
      </div>
      {dropNote ? (
        <p data-testid="import-one-file" role="status" className="text-warn">
          {t("imports.upload.one-file")}
        </p>
      ) : null}
      {picked ? (
        <p data-testid="import-file" className="[overflow-wrap:anywhere]">
          {picked.name} <span className="text-ink-3">({formatFileSize(picked.size)})</span>
        </p>
      ) : null}
      {problem ? (
        <p data-testid="import-file-problem" role="alert" className="text-danger">
          {describeFileProblem(problem, t)}
        </p>
      ) : null}
      {error ? (
        <p data-testid="import-read-error" role="alert" className="text-danger">
          {describeReadError(error)}
        </p>
      ) : null}
      {isStopped ? (
        <p data-testid="import-read-stopped" role="status" className="text-ink-2">
          {t("imports.upload.stopped")}
        </p>
      ) : null}
      {isReading ? (
        <div className="flex flex-wrap items-center gap-3">
          {/* 말은 한 번만 알린다 — 1초마다 바뀌는 초는 알림 밖에 둔다 */}
          <p data-testid="import-reading" role="status" className="text-ink-2">
            {t("imports.upload.reading")}
          </p>
          <span data-testid="import-reading-seconds" aria-hidden="true" className="text-ink-3 tabular-nums">
            {t("imports.upload.elapsed", { seconds })}
          </span>
          <Button size="sm" data-testid="import-read-stop" onClick={() => controllerRef.current?.abort()}>
            {t("imports.upload.stop")}
          </Button>
        </div>
      ) : null}
      <div className="flex gap-2">
        {/* 읽는 동안에도 자리를 지킨다(꺼진 채) — 두 번 눌러도 둘째가 멈추기에 걸리지 않는다 */}
        <Button variant="primary" data-testid="import-read" disabled={!picked || problem !== null || isReading} onClick={handleRead}>
          {t("imports.upload.read")}
        </Button>
      </div>
    </div>
  );
}
