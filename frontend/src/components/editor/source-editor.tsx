// 원문 편집 화면 — 왼쪽 CodeMirror 원문(마크다운 강조 · 블록 표지 흐리게) · 오른쪽 서버 미리보기 · 아래 검사 칸, 위 줄에 번호 다시 매기기 · PDF · 저장 상태.
// 자동 저장 상태 · 충돌 막대 · 읽기 전용 까닭도 여기서 그린다. 미리보기 · 검사 · 고침 · 번호는 서버가 계산한 것을 얹기만 한다.
"use client";

import { markdown } from "@codemirror/lang-markdown";
import type { ChangeSpec, Extension } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { basicSetup } from "codemirror";
import { useImperativeHandle, useState, type Ref } from "react";

import { Button } from "@/components/ui/button";
import { describeApiError } from "@/lib/api";
import type { RevisionState, SourceView } from "@/lib/api-documents";
import { createRenumberEdits, type Issue } from "@/lib/api-preview";
import { blockMarkerExtension } from "@/lib/cm-markers";
import { useT } from "@/lib/i18n";
import { useAutosave } from "@/lib/use-autosave";
import { useCodeMirror } from "@/lib/use-codemirror";
import { usePreview } from "@/lib/use-preview";

import { CheckPanel } from "./check-panel";
import { ConflictBanner } from "./conflict-banner";
import { PdfButton } from "./pdf-button";
import { PreviewPane } from "./preview-pane";
import { SaveStatus } from "./save-status";

const EDITOR_THEME = EditorView.theme({
  "&": { height: "100%", fontSize: "14px" },
  ".cm-scroller": { overflow: "auto", fontFamily: "var(--font-mono)" },
});

// 사람이 단추로 얹는 서버 고침 — input이 아니라 줄 끝 표지 옮기기(cm-markers)가 건드리지 않고, 타자와 한 되돌리기로 묶이지 않는다
const CHECK_FIX_EVENT = "check.fix";
const RENUMBER_EVENT = "check.renumber";

function buildExtensions(): Extension[] {
  return [basicSetup, markdown(), EditorView.lineWrapping, blockMarkerExtension(), EDITOR_THEME];
}

// 자동 저장 · 미리보기는 편집기에 직접 붙어 글 바뀜을 듣는다 — 이 칸에서 따로 들을 곳은 없다
function ignoreDocChange(): void {}

interface CodeMirrorPaneProps {
  initial: string;
  readOnly: boolean;
  viewRef: Ref<EditorView | null>;
}

function CodeMirrorPane({ initial, readOnly, viewRef }: CodeMirrorPaneProps) {
  const t = useT();
  const [extensions] = useState(buildExtensions);
  const { ref, view } = useCodeMirror({ initial, readOnly, extensions, onDocChange: ignoreDocChange });
  // 만든 편집기를 부모의 자동 저장에 넘긴다 — 읽기 전용은 자동 저장의 답에 따라 부모가 정해 다시 내려 준다
  useImperativeHandle<EditorView | null, EditorView | null>(viewRef, () => view, [view]);
  return (
    <div
      ref={ref}
      role="region"
      data-testid="editor-source"
      aria-label={t("editor.source")}
      className="h-[60vh] overflow-hidden rounded-md border border-line bg-surface"
    />
  );
}

type RenumberNote = { type: "none" } | { type: "failed"; error: unknown };

interface SourceEditorProps {
  revisionId: number;
  revisionState: RevisionState;
  source: SourceView;
  onReload: () => void;
}

/** 다른 원문 · 다른 판으로 다시 열 때는 부르는 쪽이 key를 바꿔 새로 마운트한다(편집기 · 자동 저장 · 미리보기가 함께 처음부터) */
export function SourceEditor({ revisionId, revisionState, source, onReload }: SourceEditorProps) {
  const t = useT();
  const [view, setView] = useState<EditorView | null>(null);
  const [isRenumbering, setIsRenumbering] = useState(false);
  const [renumberNote, setRenumberNote] = useState<RenumberNote | null>(null);
  const autosave = useAutosave({ revisionId, lang: source.lang, view, initialVersion: source.version, canWrite: source.can_write });
  const preview = usePreview({ revisionId, lang: source.lang, view });
  const isReadOnly = autosave.state === "readonly";

  let readOnlyReason: string | null = null;
  if (isReadOnly) {
    if (autosave.failure !== null) readOnlyReason = describeApiError(autosave.failure, t);
    else if (revisionState !== "draft") readOnlyReason = t("editor.readonly.not-draft", { state: t(`revision.state.${revisionState}`) });
    else readOnlyReason = t("editor.readonly.not-author", { name: source.author_name || source.author_login });
  }

  // 미리보기 · 검사의 줄은 보인 미리보기 글 기준 — 그 뒤 친 글만큼 옮긴 자리로 간다
  function moveCursorToLine(line: number) {
    const pos = preview.findLinePos(line);
    if (!view || pos === null) return;
    view.dispatch({ selection: { anchor: pos }, effects: EditorView.scrollIntoView(pos, { y: "center" }) });
    view.focus();
  }

  // 읽기 전용은 사람의 입력만 막으므로(EditorState.readOnly) 서버 고침도 여기서 막는다. 한 번의 거래 = 한 번의 되돌리기
  function applyEdits(changes: ChangeSpec[], userEvent: string) {
    if (!view || isReadOnly || changes.length === 0) return;
    view.dispatch({ changes, userEvent });
  }

  function handleFix(issue: Issue) {
    applyEdits(preview.mapEdits(issue.fix), CHECK_FIX_EVENT);
  }

  async function handleRenumber() {
    const tracker = preview.trackEdits();
    if (!tracker) return;
    setIsRenumbering(true);
    setRenumberNote(null);
    try {
      const { edits } = await createRenumberEdits(revisionId, source.lang, tracker.source);
      if (edits.length === 0) setRenumberNote({ type: "none" });
      applyEdits(tracker.mapEdits(edits), RENUMBER_EVENT);
    } catch (error) {
      setRenumberNote({ type: "failed", error });
    } finally {
      tracker.stop();
      setIsRenumbering(false);
    }
  }

  return (
    <div className="flex min-w-0 flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        <Button data-testid="renumber-run" disabled={isReadOnly || isRenumbering || !view} aria-busy={isRenumbering} onClick={handleRenumber}>
          {t("editor.renumber")}
        </Button>
        <PdfButton revisionId={revisionId} lang={source.lang} isDraft={revisionState === "draft"} />
        {renumberNote ? (
          <span data-testid="renumber-note" role="status" className={`text-xs ${renumberNote.type === "failed" ? "text-danger" : "text-ink-3"}`}>
            {renumberNote.type === "failed"
              ? t("editor.renumber.failed", { reason: describeApiError(renumberNote.error, t) })
              : t("editor.renumber.none")}
          </span>
        ) : null}
        <span className="ml-auto">
          <SaveStatus state={autosave.state} savedAt={autosave.savedAt} sourceUpdatedAt={source.updated_at} failure={autosave.failure} />
        </span>
      </div>
      {autosave.state === "conflict" ? (
        <ConflictBanner currentVersion={autosave.currentVersion} onReload={onReload} readText={() => view?.state.doc.toString() ?? ""} />
      ) : null}
      {readOnlyReason ? (
        <p data-testid="editor-readonly-reason" className="text-sm text-ink-2">
          {readOnlyReason}
        </p>
      ) : null}
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
        <CodeMirrorPane initial={source.source} readOnly={isReadOnly} viewRef={setView} />
        <PreviewPane
          html={preview.html}
          pending={preview.pending}
          isLoaded={preview.isLoaded}
          error={preview.error}
          view={view}
          onSelectLine={moveCursorToLine}
        />
      </div>
      <CheckPanel checks={preview.checks} canFix={!isReadOnly} onSelect={(issue) => moveCursorToLine(issue.line)} onFix={handleFix} />
    </div>
  );
}
