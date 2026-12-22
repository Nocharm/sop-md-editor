// 넣기 막대 — 자주 쓰는 것(제목(1–6) · 번호 목록 · 점 목록 · Why · 표 · 아이콘)은 밖에, 나머지(참고 · 주의 · 흐름도 · 그림 · 가로줄)는 "+ Insert" 메뉴 안에(설계 개편 6.6), 그리고 붙여넣기 · 넣기 알림 한 줄.
// 같은 항목을 원문 줄 첫머리 / 메뉴로도 고른다(cm-slash-menu). 그림은 작성자에게만 — 올리기는 서버가 다시 본다.
"use client";

import type { ChangeEvent } from "react";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { Menu } from "@/components/ui/menu";
import { describeApiError } from "@/lib/api";
import type { PasteNote } from "@/lib/cm-paste";
import { useT } from "@/lib/i18n";
import { describeInsertItem, INSERT_ITEMS, type InsertItem, type InsertKind } from "@/lib/insert-model";

const HEADING_ITEMS = INSERT_ITEMS.filter((item) => item.kind === "heading");
const OUTSIDE_KINDS: ReadonlySet<InsertKind> = new Set(["numbered", "bullet", "why", "table", "icon"]); // 제목 select와 함께 밖에 — 나머지는 메뉴 안

interface InsertToolbarProps {
  disabled: boolean;
  canInsertImages: boolean;
  note: PasteNote | null;
  onInsert: (item: InsertItem) => void;
}

export function InsertToolbar({ disabled, canInsertImages, note, onInsert }: InsertToolbarProps) {
  const t = useT();
  const items = INSERT_ITEMS.filter((item) => item.kind !== "heading" && (canInsertImages || item.kind !== "image"));
  const outside = items.filter((item) => OUTSIDE_KINDS.has(item.kind));
  const folded = items.filter((item) => !OUTSIDE_KINDS.has(item.kind));

  function handleHeading(event: ChangeEvent<HTMLSelectElement>) {
    const item = HEADING_ITEMS.find((heading) => String(heading.level) === event.target.value);
    if (item) onInsert(item);
  }

  return (
    <div className="flex flex-wrap items-center gap-1">
      <div role="group" aria-label={t("insert.toolbar")} data-testid="insert-toolbar" className="flex flex-wrap items-center gap-1">
        {/* 고른 뒤 늘 처음 값으로 — 같은 단계를 잇달아 넣을 수 있게 */}
        <select
          data-testid="insert-heading"
          value=""
          disabled={disabled}
          onChange={handleHeading}
          aria-label={t("insert.heading")}
          className="h-8 rounded-md border border-line-2 bg-surface px-2 text-sm disabled:opacity-50"
        >
          <option value="" disabled>
            {t("insert.heading")}
          </option>
          {HEADING_ITEMS.map((item) => (
            <option key={item.id} value={String(item.level)}>
              {describeInsertItem(item, t)}
            </option>
          ))}
        </select>
        {outside.map((item) => (
          <Button key={item.id} data-testid={`insert-${item.kind}`} disabled={disabled} onClick={() => onInsert(item)}>
            {describeInsertItem(item, t)}
          </Button>
        ))}
        <Menu
          testId="insert-more-menu"
          label={t("insert.more")}
          trigger={(props) => (
            <Button {...props} data-testid="insert-more" disabled={disabled} className="gap-1">
              <Icon name="plus" />
              {t("insert.toolbar")}
              <Icon name="chevron-down" />
            </Button>
          )}
        >
          {(close) =>
            folded.map((item) => (
              <button
                key={item.id}
                type="button"
                data-testid={`insert-${item.kind}`}
                onClick={() => {
                  close();
                  onInsert(item);
                }}
                className="flex w-full items-center rounded-md px-3 py-1.5 text-left text-sm hover:bg-hover"
              >
                {describeInsertItem(item, t)}
              </button>
            ))
          }
        </Menu>
      </div>
      {note ? <InsertNote note={note} /> : null}
    </div>
  );
}

interface InsertNoteProps {
  note: PasteNote;
}

function InsertNote({ note }: InsertNoteProps) {
  const t = useT();
  if (note.kind === "dropped-images") {
    return (
      <span data-testid="paste-dropped-images" role="status" className="text-xs text-warn">
        {t("paste.dropped-images", { count: note.count })}
      </span>
    );
  }
  if (note.kind === "upload-failed") {
    return (
      <span data-testid="paste-upload-failed" role="status" className="text-xs text-danger">
        {t("paste.upload-failed", { reason: describeApiError(note.error, t) })}
      </span>
    );
  }
  const [testId, key, tone] =
    note.kind === "uploading"
      ? ["paste-uploading", "paste.uploading", "text-ink-3"]
      : note.kind === "convert-failed"
        ? ["paste-convert-failed", "paste.convert-failed", "text-warn"]
        : ["insert-readonly", "insert.readonly", "text-warn"];
  return (
    <span data-testid={testId} role="status" className={`text-xs ${tone}`}>
      {t(key)}
    </span>
  );
}
