// 넣기 막대 — 테두리 없는 한 줄: 제목(1–6) | 번호 · 글머리 목록(아이콘만) | Why · 표 · 아이콘 · 흐름도 · 링크 | 나머지(그림 · 참고 · 주의 · 가로줄)는 "+ 삽입" 메뉴(설계 개편 6.6 · S11 · S33). 붙여넣기 · 넣기 알림 한 줄은 따로(InsertNote).
// 같은 항목을 원문 줄 첫머리 / 메뉴로도 고른다(cm-slash-menu). 그림은 작성자에게만 — 올리기는 서버가 다시 본다.
"use client";

import { Button } from "@/components/ui/button";
import { IconButton } from "@/components/ui/icon-button";
import { Icon } from "@/components/ui/icons";
import { Menu } from "@/components/ui/menu";
import { Select } from "@/components/ui/select";
import { describeApiError } from "@/lib/api";
import type { PasteNote } from "@/lib/cm-paste";
import { useT } from "@/lib/i18n";
import { describeInsertItem, INSERT_ITEMS, type InsertItem, type InsertKind } from "@/lib/insert-model";

const HEADING_ITEMS = INSERT_ITEMS.filter((item) => item.kind === "heading");
const HEADING_SAMPLES = ["1", "1.1", "1.1.1", "1.1.1.1", "1.1.1.1.1", "1.1.1.1.1.1"]; // 그 단계의 번호가 몇 마디인지
const UNNUMBERED = "unnumbered"; // 제목 고르기의 마지막 항목 — 번호를 붙이지 않는 제목(WI의 부분 제목 · 부록)
const LIST_KINDS: ReadonlySet<InsertKind> = new Set(["numbered", "bullet"]); // 그림만으로 아는 것 — 이름은 올리면 뜬다
const BLOCK_KINDS: ReadonlySet<InsertKind> = new Set(["why", "table", "icon", "flowchart", "link"]); // 그림과 이름 — 나머지는 메뉴 안

function Divider() {
  return <span aria-hidden="true" className="mx-1.5 h-5 w-px bg-line-2" />;
}

interface InsertToolbarProps {
  disabled: boolean;
  canInsertImages: boolean;
  onInsert: (item: InsertItem) => void;
  onUnnumbered: () => void; // 번호 없는 제목 — 커서의 제목을 바꾸고, 제목이 아니면 새로 넣는다
}

export function InsertToolbar({ disabled, canInsertImages, onInsert, onUnnumbered }: InsertToolbarProps) {
  const t = useT();
  const items = INSERT_ITEMS.filter((item) => item.kind !== "heading" && (canInsertImages || item.kind !== "image"));
  const lists = items.filter((item) => LIST_KINDS.has(item.kind));
  const blocks = items.filter((item) => BLOCK_KINDS.has(item.kind));
  const folded = items.filter((item) => !LIST_KINDS.has(item.kind) && !BLOCK_KINDS.has(item.kind));

  function handleHeading(level: string) {
    if (level === UNNUMBERED) onUnnumbered();
    const item = HEADING_ITEMS.find((heading) => String(heading.level) === level);
    if (item) onInsert(item);
  }

  return (
    <div role="group" aria-label={t("insert.toolbar")} data-testid="insert-toolbar" className="-ml-2.5 flex flex-wrap items-center gap-0.5">
      {/* 고른 뒤 늘 처음 값으로 — 같은 단계를 잇달아 넣을 수 있게 */}
      <Select
        look="ghost"
        icon="heading"
        data-testid="insert-heading"
        aria-label={t("insert.heading")}
        value=""
        disabled={disabled}
        onChange={handleHeading}
        options={[{ value: "", label: t("insert.heading"), isDisabled: true }, ...HEADING_ITEMS.map((item) => ({ value: String(item.level), label: describeInsertItem(item, t), hint: HEADING_SAMPLES[(item.level ?? 1) - 1] })), { value: UNNUMBERED, label: t("insert.heading-unnumbered"), hint: t("insert.heading-unnumbered-hint") }]}
      />
      <Divider />
      {lists.map((item) => (
        <IconButton key={item.id} size="md" icon={item.icon} label={describeInsertItem(item, t)} tipSide="below" data-testid={`insert-${item.kind}`} disabled={disabled} onClick={() => onInsert(item)} />
      ))}
      <Divider />
      {blocks.map((item) => (
        <Button key={item.id} variant="ghost" data-testid={`insert-${item.kind}`} disabled={disabled} onClick={() => onInsert(item)} className="px-2.5">
          <Icon name={item.icon} />
          {describeInsertItem(item, t)}
        </Button>
      ))}
      <Divider />
      <Menu
        testId="insert-more-menu"
        label={t("insert.more")}
        trigger={(props) => (
          <Button {...props} variant="ghost" data-testid="insert-more" disabled={disabled} className="px-2.5">
            <Icon name="plus" />
            {t("insert.toolbar")}
            <Icon name="chevron-down" className="size-3.5" />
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
              className="flex w-full items-center gap-2.5 rounded-md px-3 py-1.5 text-left text-sm hover:bg-hover"
            >
              <Icon name={item.icon} className="text-ink-3" />
              {describeInsertItem(item, t)}
            </button>
          ))
        }
      </Menu>
    </div>
  );
}

interface InsertNoteProps {
  note: PasteNote;
}

/** 붙여넣기 · 넣기가 남긴 알림 — 막대를 숨긴 읽기 전용 판에서도 보인다 */
export function InsertNote({ note }: InsertNoteProps) {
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
