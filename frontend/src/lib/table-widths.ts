// 표의 열 폭을 화면에서 보이고 옮기는 셈(순수, 설계 S28) — 폭을 정하고 줄표로 적는 것은 서버다(docs/architecture/table-api.md). 여기서는 받은 %를 말로 적고, 끈 만큼 이웃한 두 열 사이에서 옮긴다.
import type { TableWidths } from "./api-preview";
import type { Translate } from "./i18n-messages";

export interface WidthsLabel {
  label: string; // "20 · 45 · 35%" · "자동"
  hint: string; // 올려 두면 보이는 말
  isAuto: boolean;
}

function formatShares(shares: readonly number[]): string {
  return `${shares.join(" · ")}%`;
}

/** 편집 칸의 구분 줄 끝에 붙는 꼬리표 — 자동이면 지금 폭은 올려 둘 때만 */
export function describeWidths({ shares, is_auto: isAuto }: TableWidths, t: Translate): WidthsLabel {
  const hint = t("table-widths.hint");
  return isAuto ? { label: t("table-widths.auto"), hint: `${formatShares(shares)}\n${hint}`, isAuto } : { label: formatShares(shares), hint, isAuto };
}
