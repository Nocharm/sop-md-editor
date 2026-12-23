// EQUIS가 아는 것(row.equis — 서버가 받아 둔 것) — 목록의 칸은 두 줄(지금 쓰는 버전과 상태, 그 아래 올라가는 중인 버전이나 시행일), 문서 화면 머리는 칩 하나. 버전 · 상태 글자는 EQUIS가 적은 그대로다.
"use client";

import { Icon, type IconName } from "@/components/ui/icons";
import { tagClass, type TagTone } from "@/components/ui/tag";
import type { EquisInfo } from "@/lib/api-documents";
import { formatDateTime } from "@/lib/documents-model";
import { useT } from "@/lib/i18n";

function pickUnknownKey(info: EquisInfo): string {
  if (info.state === "not_found") return "equis.not-registered";
  return info.state === "pending" ? "equis.pending" : "equis.unavailable";
}

function EquisLink({ url }: { url: string | null }) {
  const t = useT();
  if (!url) return null;
  return (
    // 목록에서는 줄 전체를 덮는 문서 고리보다 위에 — 이것만 EQUIS로 간다
    <a href={url} target="_blank" rel="noreferrer" aria-label={t("equis.open")} title={t("equis.open")} className="relative z-10 inline-flex size-5 items-center justify-center rounded-md text-ink-3 hover:bg-surface hover:text-ink">
      <Icon name="external" className="size-3.5" />
    </a>
  );
}

export function EquisCell({ info }: { info: EquisInfo | null | undefined }) {
  const t = useT();
  if (!info) return <span className="text-ink-4">-</span>;
  const shown = info.retired ?? info.current ?? info.next;
  if (!shown) return <span className="text-ink-3">{t(pickUnknownKey(info))}</span>;
  const below = info.retired
    ? info.retired.on
    : info.current && info.next
      ? `${info.next.version} ${info.next.status}`
      : info.current?.effective_on
        ? t("equis.effective", { date: info.current.effective_on })
        : null;
  return (
    <span className="flex flex-col" title={info.checked_at ? t("equis.checked-at", { at: formatDateTime(info.checked_at) }) : undefined}>
      <span className={`inline-flex items-center gap-1 font-medium whitespace-nowrap ${info.retired ? "text-danger" : ""}`}>
        {shown.version} {shown.status}
        <EquisLink url={info.url} />
      </span>
      {below ? <span className="text-xs whitespace-nowrap text-ink-3 tabular-nums">{below}</span> : null}
    </span>
  );
}

function pickEquisTone(info: EquisInfo): TagTone {
  if (info.retired) return "bad";
  if (info.current) return "ok";
  return info.next ? "accent" : "off";
}

const TONE_ICONS: Partial<Record<TagTone, IconName>> = { ok: "check", accent: "clock", bad: "warning" };

/** 문서 화면 머리의 칩 — "EQUIS 4.0 Effective". 누르면 EQUIS의 그 문서가 새 탭에 열린다 */
export function EquisBadge({ info }: { info: EquisInfo }) {
  const t = useT();
  const shown = info.retired ?? info.current ?? info.next;
  const tone = pickEquisTone(info);
  const icon = TONE_ICONS[tone];
  const checked = info.checked_at ? t("equis.checked-at", { at: formatDateTime(info.checked_at) }) : undefined;
  const text = (
    <>
      {icon ? <Icon name={icon} className="size-3" /> : null}
      EQUIS {shown ? `${shown.version} ${shown.status}` : t(pickUnknownKey(info))}
    </>
  );
  if (!info.url) return <span data-testid="document-equis" data-tone={tone} title={checked} className={tagClass(tone)}>{text}</span>;
  return (
    <a data-testid="document-equis" data-tone={tone} href={info.url} target="_blank" rel="noreferrer" title={[t("equis.open"), checked].filter(Boolean).join(" - ")} className={`${tagClass(tone)} hover:border-current`}>
      {text}
      <Icon name="external" className="size-3" />
    </a>
  );
}
