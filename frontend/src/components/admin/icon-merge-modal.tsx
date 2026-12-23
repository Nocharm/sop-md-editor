// 임시 아이콘을 정식 아이콘에 합치는 창 — 대상은 정식만(listMergeTargets), 원문은 그대로 두고 검사가 새 키를 알린다.
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { Select } from "@/components/ui/select";
import { describeApiError } from "@/lib/api";
import { mergeIcon } from "@/lib/api-admin";
import type { IconEntry } from "@/lib/api-media";
import { useT } from "@/lib/i18n";

interface IconMergeModalProps {
  icon: IconEntry;
  targets: IconEntry[];
  onClose: () => void;
  onMerged: () => void;
}

export function IconMergeModal({ icon, targets, onClose, onMerged }: IconMergeModalProps) {
  const t = useT();
  const [into, setInto] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [isSaving, setIsSaving] = useState(false);

  async function handleConfirm() {
    setError(null);
    setIsSaving(true);
    try {
      await mergeIcon(icon.key, into);
      onMerged();
    } catch (caught) {
      setError(caught);
      setIsSaving(false);
    }
  }

  return (
    <Modal
      title={t("admin.icons.merge-title", { key: icon.key })}
      onClose={onClose}
      testId="admin-merge-modal"
      footer={
        <>
          <Button onClick={onClose} data-testid="admin-merge-cancel">{t("common.cancel")}</Button>
          <Button variant="primary" onClick={handleConfirm} disabled={!into || isSaving} data-testid="admin-merge-confirm">
            {t("common.confirm")}
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <label className="flex flex-col gap-1 text-sm">
          {t("admin.icons.merge-into")}
          <Select
            data-testid="admin-merge-target"
            value={into}
            onChange={setInto}
            options={[{ value: "", label: t("admin.icons.merge-pick") }, ...targets.map((target) => ({ value: target.key, label: target.key, hint: `${target.name_ko} · ${target.name_en}` }))]}
          />
        </label>
        <p data-testid="admin-merge-note" className="text-sm text-ink-2">{t("admin.icons.merge-note")}</p>
        {error ? <p data-testid="admin-merge-error" role="alert" className="text-danger">{describeApiError(error, t)}</p> : null}
      </div>
    </Modal>
  );
}
