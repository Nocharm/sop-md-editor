// 짝 보기의 순수 계산 — 어긋난 행(서버가 검사를 붙인 행)을 세고 이전 · 다음으로 오간다. 판정은 서버(app/pairs)가 했고 여기는 행 색인만 고른다.
import type { PairRow } from "./api-pairs";

/** 검사가 붙은 행의 색인(위에서 아래) */
export function listMismatchRows(rows: readonly PairRow[]): number[] {
  const indexes: number[] = [];
  rows.forEach((row, index) => {
    if (row.issues.length > 0) indexes.push(index);
  });
  return indexes;
}

/** 지금 행(없으면 null)에서 방향대로 다음 어긋난 행의 색인. 끝에서 처음으로 돌지 않고 더 없으면 null */
export function stepMismatch(rows: readonly PairRow[], current: number | null, direction: 1 | -1): number | null {
  const indexes = listMismatchRows(rows);
  if (direction === 1) return indexes.find((index) => current === null || index > current) ?? null;
  const before = indexes.filter((index) => current === null || index < current);
  return before.length > 0 ? before[before.length - 1] : null;
}
