// EQUIS 현행본 칸 — 서버가 받아 둔 것(row.equis)을 두 줄로: 지금 쓰는 버전과 상태, 그 아래 올라가는 중인 버전이나 시행일. 버전 · 상태 글자는 EQUIS가 적은 그대로다.
import { Icon } from "@/components/ui/icons";
import type { EquisInfo } from "@/lib/api-documents";
import { formatDateTime } from "@/lib/documents-model";
import { useT } from "@/lib/i18n";

export function EquisCell({ info }: { info: EquisInfo | null | undefined }) {
  const t = useT();
  if (!info) return <span className="text-ink-4">-</span>;
  const shown = info.retired ?? info.current ?? info.next;
  if (!shown) {
    const key = info.state === "not_found" ? "equis.not-registered" : info.state === "pending" ? "equis.pending" : "equis.unavailable";
    return <span className="text-ink-3">{t(key)}</span>;
  }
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
        {info.url ? (
          // 줄 전체를 덮는 문서 고리보다 위에 — 이것만 EQUIS로 간다
          <a href={info.url} target="_blank" rel="noreferrer" aria-label={t("equis.open")} title={t("equis.open")} className="relative z-10 inline-flex size-5 items-center justify-center rounded-md text-ink-3 hover:bg-surface hover:text-ink">
            <Icon name="external" className="size-3.5" />
          </a>
        ) : null}
      </span>
      {below ? <span className="text-xs whitespace-nowrap text-ink-3 tabular-nums">{below}</span> : null}
    </span>
  );
}
