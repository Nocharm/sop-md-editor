// 짝 보기 표 — 영어 | 한국어 두 칸(내가 쓸 수 있는 언어가 있으면 단추 칸까지), 행마다 CSS 격자 한 줄(pair-table-row)이라 두 칸이 같은 높이를 나눈다. 머리는 화면 위에 붙어 있고 그 위 칸(toolbar)에 AI 줄이 선다 — 긴 문서를 굴리며 확인하는 동안에도 진행과 멈춤이 보이게.
// 글쇠: ↑ ↓ 행 옮기기 · Enter 그 행의 초안을 확인하고 다음 초안으로 · Escape 묻던 것 거두기. Tab은 고른 행과 그 단추에만 선다 — 1,700행의 단추를 하나씩 지나지 않게.
"use client";

import type { KeyboardEvent, ReactNode } from "react";

import type { PairRow } from "@/lib/api-pairs";
import { useT } from "@/lib/i18n";
import { LANG_ORDER } from "@/lib/lang-switch-model";
import { listRowDrafts, type PairRequest, type PairView } from "@/lib/pairs-model";

import { PAIR_GRID, PairTableRow } from "./pair-table-row";

interface PairTableProps {
  rows: readonly PairRow[];
  view: PairView; // rows의 AI 사정 — 같은 차례
  selected: string | null; // 고른 행의 블록 표지 — 다시 읽은 목록에 행이 늘거나 줄어도 그 행에 남는다
  arrival: string | null; // 주소의 ?block — 그 행이 그려질 때 그리로 간다
  toolbar: ReactNode;
  onRequest: (request: PairRequest) => void; // 늘 같은 함수로 — 바뀌면 모든 행이 다시 그려진다
}

export function PairTable({ rows, view, selected, arrival, toolbar, onRequest }: PairTableProps) {
  const t = useT();
  const { writable, works } = view;
  const tabStop = Math.max(0, rows.findIndex((row) => row.block_id === selected)); // 고른 행이 없거나 사라졌으면 첫 행

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const { key, target } = event;
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (key === "Enter" && event.repeat) {
      event.preventDefault(); // 누른 채 두면 읽지 않은 초안까지 줄줄이 확인된다 — 단추의 되풀이 누름도 여기서 막는다
      return;
    }
    const element = target instanceof Element ? target.closest<HTMLElement>("[data-row-id]") : null;
    const index = rows.findIndex((row) => row.block_id === element?.dataset.rowId);
    if (index === -1) return;
    if (key === "ArrowDown" || key === "ArrowUp") {
      const next = rows.at(key === "ArrowDown" ? index + 1 : Math.max(index - 1, 0));
      if (!next || next === rows[index]) return; // 끝 — 화면이 구른다
      event.preventDefault();
      onRequest({ type: "move", blockId: next.block_id });
    } else if (key === "Escape" && works[index].ask) {
      onRequest({ type: "answer", isYes: false });
    } else if (key === "Enter" && target === element && listRowDrafts(rows[index], writable).length > 0) {
      event.preventDefault();
      onRequest({ type: "confirm", blockId: rows[index].block_id, lang: null, isMovingOn: true });
    }
  }

  return (
    <div data-testid="pairs-table" className="rounded-md border border-line bg-surface">
      <div className="sticky top-0 z-10 rounded-t-md border-b border-line bg-surface">
        {toolbar}
        <div className={`${writable.length > 0 ? PAIR_GRID.work : PAIR_GRID.read} border-l-4 border-l-transparent text-sm font-medium`}>
          {LANG_ORDER.map((lang) => (
            <p key={lang} className="px-3 py-2">
              {t(`lang.${lang}`)}
            </p>
          ))}
        </div>
      </div>
      <div role="grid" aria-label={t("pairs.title")} onKeyDown={handleKeyDown}>
        {rows.map((row, index) => (
          <PairTableRow
            key={row.block_id}
            row={row}
            index={index}
            isSelected={row.block_id === selected}
            isTabStop={index === tabStop}
            isArrival={row.block_id === arrival}
            writable={writable}
            onRequest={onRequest}
            {...works[index]}
          />
        ))}
      </div>
    </div>
  );
}
