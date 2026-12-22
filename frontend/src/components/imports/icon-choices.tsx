// 모르는 아이콘 — 그림 · 쓰인 수 · 네 갈래(있는 아이콘에 잇기 · 새 임시 아이콘 · 보통 그림 · 빼기). 고름은 화면 부품이 들고(탭에도 남는다) [적용]이나 만들기가 서버에 보낸다.
// 전에 누가 이은 아이콘(from_alias)은 미리 골라진 채 모르는 아이콘 아래에 따로 보인다 — 그림과 고른 아이콘을 나란히 두고 맞는지 보게 한다(만들기를 막지 않는다).
"use client";

import { Button } from "@/components/ui/button";
import { describeApiError } from "@/lib/api";
import type { UnknownIcon } from "@/lib/api-imports";
import { listIcons, type IconEntry } from "@/lib/api-media";
import { buildIconImagePath } from "@/lib/api-preview";
import { useLang, useT } from "@/lib/i18n";
import { buildIconChoice, ICON_ACTIONS, MAX_ICON_KEY_LENGTH, readIconDraft, type IconAction, type IconDraft } from "@/lib/import-model";
import { useApiResource, type ApiResource } from "@/lib/use-api-resource";
import { useMediaLoader, useMediaReload, useMediaUrl } from "@/lib/use-media-blobs";

const FIELD_CLASS = "h-8 w-full rounded-md border border-line-2 bg-surface px-2 text-sm";

type Loader = ReturnType<typeof useMediaLoader>;

interface IconChoicesProps {
  icons: readonly UnknownIcon[];
  drafts: Readonly<Record<string, IconDraft>>; // 아직 적용하지 않은 고름
  errors: Readonly<Record<string, unknown>>; // 적용이 거절된 까닭 — 그 카드 밑에
  onDraft: (sha256: string, draft: IconDraft) => void;
  onApply: (sha256: string) => void;
  reloadPaths: readonly string[]; // 지금 바꾸는 그림의 주소 — 바뀐 그림의 작은 그림만 다시 받는다
}

function IconPicture({ loader, url }: { loader: Loader; url: string }) {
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
  loader: Loader;
  catalog: ApiResource<IconEntry[]>;
  draft: IconDraft | undefined;
  error: unknown;
  onDraft: IconChoicesProps["onDraft"];
  onApply: IconChoicesProps["onApply"];
}

function IconCard({ icon, index, loader, catalog, draft: pendingDraft, error, onDraft, onApply }: CardProps) {
  const t = useT();
  const [lang] = useLang();
  const draft = pendingDraft ?? readIconDraft(icon);
  const built = buildIconChoice(draft);
  const isSaved = pendingDraft === undefined && icon.choice !== null && !icon.from_alias;
  const options = (catalog.data ?? []).filter((entry) => entry.status !== "merged");
  const linkedKey = icon.from_alias && icon.choice !== null && "key" in icon.choice ? icon.choice.key : null;

  function setAction(action: IconAction) {
    onDraft(icon.sha256, { ...draft, action });
  }

  return (
    <li data-testid={`import-icon-${index}`} data-saved={isSaved ? "true" : "false"} data-from-alias={icon.from_alias ? "true" : "false"} className="flex flex-col gap-2 rounded-md border border-line p-2">
      <div className="flex items-center gap-3">
        <IconPicture loader={loader} url={icon.url} />
        {linkedKey ? (
          <>
            <span aria-hidden="true" className="text-ink-3">→</span>
            <IconPicture loader={loader} url={buildIconImagePath(linkedKey)} />
            <span data-testid={`import-icon-${index}-linked-key`} className="text-xs text-ink-2 [overflow-wrap:anywhere]">{linkedKey}</span>
          </>
        ) : null}
        <p data-testid={`import-icon-${index}-count`} className="ml-auto text-xs text-ink-2">
          {t("imports.icons.used", { count: icon.count })}
        </p>
      </div>
      {icon.from_alias ? (
        <p data-testid={`import-icon-${index}-alias-note`} className="text-xs text-warn">
          {t("imports.icons.from-alias")}
        </p>
      ) : null}
      {icon.choice === null && pendingDraft === undefined ? <p className="text-xs text-ink-3">{t("imports.icons.default-note")}</p> : null}
      <fieldset className="flex flex-col gap-1 text-xs">
        {ICON_ACTIONS.map((action) => (
          <label key={action} className="flex items-center gap-1.5">
            <input type="radio" name={`import-icon-${index}`} data-testid={`import-icon-${index}-${action}`} checked={draft.action === action} onChange={() => setAction(action)} />
            {t(`imports.icons.action.${action}`)}
          </label>
        ))}
      </fieldset>
      {draft.action === "link" ? (
        <label className="flex flex-col gap-1 text-xs">
          {t("imports.icons.pick")}
          <select data-testid={`import-icon-${index}-pick`} className={FIELD_CLASS} value={draft.key} onChange={(event) => onDraft(icon.sha256, { action: "link", key: event.target.value })}>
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
          <input data-testid={`import-icon-${index}-key`} className={FIELD_CLASS} value={draft.key} maxLength={MAX_ICON_KEY_LENGTH} onChange={(event) => onDraft(icon.sha256, { action: "new", key: event.target.value })} />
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
        <Button size="sm" data-testid={`import-icon-${index}-apply`} disabled={built === null || pendingDraft === undefined} onClick={() => onApply(icon.sha256)}>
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

export function IconChoices({ icons, drafts, errors, onDraft, onApply, reloadPaths }: IconChoicesProps) {
  const t = useT();
  const loader = useMediaLoader();
  useMediaReload(loader, reloadPaths);
  const catalog = useApiResource("icons", listIcons); // 카드마다 읽지 않고 한 번
  const rows = icons.map((icon, index) => ({ icon, index }));
  const unknown = rows.filter(({ icon }) => !icon.from_alias);
  const linked = rows.filter(({ icon }) => icon.from_alias);
  function renderCards(list: typeof rows) {
    return (
      <ul className="flex flex-col gap-2">
        {list.map(({ icon, index }) => (
          <IconCard key={icon.sha256} icon={icon} index={index} loader={loader} catalog={catalog} draft={drafts[icon.sha256]} error={errors[icon.sha256]} onDraft={onDraft} onApply={onApply} />
        ))}
      </ul>
    );
  }
  return (
    <>
      {unknown.length > 0 ? (
        <section data-testid="import-icons" aria-labelledby="import-icons-title" className="flex flex-col gap-2">
          <h2 id="import-icons-title" className="text-sm font-semibold">
            {t("imports.icons.title", { count: unknown.length })}
          </h2>
          <p className="text-xs text-ink-3">{t("imports.icons.help")}</p>
          {renderCards(unknown)}
        </section>
      ) : null}
      {linked.length > 0 ? (
        <section data-testid="import-icons-linked" aria-labelledby="import-icons-linked-title" className="flex flex-col gap-2">
          <h2 id="import-icons-linked-title" className="text-sm font-semibold">
            {t("imports.icons.linked-title", { count: linked.length })}
          </h2>
          {renderCards(linked)}
        </section>
      ) : null}
    </>
  );
}
