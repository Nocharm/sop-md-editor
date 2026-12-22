// 짝 보기 표 — 영어 | 한국어 두 칸, 행마다 CSS 격자 한 줄이라 두 칸이 같은 높이를 나눈다. 어긋난 행은 왼쪽 막대(막음 danger · 경고 warn, 막대 쪽 모서리 직각).
// 칸 두 번 누름은 그 자리를 편집 화면으로 연다(부르는 쪽이 줄을 안다). 검사 · 줄은 서버가 보낸 값을 그린다.
import { PreviewHtml } from "@/components/preview-html";
import type { DocLang } from "@/lib/api-documents";
import type { PairRow } from "@/lib/api-pairs";
import { describeCheck } from "@/lib/check-model";
import { useT } from "@/lib/i18n";

const COLUMNS: readonly DocLang[] = ["en", "ko"]; // U13 — 영어 먼저

interface PairTableProps {
  rows: readonly PairRow[];
  selected: number | null;
  onSelect: (index: number) => void;
  onOpen: (index: number, lang: DocLang) => void; // 칸을 두 번 누름 — 빠진 칸이면 서버가 알린 넣을 자리
}

function pickBand(row: PairRow): string {
  if (row.issues.length === 0) return "border-l-transparent";
  return row.issues.some((issue) => issue.severity === "block") ? "border-l-danger" : "border-l-warn";
}

export function PairTable({ rows, selected, onSelect, onOpen }: PairTableProps) {
  const t = useT();
  return (
    <div data-testid="pairs-table" className="rounded-md border border-line bg-surface">
      <div className="sticky top-0 z-10 grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)] border-b border-line border-l-4 border-l-transparent bg-surface text-sm font-medium">
        {COLUMNS.map((lang) => (
          <p key={lang} className="px-3 py-2">
            {t(`lang.${lang}`)}
          </p>
        ))}
      </div>
      {rows.map((row, index) => {
        const isSelected = selected === index;
        return (
          <div
            key={`${row.block_id}-${index}`}
            data-testid={`pairs-row-${index}`}
            data-selected={isSelected ? "true" : "false"}
            data-has-issues={row.issues.length > 0 ? "true" : "false"}
            onClick={() => onSelect(index)}
            className={`border-b border-l-4 border-b-line last:border-b-0 ${pickBand(row)} ${isSelected ? "bg-accent-soft" : ""}`}
          >
            {row.block_id === "front-matter" ? <p className="px-3 pt-1 text-xs text-ink-3">{t("pairs.front-matter")}</p> : null}
            <div className="grid grid-cols-[minmax(0,1fr)_minmax(0,1fr)] divide-x divide-line">
              {COLUMNS.map((lang) => {
                const side = row[lang];
                return side ? (
                  <div key={lang} data-testid={`pairs-cell-${index}-${lang}`} title={t("pairs.open-hint")} onDoubleClick={() => onOpen(index, lang)} className="min-w-0 px-3 py-2">
                    <PreviewHtml html={side.html} />
                  </div>
                ) : (
                  <div key={lang} data-testid={`pairs-missing-${index}-${lang}`} title={t("pairs.open-hint")} onDoubleClick={() => onOpen(index, lang)} className="min-w-0 bg-sunken px-3 py-2 text-sm text-ink-3">
                    {t("pairs.missing")}
                  </div>
                );
              })}
            </div>
            {isSelected && row.issues.length > 0 ? (
              <ul data-testid={`pairs-issues-${index}`} className="flex flex-col gap-1 border-t border-line px-3 py-2 text-sm">
                {row.issues.map((issue, position) => (
                  <li key={position} className={issue.severity === "block" ? "text-danger" : "text-ink-2"}>
                    <span className="mr-2 text-xs text-ink-3">{t(`lang.${issue.lang}`)}</span>
                    {describeCheck(issue, t)}
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        );
      })}
    </div>
  );
}
