// 아이콘 사전의 타일 하나 — 그림 왼쪽, 이름과 키 두 줄. 정식이 보통이라 칩은 임시에만 있다.
// 올리거나 포커스가 오면 누가 올렸고 몇 문서가 쓰는지 이름표로 뜨고, 임시면 키 자리에 정하는 단추가 선다 — 타일 안에서만 바뀌어 옆 타일이 밀리거나 가려지지 않는다.
"use client";

import { useRef } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { Tag } from "@/components/ui/tag";
import type { IconEntry } from "@/lib/api-media";
import { useLang, useT } from "@/lib/i18n";
import type { MediaLoader } from "@/lib/use-media-blobs";

import { IconImage } from "./icon-image";

const LOOK_CLASS: Record<IconEntry["status"], string> = {
  provisional: "border-dashed border-warn bg-status-draft-bg/50",
  official: "border-line bg-surface group-hover:border-ink-4",
  merged: "border-line bg-sunken",
};

interface IconEntryTileProps {
  icon: IconEntry;
  uses: number | null; // 쓰는 문서 수 — 아직 모르면 null
  loader: MediaLoader;
  isBusy: boolean;
  onPromote: () => void;
  onMerge: () => void;
}

export function IconEntryTile({ icon, uses, loader, isBusy, onPromote, onMerge }: IconEntryTileProps) {
  const t = useT();
  const [lang] = useLang();
  const tile = useRef<HTMLDivElement>(null); // 정식이 되면 누른 단추가 사라진다 — 글쇠로 온 사람의 포커스가 남을 자리
  const isProvisional = icon.status === "provisional";
  const [name, otherName] = lang === "ko" ? [icon.name_ko, icon.name_en] : [icon.name_en, icon.name_ko];
  const status = icon.merged_into === null ? t(`admin.icons.status.${icon.status}`) : t("admin.icons.merged-into", { key: icon.merged_into });
  const used = uses === null ? null : uses === 0 ? t("admin.icons.unused") : t("admin.icons.used", { n: uses });
  const details = [otherName, t("admin.icons.by", { name: icon.created_by_name || icon.created_by }), used].filter(Boolean).join(" · ");

  function handlePromote() {
    tile.current?.focus();
    onPromote();
  }

  return (
    <li data-testid={`admin-icon-${icon.key}`} data-status={icon.status} className="group relative">
      <div ref={tile} role="group" tabIndex={0} aria-label={[name, icon.key, status, details].join(" · ")} data-tip={details} data-tip-side="below" className={`flex h-16 items-center gap-2.5 rounded-md border px-3 ${LOOK_CLASS[icon.status]}`}>
        <IconImage loader={loader} iconKey={icon.key} size={28} />
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm leading-5 font-medium">{name}</span>
          <span className={`mt-0.5 flex h-5.5 min-w-0 items-center gap-1.5 ${isProvisional ? "group-focus-within:opacity-0 group-hover:opacity-0" : ""}`}>
            {isProvisional ? <Tag tone="warn">{t("admin.icons.status.provisional")}</Tag> : null}
            <span className="truncate font-mono text-[11.5px] text-ink-3">{icon.key}</span>
            {icon.merged_into === null ? null : (
              <>
                <Icon name="arrow-right" className="size-3 text-ink-3" />
                <span className="truncate font-mono text-[11.5px] text-ink-2">{icon.merged_into}</span>
              </>
            )}
          </span>
        </span>
      </div>
      {isProvisional ? (
        // 숨은 동안에도 글쇠로 닿는다(닿으면 보인다) — 그래야 병합 창을 닫을 때 브라우저가 포커스를 이 단추로 돌려준다
        <span className="pointer-events-none absolute right-1.5 bottom-1 flex gap-1 opacity-0 group-focus-within:pointer-events-auto group-focus-within:opacity-100 group-hover:pointer-events-auto group-hover:opacity-100">
          <Button size="sm" variant="primary" data-testid={`icon-promote-${icon.key}`} disabled={isBusy} onClick={handlePromote}>
            {t("admin.icons.promote")}
          </Button>
          <Button size="sm" data-testid={`icon-merge-${icon.key}`} onClick={onMerge}>
            {t("admin.icons.merge")}
          </Button>
        </span>
      ) : null}
    </li>
  );
}
