// 그림 넣기 창 — 그림 파일을 그 문서의 자산으로 올리고 원문에 ![캡션](asset:<id>). 작성자에게만 열린다(서버가 다시 본다 — 403 not_author).
"use client";

import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { describeApiError } from "@/lib/api";
import { createAsset } from "@/lib/api-media";
import { useT } from "@/lib/i18n";
import { formatImageMarkdown } from "@/lib/insert-model";

const IMAGE_FILE_TYPES = "image/png,image/jpeg,image/svg+xml"; // backend ASSET_TYPES(app/media/images.py) — 고르기 창 거름일 뿐, 서버가 내용을 다시 본다

type ImageNote = { kind: "missing" } | { kind: "failed"; error: unknown };

interface ImageDialogProps {
  documentId: number;
  onInsert: (markdown: string) => void;
  onClose: () => void;
}

export function ImageDialog({ documentId, onInsert, onClose }: ImageDialogProps) {
  const t = useT();
  const [file, setFile] = useState<File | null>(null);
  const [caption, setCaption] = useState("");
  const [note, setNote] = useState<ImageNote | null>(null);
  const [isBusy, setIsBusy] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) {
      setNote({ kind: "missing" });
      return;
    }
    setIsBusy(true);
    setNote(null);
    try {
      const asset = await createAsset(documentId, file);
      onInsert(formatImageMarkdown(caption, asset.id));
    } catch (error) {
      setNote({ kind: "failed", error });
    } finally {
      setIsBusy(false); // 넣지 못해 창이 남을 때도 다시 누를 수 있게
    }
  }

  return (
    <Modal title={t("image-dialog.title")} onClose={onClose} testId="image-dialog">
      <form onSubmit={handleSubmit} className="flex flex-col gap-3 text-sm">
        <label className="flex flex-col gap-1">
          {t("image-dialog.file")}
          <input data-testid="image-dialog-file" type="file" accept={IMAGE_FILE_TYPES} onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
        </label>
        <label className="flex flex-col gap-1">
          {t("image-dialog.caption")}
          <input data-testid="image-dialog-caption" value={caption} onChange={(event) => setCaption(event.target.value)} className="h-8 rounded-md border border-line-2 px-2" />
        </label>
        {note ? (
          <p data-testid={`image-dialog-${note.kind}`} role="status" className="text-danger">
            {note.kind === "missing" ? t("image-dialog.missing") : t("image-dialog.failed", { reason: describeApiError(note.error, t) })}
          </p>
        ) : null}
        <div className="flex justify-end">
          <Button type="submit" variant="primary" data-testid="image-dialog-submit" disabled={isBusy} aria-busy={isBusy}>
            {t("image-dialog.submit")}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
