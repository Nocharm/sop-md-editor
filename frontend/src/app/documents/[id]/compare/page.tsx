// 블록 비교 화면 — /documents/[id]/compare?lang&old&new. 왼쪽 옛 · 오른쪽 새, 보기 둘(원문 낱말 · 미리보기 HTML), 블록 상태 색 띠, 같은 블록은 접는다. 비교는 서버가 한 것을 그리기만 한다.
"use client";

import { useParams, useSearchParams } from "next/navigation";
import { useMemo, useState } from "react";

import { PageHeader } from "@/components/page-header";
import { PreviewHtml } from "@/components/preview-html";
import { Button } from "@/components/ui/button";
import { describeApiError } from "@/lib/api";
import type { DocLang } from "@/lib/api-documents";
import { compareSources, type BlockDiff, type BlockStatus, type CompareSide, type FlowNote, type FlowNoteKind } from "@/lib/api-revisions";
import { groupUnchanged, isFolded, isFrontMatter, locateGroups, nameFieldKeys, pickWordsForSide } from "@/lib/compare-model";
import { showBlock } from "@/lib/doc-links";
import { formatDateTime } from "@/lib/documents-model";
import { useT, type Translate } from "@/lib/i18n";
import { waitForLastSaves } from "@/lib/last-saves";
import { useApiResource } from "@/lib/use-api-resource";
import { useMediaBlobs, useMediaLoader, type MediaLoader } from "@/lib/use-media-blobs";

type CompareMode = "source" | "preview";
type Side = "old" | "new";

const REF_PATTERN = /^(rev|snap)-\d+$/; // backend COMPARE_REF_PATTERN
const STATUS_BAND: Record<BlockStatus, string> = {
  same: "border-line",
  changed: "border-warn",
  added: "border-status-published-ink", // 포인트 색이 아니다 — 사람마다 바뀌어 장미 · 호박이면 지움 · 바뀜과 헷갈린다
  removed: "border-danger",
  moved: "border-ink-3",
};
const WORD_CLASS = { del: "bg-sunken text-danger line-through", add: "bg-sunken text-status-published-ink underline" } as const;

function isDocLang(value: string | null): value is DocLang {
  return value === "ko" || value === "en";
}

const FLOW_KINDS: readonly FlowNoteKind[] = ["added", "removed", "changed"];

function FlowLegend({ testId }: { testId: string }) {
  const t = useT();
  return (
    <p data-testid={testId} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-3 pt-1 text-xs text-ink-3">
      <span>{t("compare.flow.legend")}</span>
      {FLOW_KINDS.map((kind) => (
        <span key={kind} className="flex items-center gap-1">
          <svg width="28" height="8" aria-hidden="true">
            <line x1="0" x2="28" y1="4" y2="4" className="compare-flow-swatch" data-kind={kind} />
          </svg>
          {t(`compare.status.${kind}`)}
        </span>
      ))}
    </p>
  );
}

// 색 · 선 모양을 못 보는 사람에게 바뀐 상자 · 화살표를 글로 읽어 준다 — 그림의 글은 그대로 두고 옆에 둔다
function FlowNotes({ notes }: { notes: FlowNote[] }) {
  const t = useT();
  return (
    <ul className="sr-only">
      {notes.map((note, index) => (
        <li key={index}>{t(`compare.flow.note.${note.kind}.${note.part}`, { text: note.text, shape: note.box_kind ? t(`flow.kind.${note.box_kind}`) : "" })}</li>
      ))}
    </ul>
  );
}

type FollowLink = (side: Side, blockId: string) => void; // 글 안의 링크를 눌렀다 — 같은 쪽의 그 블록으로

interface CellProps {
  block: BlockDiff;
  side: Side;
  mode: CompareMode;
  testId: string;
  onFollow: FollowLink;
}

function Cell({ block, side, mode, testId, onFollow }: CellProps) {
  const source = side === "old" ? block.old_source : block.new_source;
  const html = side === "old" ? block.old_html : block.new_html;
  const notes = side === "old" ? block.old_marks : block.new_marks;
  const t = useT();
  const name = isFrontMatter(block) ? (text: string) => nameFieldKeys(text, t) : (text: string) => text;
  let content = null;
  if (mode === "preview") {
    content = html ? (
      <>
        <PreviewHtml html={html} onFollow={(blockId) => onFollow(side, blockId)} />
        {notes && notes.length > 0 ? <FlowNotes notes={notes} /> : null}
      </>
    ) : null;
  } else if (block.words) {
    content = pickWordsForSide(block.words, side).map(([op, text], index) =>
      op === "del" ? (
        <del key={index} className={WORD_CLASS.del}>
          {name(text)}
        </del>
      ) : op === "add" ? (
        <ins key={index} className={WORD_CLASS.add}>
          {name(text)}
        </ins>
      ) : (
        <span key={index}>{name(text)}</span>
      ),
    );
  } else {
    content = source === null ? null : name(source);
  }
  return (
    <div
      data-testid={testId}
      data-side={side}
      className={`min-w-0 whitespace-pre-wrap break-words px-3 py-2 ${mode === "source" ? "font-mono text-xs" : ""} ${source === null && html === null ? "bg-sunken" : ""}`}
    >
      {content}
    </div>
  );
}

/** 어느 글인지 — 판이면 "Rev. 5.0", 저장 기록이면 그 판과 저장한 때 */
function describeSide(side: CompareSide, t: Translate): string {
  return side.snapshot ? t("compare.snapshot", { label: side.label, at: formatDateTime(side.snapshot.saved_at) }) : side.label;
}

/** 비교할 판의 글이 방금 떠난 편집기에서 아직 저장되는 중일 수 있다 */
async function waitForRevision(ref: string): Promise<void> {
  const found = /^rev-(\d+)$/.exec(ref);
  if (found) await waitForLastSaves(Number(found[1]));
}

interface CompareViewProps {
  documentId: string;
  lang: DocLang;
  oldRef: string;
  newRef: string;
}

function CompareView({ documentId, lang, oldRef, newRef }: CompareViewProps) {
  const t = useT();
  const [mode, setMode] = useState<CompareMode>("source");
  const [opened, setOpened] = useState<ReadonlySet<number>>(new Set());
  const { data, error } = useApiResource(`compare-${lang}-${oldRef}-${newRef}`, async () => {
    await Promise.all([waitForRevision(oldRef), waitForRevision(newRef)]);
    return compareSources(lang, oldRef, newRef);
  });
  const mediaLoader: MediaLoader = useMediaLoader();
  const [root, setRoot] = useState<HTMLDivElement | null>(null);
  useMediaBlobs(mediaLoader, root, mode === "preview" && data ? `${data.blocks.length}-${opened.size}` : "");

  const entries = useMemo(() => (data ? locateGroups(groupUnchanged(data.blocks)) : []), [data]);
  const newRevision = /^rev-(\d+)$/.exec(newRef);
  const backHref = newRevision ? `/documents/${documentId}/revisions/${newRevision[1]}?lang=${lang}` : `/documents/${documentId}`;

  // 접혀 있거나 그쪽에 없는 블록이면 아무 일도 없다 — 표지는 정화가 꼴을 본 것(b-…)이라 선택자에 그대로 넣는다
  function followLink(side: Side, blockId: string) {
    const block = root?.querySelector(`[data-side="${side}"] [data-block-id="${blockId}"]`);
    if (block) showBlock(block);
  }

  function openFolded(start: number) {
    setOpened((previous) => new Set(previous).add(start));
  }

  return (
    <section className="flex flex-col gap-3">
      <PageHeader
        crumbs={[
          { label: t("rail.documents"), href: "/" },
          ...(data ? [{ label: data.document.doc_no ?? data.document.title, href: `/documents/${documentId}`, testId: "compare-document" }] : []),
          { label: data && newRevision ? data.new.label : t("compare.back"), href: backHref, testId: "compare-back" },
        ]}
        title={data ? data.document.title : t("compare.title")}
        meta={
          <>
            {data ? (
              <>
                <span data-testid="compare-sides">{t("compare.sides", { old: describeSide(data.old, t), new: describeSide(data.new, t) })}</span>
                <span aria-hidden="true">·</span>
              </>
            ) : null}
            <span>{t(`lang.${lang}`)}</span>
          </>
        }
        actions={
          <span className="flex items-center gap-2 text-sm text-ink-3">
            {t("compare.mode")}
            <Button data-testid="compare-mode-source" aria-pressed={mode === "source"} className="aria-pressed:bg-accent-soft aria-pressed:text-accent-soft-ink" onClick={() => setMode("source")}>
              {t("compare.mode.source")}
            </Button>
            <Button data-testid="compare-mode-preview" aria-pressed={mode === "preview"} className="aria-pressed:bg-accent-soft aria-pressed:text-accent-soft-ink" onClick={() => setMode("preview")}>
              {t("compare.mode.preview")}
            </Button>
          </span>
        }
      />
      {error ? (
        <p data-testid="compare-error" className="text-danger">
          {describeApiError(error, t)}
        </p>
      ) : null}
      {!data && !error ? (
        <p data-testid="compare-loading" className="text-ink-3">
          {t("common.loading")}
        </p>
      ) : null}
      {data ? (
        <div ref={setRoot} className="rounded-md border border-line bg-surface">
          <div className="grid grid-cols-2 border-b border-line text-sm font-medium">
            <p className="px-3 py-2">
              <span className="mr-2 text-xs font-normal text-ink-3">{t("compare.old")}</span>
              <span data-testid="compare-old-label">{describeSide(data.old, t)}</span>
            </p>
            <p className="px-3 py-2">
              <span className="mr-2 text-xs font-normal text-ink-3">{t("compare.new")}</span>
              <span data-testid="compare-new-label">{describeSide(data.new, t)}</span>
            </p>
          </div>
          {data.blocks.length === 0 ? (
            <p data-testid="compare-empty" className="px-3 py-3 text-sm text-ink-3">
              {t("compare.empty")}
            </p>
          ) : null}
          {entries.flatMap(({ item, start }) => {
            if (isFolded(item)) {
              if (!opened.has(start)) {
                return [
                  <button
                    key={`folded-${start}`}
                    type="button"
                    data-testid={`compare-folded-${start}`}
                    title={t("compare.folded.open")}
                    onClick={() => openFolded(start)}
                    className="w-full border-b border-line bg-sunken px-3 py-1 text-left text-xs text-ink-3 hover:bg-hover"
                  >
                    {t("compare.folded", { count: item.folded })}
                  </button>,
                ];
              }
              return data.blocks.slice(start, start + item.folded).map((block, offset) => (
                <BlockRow key={start + offset} index={start + offset} block={block} mode={mode} onFollow={followLink} />
              ));
            }
            return [<BlockRow key={start} index={start} block={item} mode={mode} onFollow={followLink} />];
          })}
        </div>
      ) : null}
    </section>
  );
}

function BlockRow({ index, block, mode, onFollow }: { index: number; block: BlockDiff; mode: CompareMode; onFollow: FollowLink }) {
  const t = useT();
  return (
    <div data-testid={`compare-block-${index}`} data-status={block.status} className={`border-b border-l-4 border-b-line last:border-b-0 ${STATUS_BAND[block.status]}`}>
      <p className="px-3 pt-1 text-xs text-ink-3">{t(`compare.status.${block.status}`)}</p>
      {block.layout_only ? (
        <p data-testid={`compare-layout-only-${index}`} className="px-3 text-xs text-ink-3">
          {t("compare.flow.layout")}
        </p>
      ) : null}
      {mode === "preview" && ((block.old_marks?.length ?? 0) > 0 || (block.new_marks?.length ?? 0) > 0) ? <FlowLegend testId={`compare-flow-legend-${index}`} /> : null}
      <div className="grid grid-cols-2 divide-x divide-line">
        <Cell block={block} side="old" mode={mode} testId={`compare-old-${index}`} onFollow={onFollow} />
        <Cell block={block} side="new" mode={mode} testId={`compare-new-${index}`} onFollow={onFollow} />
      </div>
    </div>
  );
}

export default function ComparePage() {
  const t = useT();
  const params = useParams<{ id: string }>();
  const searchParams = useSearchParams();
  const lang = searchParams.get("lang");
  const oldRef = searchParams.get("old") ?? "";
  const newRef = searchParams.get("new") ?? "";
  if (!isDocLang(lang) || !REF_PATTERN.test(oldRef) || !REF_PATTERN.test(newRef)) {
    return (
      <p data-testid="compare-invalid" className="text-danger">
        {t("compare.invalid")}
      </p>
    );
  }
  return <CompareView documentId={params.id} lang={lang} oldRef={oldRef} newRef={newRef} />;
}
