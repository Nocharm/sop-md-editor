// 모르는 아이콘 — 그림 · 쓰인 수 · 네 갈래(있는 아이콘에 잇기 · 새 임시 아이콘 · 보통 그림 · 빼기). 고르고 [적용]을 눌러야 서버에 간다(잇기는 별칭으로 남아 다음 문서부터 저절로).
"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { describeApiError } from "@/lib/api";
import type { UnknownIcon } from "@/lib/api-imports";
import { listIcons, type IconEntry } from "@/lib/api-media";
import { useLang, useT } from "@/lib/i18n";
import { buildIconChoice, ICON_ACTIONS, isSameIconChoice, MAX_ICON_KEY_LENGTH, readIconDraft, type IconAction, type IconDraft } from "@/lib/import-model";
import { useApiResource, type ApiResource } from "@/lib/use-api-resource";
import { useMediaLoader, useMediaUrl } from "@/lib/use-media-blobs";

const FIELD_CLASS = "h-8 w-full rounded-md border border-line-2 bg-surface px-2 text-sm";

interface IconChoicesProps {
  icons: readonly UnknownIcon[];
  onApply: (sha256: string, draft: IconDraft) => Promise<unknown>; // 거절이면 던진다 — 이 카드 밑에 까닭을 보인다
}

function IconPicture({ loader, url }: { loader: ReturnType<typeof useMediaLoader>; url: string }) {
  const t = useT();
  const src = useMediaUrl(loader, url);
  return src ? (
    // 서버가 준 작은 그림 — 인증 헤더로 받아 object URL로 둔 것이다
    // eslint-disable-next-line @next/next/no-img-element
    <img src={src} alt="" className="h-10 max-w-20 rounded-sm border border-line bg-surface object-contain p-0.5" />
  ) : (
    <span className="inline-flex h-10 w-14 items-center justify-center rounded-sm border border-dashed border-line-2 text-[10px] text-ink-3">{t("imports.icons.no-picture")}</span>
  );
}

interface CardProps {
  icon: UnknownIcon;
  index: number;
  loader: ReturnType<typeof useMediaLoader>;
  catalog: ApiResource<IconEntry[]>;
  onApply: IconChoicesProps["onApply"];
}

function IconCard({ icon, index, loader, catalog, onApply }: CardProps) {
  const t = useT();
  const [lang] = useLang();
  const [draft, setDraft] = useState<IconDraft>(() => readIconDraft(icon));
  const [error, setError] = useState<unknown>(null);
  const [isApplying, setIsApplying] = useState(false);
  const built = buildIconChoice(draft);
  const isSaved = icon.choice !== null && isSameIconChoice(built, icon.choice);
  const options = (catalog.data ?? []).filter((entry) => entry.status !== "merged");

  async function handleApply() {
    setError(null);
    setIsApplying(true);
    try {
      await onApply(icon.sha256, draft);
    } catch (caught) {
      setError(caught);
    } finally {
      setIsApplying(false);
    }
  }

  function setAction(action: IconAction) {
    setDraft((previous) => ({ ...previous, action }));
  }

  return (
    <li data-testid={`import-icon-${index}`} data-saved={isSaved ? "true" : "false"} className="flex flex-col gap-2 rounded-md border border-line p-2">
      <div className="flex items-center gap-3">
        <IconPicture loader={loader} url={icon.url} />
        <p data-testid={`import-icon-${index}-count`} className="text-xs text-ink-2">
          {t("imports.icons.used", { count: icon.count })}
        </p>
      </div>
      {icon.choice === null ? (
        <p className="text-xs text-ink-3">{t("imports.icons.default-note")}</p>
      ) : null}
      <fieldset className="flex flex-col gap-1 text-xs">
        {ICON_ACTIONS.map((action) => (
          <label key={action} className="flex items-center gap-1.5">
            <input
              type="radio"
              name={`import-icon-${index}`}
              data-testid={`import-icon-${index}-${action}`}
              checked={draft.action === action}
              onChange={() => setAction(action)}
            />
            {t(`imports.icons.action.${action}`)}
          </label>
        ))}
      </fieldset>
      {draft.action === "link" ? (
        <label className="flex flex-col gap-1 text-xs">
          {t("imports.icons.pick")}
          <select
            data-testid={`import-icon-${index}-pick`}
            className={FIELD_CLASS}
            value={draft.key}
            onChange={(event) => setDraft({ action: "link", key: event.target.value })}
          >
            <option value="">{t("imports.icons.pick")}</option>
            {options.map((entry) => (
              <option key={entry.key} value={entry.key}>
                {entry.key} · {lang === "ko" ? entry.name_ko || entry.name_en : entry.name_en || entry.name_ko}
              </option>
            ))}
          </select>
        </label>
      ) : null}
      {draft.action === "new" ? (
        <label className="flex flex-col gap-1 text-xs">
          {t("imports.icons.key")}
          <input
            data-testid={`import-icon-${index}-key`}
            className={FIELD_CLASS}
            value={draft.key}
            maxLength={MAX_ICON_KEY_LENGTH}
            onChange={(event) => setDraft({ action: "new", key: event.target.value })}
          />
        </label>
      ) : null}
      {catalog.error && draft.action === "link" ? (
        <p data-testid={`import-icon-${index}-list-error`} role="alert" className="text-xs text-danger">
          {t("imports.icons.list-error", { reason: describeApiError(catalog.error, t) })}
        </p>
      ) : null}
      {error ? (
        <p data-testid={`import-icon-${index}-error`} role="alert" className="text-xs text-danger">
          {describeApiError(error, t)}
        </p>
      ) : null}
      <div className="flex items-center gap-2">
        <Button size="sm" data-testid={`import-icon-${index}-apply`} disabled={built === null || isSaved || isApplying} onClick={handleApply}>
          {t("imports.icons.apply")}
        </Button>
        {isSaved ? (
          <span data-testid={`import-icon-${index}-saved`} className="text-xs text-ink-3">
            {t("imports.icons.applied")}
          </span>
        ) : null}
      </div>
    </li>
  );
}

export function IconChoices({ icons, onApply }: IconChoicesProps) {
  const t = useT();
  const loader = useMediaLoader();
  const catalog = useApiResource("icons", listIcons); // 카드마다 읽지 않고 한 번
  return (
    <section data-testid="import-icons" aria-labelledby="import-icons-title" className="flex flex-col gap-2">
      <h2 id="import-icons-title" className="text-sm font-semibold">
        {t("imports.icons.title", { count: icons.length })}
      </h2>
      <p className="text-xs text-ink-3">{t("imports.icons.help")}</p>
      <ul className="flex flex-col gap-2">
        {icons.map((icon, index) => (
          <IconCard key={icon.sha256} icon={icon} index={index} loader={loader} catalog={catalog} onApply={onApply} />
        ))}
      </ul>
    </section>
  );
}
