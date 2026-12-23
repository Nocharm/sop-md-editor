// 관리 · 아이콘 탭 — 상태 거르기(기본 provisional) · 행마다 그림 · 키 · 이름 둘 · 만든 사람 · 정식으로(promote) · 합치기(merge).
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { describeApiError } from "@/lib/api";
import { mergeIcon, promoteIcon } from "@/lib/api-admin";
import { listIcons, type IconEntry } from "@/lib/api-media";
import { buildIconImagePath } from "@/lib/api-preview";
import { filterIcons, listMergeTargets, type IconStatusFilter } from "@/lib/admin-model";
import { useT } from "@/lib/i18n";
import { useApiResource } from "@/lib/use-api-resource";
import { useMediaLoader, useMediaUrl, type MediaLoader } from "@/lib/use-media-blobs";

const STATUS_FILTERS: IconStatusFilter[] = ["provisional", "official", "merged", "all"];
const FIELD_CLASS = "h-8 rounded-md border border-line-2 bg-surface px-2 text-sm";

function IconImage({ loader, iconKey }: { loader: MediaLoader; iconKey: string }) {
  const url = useMediaUrl(loader, buildIconImagePath(iconKey));
  // eslint-disable-next-line @next/next/no-img-element -- 인증 헤더로 받은 blob 주소라 next/image가 못 쓴다
  return url ? <img src={url} alt="" className="size-8 object-contain" /> : <span className="inline-block size-8 rounded border border-dashed border-line-2" />;
}

interface MergeModalProps {
  icon: IconEntry;
  targets: IconEntry[];
  onClose: () => void;
  onMerged: () => void;
}

function MergeModal({ icon, targets, onClose, onMerged }: MergeModalProps) {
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
          <select data-testid="admin-merge-target" className={FIELD_CLASS} value={into} onChange={(event) => setInto(event.target.value)}>
            <option value="">{t("admin.icons.merge-pick")}</option>
            {targets.map((target) => (
              <option key={target.key} value={target.key}>{`${target.key} — ${target.name_en} / ${target.name_ko}`}</option>
            ))}
          </select>
        </label>
        <p data-testid="admin-merge-note" className="text-sm text-ink-2">{t("admin.icons.merge-note")}</p>
        {error ? <p data-testid="admin-merge-error" role="alert" className="text-danger">{describeApiError(error, t)}</p> : null}
      </div>
    </Modal>
  );
}

export function IconsTab() {
  const t = useT();
  const loader = useMediaLoader();
  const { data, error, isLoading, reload } = useApiResource("admin-icons", listIcons);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<IconStatusFilter>("provisional");
  const [merging, setMerging] = useState<IconEntry | null>(null);
  const [actionError, setActionError] = useState<unknown>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);

  async function handlePromote(key: string) {
    setActionError(null);
    setBusyKey(key);
    try {
      await promoteIcon(key);
      reload();
    } catch (caught) {
      setActionError(caught);
    }
    setBusyKey(null);
  }

  const rows = data ? filterIcons(data, { q, status }) : [];

  return (
    <div data-testid="admin-icons" className="flex flex-col gap-3">
      <div className="flex items-center gap-2">
        <select
          data-testid="admin-icons-status"
          aria-label={t("admin.icons.status")}
          className={FIELD_CLASS}
          value={status}
          onChange={(event) => setStatus(event.target.value as IconStatusFilter)}
        >
          {STATUS_FILTERS.map((value) => (
            <option key={value} value={value}>{t(`admin.icons.status.${value}`)}</option>
          ))}
        </select>
        <input
          data-testid="admin-icons-search"
          type="search"
          value={q}
          onChange={(event) => setQ(event.target.value)}
          placeholder={t("admin.icons.search")}
          aria-label={t("admin.icons.search")}
          className={`${FIELD_CLASS} w-64`}
        />
      </div>
      {error ? <p data-testid="admin-icons-error" className="text-danger">{describeApiError(error, t)}</p> : null}
      {actionError ? <p data-testid="admin-icons-action-error" role="alert" className="text-danger">{describeApiError(actionError, t)}</p> : null}
      {isLoading ? <p className="text-ink-3">{t("common.loading")}</p> : null}
      {data && rows.length === 0 ? <p data-testid="admin-icons-empty" className="text-ink-3">{t("admin.icons.empty")}</p> : null}
      {rows.length > 0 ? (
        <ul data-testid="admin-icons-list" className="divide-y divide-line rounded-md border border-line bg-surface">
          {rows.map((icon) => (
            <li key={icon.key} data-testid={`admin-icon-${icon.key}`} className="flex items-center gap-3 px-4 py-2">
              <IconImage loader={loader} iconKey={icon.key} />
              <span className="font-mono text-sm">{icon.key}</span>
              <span className="min-w-0 flex-1 truncate text-sm">{`${icon.name_en} / ${icon.name_ko}`}</span>
              <span className="text-xs text-ink-3">{icon.created_by_name || icon.created_by}</span>
              <span className="rounded border border-line-2 px-1.5 text-xs text-ink-2">{t(`admin.icons.status.${icon.status}`)}</span>
              {icon.status === "provisional" ? (
                <>
                  <Button data-testid={`icon-promote-${icon.key}`} disabled={busyKey === icon.key} onClick={() => handlePromote(icon.key)}>
                    {t("admin.icons.promote")}
                  </Button>
                  <Button data-testid={`icon-merge-${icon.key}`} onClick={() => setMerging(icon)}>
                    {t("admin.icons.merge")}
                  </Button>
                </>
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
      {merging && data ? (
        <MergeModal
          icon={merging}
          targets={listMergeTargets(data, merging.key)}
          onClose={() => setMerging(null)}
          onMerged={() => {
            setMerging(null);
            reload();
          }}
        />
      ) : null}
    </div>
  );
}
