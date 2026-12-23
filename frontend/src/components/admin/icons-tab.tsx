// 관리 · 아이콘 — 사전을 촘촘한 타일로(정하기를 기다리는 임시부터). 머리에서 찾고 상태로 거른다. 정식 등록과 병합은 임시 타일에서 한다.
"use client";

import { useState } from "react";

import { Icon } from "@/components/ui/icons";
import { Segmented } from "@/components/ui/segmented";
import { countIcons, filterIcons, listMergeTargets, orderIcons, type IconStatusFilter } from "@/lib/admin-model";
import { describeApiError } from "@/lib/api";
import { listIconUses, promoteIcon } from "@/lib/api-admin";
import { listIcons, type IconEntry } from "@/lib/api-media";
import { useT } from "@/lib/i18n";
import { useKeptResource } from "@/lib/use-kept-resource";
import { useMediaLoader } from "@/lib/use-media-blobs";

import { AreaHeader } from "./area-header";
import { IconEntryTile } from "./icon-entry";
import { IconMergeModal } from "./icon-merge-modal";

const STATUS_FILTERS = ["all", "provisional", "official", "merged"] as const satisfies readonly IconStatusFilter[];

export function IconsTab() {
  const t = useT();
  const loader = useMediaLoader();
  const { data, error, isLoading, reload } = useKeptResource("admin-icons", listIcons);
  const uses = useKeptResource("admin-icon-uses", listIconUses); // 원문을 모두 훑어 늦게 온다 — 목록은 기다리지 않고, 못 읽으면 문서 수만 빠진다
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<IconStatusFilter>("all");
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

  const found = filterIcons(data ?? [], { q, status: "all" });
  const counts = countIcons(found); // 찾기를 지난 것으로 센다 — 누르면 보일 수와 같게
  const shown = orderIcons(filterIcons(found, { q: "", status }));
  const shownError = actionError ?? error;

  return (
    <div data-testid="admin-icons" className="flex flex-col gap-4">
      <AreaHeader
        area="icons"
        actions={
          <>
            <span className="relative inline-flex">
              <Icon name="search" className="pointer-events-none absolute top-1/2 left-2.5 -translate-y-1/2 text-ink-3" />
              <input
                data-testid="admin-icons-search"
                type="search"
                value={q}
                onChange={(event) => setQ(event.target.value)}
                placeholder={t("admin.icons.search")}
                aria-label={t("admin.icons.search")}
                className="h-8.5 w-60 rounded-md border border-line-2 bg-surface pr-2 pl-8.5 text-sm"
              />
            </span>
            <Segmented
              label={t("admin.icons.status")}
              value={status}
              onChange={setStatus}
              items={STATUS_FILTERS.filter((each) => each !== "merged" || counts.merged > 0 || status === "merged").map((each) => ({ value: each, label: t(`admin.icons.status.${each}`), count: counts[each], testId: `admin-icons-status-${each}` }))}
            />
          </>
        }
      />
      {shownError ? (
        <p data-testid="admin-icons-error" role="alert" className="text-danger">
          {describeApiError(shownError, t)}
        </p>
      ) : null}
      {isLoading ? <p className="text-ink-3">{t("common.loading")}</p> : null}
      {data && shown.length === 0 ? <p data-testid="admin-icons-empty" className="rounded-md border border-line px-4 py-10 text-center text-ink-2">{t("admin.icons.empty")}</p> : null}
      {shown.length > 0 ? (
        <ul data-testid="admin-icons-list" className="grid grid-cols-[repeat(auto-fill,minmax(12.25rem,1fr))] gap-2">
          {shown.map((icon) => (
            <IconEntryTile
              key={icon.key}
              icon={icon}
              uses={uses.data ? (uses.data[icon.key] ?? 0) : null}
              loader={loader}
              isBusy={busyKey === icon.key}
              onPromote={() => void handlePromote(icon.key)}
              onMerge={() => setMerging(icon)}
            />
          ))}
        </ul>
      ) : null}
      {merging && data ? (
        <IconMergeModal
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
