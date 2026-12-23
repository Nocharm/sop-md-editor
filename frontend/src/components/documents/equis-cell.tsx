// EQUIS가 아는 것(row.equis — 서버가 받아 둔 것)을 칩으로 — 목록의 칸(지금 쓰는 버전 · 올라가는 중인 버전)과 문서 화면 머리(누르면 EQUIS가 열린다). 버전 · 상태 글자는 EQUIS가 적은 그대로다.
"use client";

import { Icon, type IconName } from "@/components/ui/icons";
import { Tag, tagClass, type TagTone } from "@/components/ui/tag";
import type { EquisInfo } from "@/lib/api-documents";
import { formatDateTime } from "@/lib/documents-model";
import { useT } from "@/lib/i18n";

function pickUnknownKey(info: EquisInfo): string {
  if (info.state === "not_found") return "equis.not-registered";
  return info.state === "pending" ? "equis.pending" : "equis.unavailable";
}

function pickEquisTone(info: EquisInfo): TagTone {
  if (info.retired) return "bad";
  if (info.current) return "ok";
  return info.next ? "accent" : "off";
}

const TONE_ICONS: Partial<Record<TagTone, IconName>> = { ok: "check", accent: "clock", bad: "warning", off: "minus" };

/** 목록의 칸 — 지금 쓰는 버전과 올라가는 중인 버전. 시행일과 언제 읽은 것인지는 툴팁에 */
export function EquisCell({ info }: { info: EquisInfo | null | undefined }) {
  const t = useT();
  if (!info) return <span className="text-ink-4">-</span>;
  const checked = info.checked_at ? t("equis.checked-at", { at: formatDateTime(info.checked_at) }) : null;
  const describe = (first: string | null) => [first, checked].filter(Boolean).join(" · ") || undefined;
  const inUse = info.retired ?? info.current;
  return (
    <span className="flex flex-wrap items-center gap-1">
      {inUse ? (
        <Tag tone={info.retired ? "bad" : "ok"} icon={info.retired ? "warning" : "check"} title={describe(info.retired ? info.retired.on : info.current?.effective_on ? t("revision.effective", { date: info.current.effective_on }) : null)}>
          {inUse.version} {inUse.status}
        </Tag>
      ) : null}
      {info.next && !info.retired ? (
        <Tag tone="accent" icon="clock" title={describe(null)}>
          {info.next.version} {info.next.status}
        </Tag>
      ) : null}
      {inUse || info.next ? null : (
        <Tag tone="off" icon="minus" title={describe(null)}>
          {t(pickUnknownKey(info))}
        </Tag>
      )}
    </span>
  );
}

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
