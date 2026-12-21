// 아이콘 등록 창 — 키 · 한국어 · 영어 이름 · 그림 파일로 임시 아이콘을 올리고 바로 원문에 넣는다. 키 꼴 · 크기 · 같은 키는 서버가 본다(거절은 rule.<code> 문구로).
"use client";

import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { describeApiError } from "@/lib/api";
import { createIcon, type IconEntry } from "@/lib/api-media";
import { useT } from "@/lib/i18n";

const ICON_FILE_TYPES = "image/png,image/svg+xml"; // backend ICON_TYPES(app/media/images.py) — 고르기 창 거름일 뿐, 서버가 내용을 다시 본다
const KEY_PATTERN = "[a-z0-9][a-z0-9\\-]{0,39}"; // backend ICON_KEY_PATTERN — 입력 칸 힌트, 판정은 서버

type RegisterNote = { kind: "missing" } | { kind: "failed"; error: unknown };

interface IconRegisterDialogProps {
  onCreated: (icon: IconEntry) => void;
  onClose: () => void;
}

export function IconRegisterDialog({ onCreated, onClose }: IconRegisterDialogProps) {
  const t = useT();
  const [key, setKey] = useState("");
  const [nameKo, setNameKo] = useState("");
  const [nameEn, setNameEn] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [note, setNote] = useState<RegisterNote | null>(null);
  const [isBusy, setIsBusy] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!key.trim() || !nameKo.trim() || !nameEn.trim() || !file) {
      setNote({ kind: "missing" });
      return;
    }
    setIsBusy(true);
    setNote(null);
    try {
      onCreated(await createIcon({ key: key.trim(), nameKo: nameKo.trim(), nameEn: nameEn.trim(), file }));
    } catch (error) {
      setNote({ kind: "failed", error });
    } finally {
      setIsBusy(false); // 넣지 못해 창이 남을 때도 다시 누를 수 있게
    }
  }

  return (
    <Modal title={t("icon-register.title")} onClose={onClose} testId="icon-register">
      <form onSubmit={handleSubmit} className="flex flex-col gap-3 text-sm">
        <label className="flex flex-col gap-1">
          {t("icon-register.key")}
          <input
            data-testid="icon-register-key"
            value={key}
            onChange={(event) => setKey(event.target.value)}
            pattern={KEY_PATTERN}
            autoComplete="off"
            className="h-8 rounded-md border border-line-2 px-2 font-mono"
          />
          <span className="text-xs text-ink-3">{t("icon-register.key-help")}</span>
        </label>
        <label className="flex flex-col gap-1">
          {t("icon-register.name-ko")}
          <input data-testid="icon-register-name-ko" value={nameKo} onChange={(event) => setNameKo(event.target.value)} className="h-8 rounded-md border border-line-2 px-2" />
        </label>
        <label className="flex flex-col gap-1">
          {t("icon-register.name-en")}
          <input data-testid="icon-register-name-en" value={nameEn} onChange={(event) => setNameEn(event.target.value)} className="h-8 rounded-md border border-line-2 px-2" />
        </label>
        <label className="flex flex-col gap-1">
          {t("icon-register.file")}
          <input data-testid="icon-register-file" type="file" accept={ICON_FILE_TYPES} onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
        </label>
        {note ? (
          <p data-testid={`icon-register-${note.kind}`} role="status" className="text-danger">
            {note.kind === "missing" ? t("icon-register.missing") : t("icon-register.failed", { reason: describeApiError(note.error, t) })}
          </p>
        ) : null}
        <div className="flex justify-end">
          <Button type="submit" variant="primary" data-testid="icon-register-submit" disabled={isBusy} aria-busy={isBusy}>
            {t("icon-register.submit")}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
