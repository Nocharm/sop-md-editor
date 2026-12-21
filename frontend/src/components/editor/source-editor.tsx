// 원문 편집기 — CodeMirror(마크다운 강조 · 블록 표지 흐리게) + 자동 저장 상태 · 충돌 막대 · 읽기 전용 까닭.
"use client";

import { markdown } from "@codemirror/lang-markdown";
import type { Extension } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { basicSetup } from "codemirror";
import { useImperativeHandle, useState, type Ref } from "react";

import { describeApiError } from "@/lib/api";
import type { RevisionState, SourceView } from "@/lib/api-documents";
import { blockMarkerExtension } from "@/lib/cm-markers";
import { useT } from "@/lib/i18n";
import { useAutosave } from "@/lib/use-autosave";
import { useCodeMirror } from "@/lib/use-codemirror";

import { ConflictBanner } from "./conflict-banner";
import { SaveStatus } from "./save-status";

const EDITOR_THEME = EditorView.theme({
  "&": { height: "100%", fontSize: "14px" },
  ".cm-scroller": { overflow: "auto", fontFamily: "var(--font-mono)" },
});

function buildExtensions(): Extension[] {
  return [basicSetup, markdown(), EditorView.lineWrapping, blockMarkerExtension(), EDITOR_THEME];
}

// 자동 저장은 편집기에 직접 붙어 글 바뀜을 듣는다 — 이 화면에서 따로 들을 곳은 아직 없다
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
      className="h-[70vh] overflow-hidden rounded-md border border-line bg-surface"
    />
  );
}

interface SourceEditorProps {
  revisionId: number;
  revisionState: RevisionState;
  source: SourceView;
  onReload: () => void;
}

/** 다른 원문 · 다른 판으로 다시 열 때는 부르는 쪽이 key를 바꿔 새로 마운트한다(편집기와 자동 저장이 함께 처음부터) */
export function SourceEditor({ revisionId, revisionState, source, onReload }: SourceEditorProps) {
  const t = useT();
  const [view, setView] = useState<EditorView | null>(null);
  const autosave = useAutosave({ revisionId, lang: source.lang, view, initialVersion: source.version, canWrite: source.can_write });
  const isReadOnly = autosave.state === "readonly";

  let readOnlyReason: string | null = null;
  if (isReadOnly) {
    if (autosave.failure !== null) readOnlyReason = describeApiError(autosave.failure, t);
    else if (revisionState !== "draft") readOnlyReason = t("editor.readonly.not-draft", { state: t(`revision.state.${revisionState}`) });
    else readOnlyReason = t("editor.readonly.not-author", { name: source.author_name || source.author_login });
  }

  return (
    <div className="flex min-w-0 flex-col gap-2">
      <div className="flex items-center justify-end">
        <SaveStatus state={autosave.state} savedAt={autosave.savedAt} sourceUpdatedAt={source.updated_at} failure={autosave.failure} />
      </div>
      {autosave.state === "conflict" ? (
        <ConflictBanner currentVersion={autosave.currentVersion} onReload={onReload} readText={() => view?.state.doc.toString() ?? ""} />
      ) : null}
      {readOnlyReason ? (
        <p data-testid="editor-readonly-reason" className="text-sm text-ink-2">
          {readOnlyReason}
        </p>
      ) : null}
      <CodeMirrorPane initial={source.source} readOnly={isReadOnly} viewRef={setView} />
    </div>
  );
}
