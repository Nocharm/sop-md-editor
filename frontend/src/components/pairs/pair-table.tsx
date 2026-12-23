// 나란히 보기 표 — 영어 | 한국어 두 칸, 행마다 CSS 격자 한 줄(pair-table-row)이라 두 칸이 같은 높이를 나눈다. 언어 이름은 화면 위에 붙어 있고, 대시보드가 굴러 사라지면 그 위에 얇은 줄(bar)이 함께 붙는다 — 긴 문서를 굴리며 확인하는 동안에도 진행과 멈춤이 보이게.
// 글쇠: ↑ ↓ 행 옮기기 · Enter 그 행의 초안을 확인하고 다음 초안으로 · Escape 묻던 것 거두기. Tab은 고른 행과 그 단추에만 선다 — 1,700행의 단추를 하나씩 지나지 않게.
// 확인하면 포커스가 다음 초안으로 간다 — 잇달아 치거나 누른 채 둔 Enter, 굴려 지나가 보이지 않는 행의 Enter는 읽지 않은 초안을 확인하므로 듣지 않는다.
"use client";

import { useRef, type KeyboardEvent, type ReactNode } from "react";

import type { DocLang } from "@/lib/api-documents";
import type { PairRow } from "@/lib/api-pairs";
import { useT } from "@/lib/i18n";
import { LANG_ORDER } from "@/lib/lang-switch-model";
import { CONFIRM_HOLD_MS, listRowDrafts, type PairRequest, type PairView } from "@/lib/pairs-model";
import { isRowSeen, scrollToRow } from "@/lib/row-view";

import { PAIR_GRID, PairTableRow } from "./pair-table-row";

/** Enter가 확인할 것 — 행에서 쳤으면 그 행의 초안 모두(null), 확인 단추에서 쳤으면 그 언어, 다른 단추 · 고리면 없음(undefined) */
function readEnterLang(target: EventTarget, rowElement: HTMLElement): DocLang | null | undefined {
  if (target === rowElement) return null;
  return target instanceof HTMLElement ? LANG_ORDER.find((lang) => lang === target.dataset.confirm) : undefined;
}

interface PairTableProps {
  rows: readonly PairRow[];
  view: PairView; // rows의 AI 사정 — 같은 차례
  selected: string | null; // 고른 행의 블록 표지 — 다시 읽은 목록에 행이 늘거나 줄어도 그 행에 남는다
  arrival: string | null; // 주소의 ?block — 그 행이 그려질 때 그리로 간다
  hasCheck: boolean; // 번역 점검이 있는 판 — 표시 없는 짝이 맞다는 뜻이 아님을 표의 머리에 늘 적는다(D81)
  bar: ReactNode; // 붙어 따라올 얇은 줄 — 대시보드가 보이면 null
  onRequest: (request: PairRequest) => void; // 늘 같은 함수로 — 바뀌면 모든 행이 다시 그려진다
}

export function PairTable({ rows, view, selected, arrival, hasCheck, bar, onRequest }: PairTableProps) {
  const t = useT();
  const { writable, works } = view;
  const tabStop = Math.max(0, rows.findIndex((row) => row.block_id === selected)); // 고른 행이 없거나 사라졌으면 첫 행
  // 표 안의 새 곳으로 포커스가 온 때 — 누가 옮겼든, 화살표로 옮긴 것만 사람이 고른 행이라 치지 않는다. 사건의 때(timeStamp)로 잰다: 그리느라 늦게 처리된 Enter도 친 때는 포커스가 오기 전이다
  const arrivedAt = useRef(-Infinity);

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const { key, target } = event;
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (key === "Enter" && event.repeat) {
      event.preventDefault(); // 누른 채 두면 읽지 않은 초안까지 줄줄이 확인된다 — 단추의 되풀이 누름도 여기서 막는다
      return;
    }
    const element = target instanceof Element ? target.closest<HTMLElement>("[data-row-id]") : null;
    const index = rows.findIndex((row) => row.block_id === element?.dataset.rowId);
    if (!element || index === -1) return;
    if (key === "ArrowDown" || key === "ArrowUp") {
      const next = rows.at(key === "ArrowDown" ? index + 1 : Math.max(index - 1, 0));
      if (!next || next === rows[index]) return; // 끝 — 화면이 구른다
      event.preventDefault();
      onRequest({ type: "move", blockId: next.block_id });
      arrivedAt.current = -Infinity;
    } else if (key === "Escape" && works[index].ask) {
      onRequest({ type: "answer", isYes: false });
    } else if (key === "Enter" && listRowDrafts(rows[index], writable).length > 0) {
      const lang = readEnterLang(target, element);
      if (lang === undefined) return;
      event.preventDefault();
      if (event.timeStamp - arrivedAt.current < CONFIRM_HOLD_MS) return;
      if (isRowSeen(element)) {
        onRequest({ type: "confirm", blockId: rows[index].block_id, lang, isMovingOn: true, pressedAt: event.timeStamp });
        return;
      }
      scrollToRow(element, "nearest"); // 포커스를 둔 채 굴려 지나간 행 — 보이게만 하고, 읽은 뒤에 친 Enter가 확인한다
      arrivedAt.current = event.timeStamp;
    }
  }

  return (
    <div data-testid="pairs-table" className="rounded-md border border-line bg-surface">
      {/* 얇은 줄은 자리를 차지하지 않는다(높이 0) — 나타날 때 아래 글이 밀리면 굴린 자리가 흔들려 다시 사라지고, 되풀이된다 */}
      <div className="sticky top-0 z-20 h-0">{bar ? <div className="absolute inset-x-0 top-0">{bar}</div> : null}</div>
      <div data-pairs-head className={`sticky z-10 rounded-t-md border-b border-line bg-sunken ${bar ? "top-11" : "top-0"}`}>
        <div className={`${PAIR_GRID} border-l-4 border-l-transparent text-sm font-medium`}>
          {LANG_ORDER.map((lang, column) => (
            <p key={lang} className="flex items-baseline justify-between gap-3 px-3 py-2">
              {t(`lang.${lang}`)}
              {hasCheck && column === LANG_ORDER.length - 1 ? (
                <span data-testid="pairs-ai-check-note" className="text-xs font-normal text-ink-3">
                  {t("pairs.ai.check-note")}
                </span>
              ) : null}
            </p>
          ))}
        </div>
      </div>
      <div
        role="grid"
        aria-label={t("pairs.title")}
        onFocus={(event) => {
          arrivedAt.current = event.timeStamp;
        }}
        onKeyDown={handleKeyDown}
      >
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
