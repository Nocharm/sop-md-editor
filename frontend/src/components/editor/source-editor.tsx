// 원문 편집 화면 — 화면 머리(메타 줄에 차수 칩 · 언어 탭, 저장 상태 · 기록 · PDF · 판 주 단추와 ⋯), 넣기 막대(+ Insert · 오른쪽 칸 켜고 끄기), 왼쪽 CodeMirror 원문(마크다운 강조 · 블록 표지 흐리게 · 의견을 단 글 칠하기) · 오른쪽 칸(editor-side — 서버 미리보기 | 의견), 오른쪽 아래 검사 알약.
// 자동 저장 상태 · 충돌 막대 · 로그인 끝 막대 · 저장하지 못해 남긴 글 막대 · 그리던 흐름도 막대 · 읽기 전용 까닭 · 넣기 창(표 · 흐름도 · 그림 · 아이콘)도 여기서 그린다. 미리보기 · 검사 · 고침 · 번호 · 표와 흐름도 쓰기 · 짝 줄은 서버가 계산한 것을 얹기만 한다.
// 의견 받기는 서버가 원문을 쓴다 — 그동안 원문을 잠그고 자동 저장의 길(applyServerWrite)로 얹는다(use-editor-review).
// 언어 바꾸기(탭 · Alt+L, D26): 친 글을 flush → 커서 줄과 그 높이 → 서버가 준 짝 줄 → 부른 쪽이 새 언어를 그 줄 · 그 높이로 연다. 더하기는 flush → 더하기 → 짝 줄 → 부른 쪽이 판을 다시 읽고 연다.
// 들여온 초안이면 머리 아래에 확인 목록(components/imports/import-check-bar)이 서고, ⋯에서 Word를 다시 들여오거나(reimport-modal) 원래 Word를 지운다(delete-original-dialog) — D66 · D67. 이 편집기가 연 언어의 version은
// 본 것으로 적힌다(use-import-checks) — 대조는 본 글로만 끝난다.
"use client";

import { markdown } from "@codemirror/lang-markdown";
import type { ChangeSpec, Extension } from "@codemirror/state";
import { EditorView } from "@codemirror/view";
import { useImperativeHandle, useRef, useState, type MouseEvent, type ReactNode, type Ref } from "react";
import { flushSync } from "react-dom";

import { WordDropModal } from "@/components/documents/word-drop-modal";
import { PageHeader, type PageHeaderProps } from "@/components/page-header";
import { RoundChip } from "@/components/review/round-chip";
import { RoundDialog } from "@/components/review/round-dialog";
import { IconButton } from "@/components/ui/icon-button";
import { Icon } from "@/components/ui/icons";
import { StateMark } from "@/components/ui/state-mark";
import { ApiError, describeApiError } from "@/lib/api";
import { addSource, type DocLang, type RevisionDetail, type SourceView } from "@/lib/api-documents";
import { getPairLine } from "@/lib/api-pairs";
import type { FreezeBlocker } from "@/lib/api-revisions";
import { createAsset, type IconEntry } from "@/lib/api-media";
import type { Issue, LinkTarget, TableWidths } from "@/lib/api-preview";
import type { RoundView, ThreadView } from "@/lib/api-review";
import { arrivalExtension, goToPosition } from "@/lib/cm-arrival";
import { cursorWordExtension } from "@/lib/cm-cursor-word";
import { docLinkExtension, insertDocLink } from "@/lib/cm-doc-links";
import { docxDropExtension } from "@/lib/cm-docx-drop";
import { documentLookExtension } from "@/lib/cm-document-look";
import { editorSetup } from "@/lib/cm-history";
import { iconPreviewExtension } from "@/lib/cm-icon-preview";
import { frontMatterExtension } from "@/lib/cm-front-matter";
import { blockMarkerExtension, toggleHeadingNumber } from "@/lib/cm-markers";
import { pasteExtension, type PasteNote } from "@/lib/cm-paste";
import { readMarkedThreads, reviewMarksExtension } from "@/lib/cm-review-marks";
import { dispatchInsertion, INSERT_EVENT, slashMenuExtension } from "@/lib/cm-slash-menu";
import { describeCheck } from "@/lib/check-model";
import { buildPreviousCompareHref } from "@/lib/compare-model";
import type { PickedFile } from "@/lib/picked-file";
import { formatMessage, useLang, useT, type Translate } from "@/lib/i18n";
import { MESSAGES } from "@/lib/i18n-messages";
import { describeInsertItem, formatIconMarkdown, INSERT_ITEMS, type InsertItem } from "@/lib/insert-model";
import { findKeptFlow, findLooseFlow, type KeptFlow } from "@/lib/kept-flow";
import { fitTop, pickOtherLang, type RevisionView } from "@/lib/lang-switch-model";
import { describePlace } from "@/lib/link-model";
import { holdBar, releaseBar } from "@/lib/motion";
import { isAnswerLost } from "@/lib/review-errors";
import { countOpen } from "@/lib/review-model";
import { useSignInAgain } from "@/lib/sign-in-again";
import type { TextSpot } from "@/lib/text-places";
import { useAutosave } from "@/lib/use-autosave";
import { useBlockOpening, type BlockTarget, type FlowTarget, type OpenNote } from "@/lib/use-block-opening";
import { useCodeMirror, useFrontMatterLabels, useTextSizeMeasure } from "@/lib/use-codemirror";
import { useEditorReview } from "@/lib/use-editor-review";
import { useHasLineNumbers, useTextSize } from "@/lib/use-kept-choice";
import { useKeptFlows } from "@/lib/use-kept-flows";
import { useKeptText } from "@/lib/use-kept-text";
import { useLangShortcut } from "@/lib/use-lang-shortcut";
import { createIconUrlReader, useIconPreviewRefresh, useMediaLoader } from "@/lib/use-media-blobs";
import { useDocLinks } from "@/lib/use-doc-links";
import { useDocumentMarks } from "@/lib/use-document-marks";
import { NO_GUIDES, usePreview } from "@/lib/use-preview";
import { useSeenVersion } from "@/lib/use-import-checks";
import { useSideWork, type SideWork } from "@/lib/use-side-work";
import { useTableWidths } from "@/lib/use-table-widths";

import { DeleteOriginalDialog } from "@/components/imports/delete-original-dialog";
import { ImportCheckBar, type ConfirmPreparation } from "@/components/imports/import-check-bar";
import { ReimportModal } from "@/components/imports/reimport-modal";
import { EquisOpenLink } from "@/components/revisions/equis-open-link";
import { HistoryPanel, type RestorePreparation } from "@/components/revisions/history-panel";
import { NextStepCard } from "@/components/revisions/next-step-card";
import { PublishedBanner } from "@/components/revisions/published-banner";
import { RevisionActions, type RevisionMenuItem } from "@/components/revisions/revision-actions";

import { AuthBanner } from "./auth-banner";
import { CheckPill } from "./check-pill";
import { ConflictBanner } from "./conflict-banner";
import { CopyTextButton } from "./copy-text-button";
import { EditorSide } from "./editor-side";
import { FlowDialog } from "./flow-dialog";
import { IconPicker } from "./icon-picker";
import { IconRegisterDialog } from "./icon-register-dialog";
import { ImageDialog } from "./image-dialog";
import { InsertNote, InsertToolbar } from "./insert-toolbar";
import { KeptFlowBanner } from "./kept-flow-banner";
import { KeptTextBanner } from "./kept-text-banner";
import { LangTabs, type LangTabTarget } from "./lang-tabs";
import { LinkPicker } from "./link-picker";
import { PdfButton } from "./pdf-button";
import { SaveStatus } from "./save-status";
import { TableGridDialog } from "./table-grid-dialog";

const EDITOR_THEME = EditorView.theme({ "&": { height: "100%" } });

// 사람이 단추로 얹는 서버 고침 — input이 아니라 줄 끝 표지 옮기기(cm-markers)가 건드리지 않고, 타자와 한 되돌리기로 묶이지 않는다
const CHECK_FIX_EVENT = "check.fix";

const DIALOG_KINDS: ReadonlySet<InsertItem["kind"]> = new Set(["table", "flowchart", "image", "icon", "link"]); // 창을 거쳐 넣는다

function buildExtensions(extra: readonly Extension[]): Extension[] {
  return [editorSetup, markdown(), EditorView.lineWrapping, documentLookExtension(), blockMarkerExtension((tag) => formatMessage(`editor.tag.${tag}`)), frontMatterExtension((name) => formatMessage(`front-matter.${name}`)), EDITOR_THEME, ...extra];
}

// 자동 저장 · 미리보기는 편집기에 직접 붙어 글 바뀜을 듣는다 — 이 칸에서 따로 들을 곳은 없다
function ignoreDocChange(): void {}

interface CodeMirrorPaneProps {
  initial: string;
  initialSelection?: number;
  initialTop?: number;
  readOnly: boolean;
  viewRef: Ref<EditorView | null>;
  extraExtensions: readonly Extension[]; // 마운트 때 한 번 — 편집기를 다시 짜지 않는다
  onClick: (event: MouseEvent<HTMLDivElement>) => void;
}

function CodeMirrorPane({ initial, initialSelection, initialTop, readOnly, viewRef, extraExtensions, onClick }: CodeMirrorPaneProps) {
  const t = useT();
  const [extensions] = useState(() => buildExtensions(extraExtensions));
  const hasLineNumbers = useHasLineNumbers();
  const { ref, view } = useCodeMirror({ initial, initialSelection, initialTop, readOnly, hasLineNumbers, extensions, onDocChange: ignoreDocChange });
  useTextSizeMeasure(view, useTextSize());
  // 만든 편집기를 부모의 자동 저장에 넘긴다 — 읽기 전용은 자동 저장의 답에 따라 부모가 정해 다시 내려 준다
  useImperativeHandle<EditorView | null, EditorView | null>(viewRef, () => view, [view]);
  const [uiLang] = useLang();
  useFrontMatterLabels(view, uiLang);
  return (
    <div
      ref={ref}
      role="region"
      data-testid="editor-source"
      aria-label={t("editor.source")}
      onClick={onClick}
      className="h-full min-h-0 overflow-hidden rounded-md border border-line bg-surface"
    />
  );
}

interface SwitchFailure {
  error: unknown; // 저장 거절 · 짝 줄 · 더하기 실패의 까닭
}

interface CursorSpot {
  line: number; // 0부터
  top: number; // px — 그 줄 머리가 굴림 칸 위에서 떨어진 높이
}

/** 커서 줄과 그 줄 머리의 화면 높이 — 새 언어 편집기가 짝 줄을 같은 높이에 세운다(D26). 그려지지 않은 줄은 높이 지도(lineBlockAt)로 잰다 */
function readCursorSpot(view: EditorView): CursorSpot {
  const head = view.state.selection.main.head;
  // 감싼 줄이면 커서가 아랫줄에 있을 수 있다 — 짝 줄은 그 블록 첫 줄 머리로 서니 줄 머리끼리 맞춘다
  const textTop = view.coordsAtPos(view.state.doc.lineAt(head).from)?.top ?? view.lineBlockAt(head).top + view.documentTop; // 새 편집기(scrollIntoView)는 줄이 아니라 글자의 머리를 세운다 — 같은 것으로 재야 그 줄이 움직이지 않는다
  const lineTop = textTop - view.scrollDOM.getBoundingClientRect().top;
  return { line: view.state.doc.lineAt(head).number - 1, top: fitTop(lineTop, view.scrollDOM.clientHeight, view.defaultLineHeight) };
}

/** 보던 줄의 자리에 막대를 세워 둔다 — 편집기가 내려갔다 새 언어로 다시 서도 눈이 그 문단에 머문다. 굴려 지나가 보이지 않으면 세우지 않는다 */
function holdCursorBar(view: EditorView): void {
  const block = view.lineBlockAt(view.state.selection.main.head);
  const pane = view.scrollDOM.getBoundingClientRect();
  const top = block.top + view.documentTop;
  const height = Math.min(block.height, pane.bottom - top);
  if (top >= pane.top && height > 0) holdBar({ left: view.contentDOM.getBoundingClientRect().left, top, height });
}

type InsertDialog =
  | { kind: "table"; target: BlockTarget | null }
  | { kind: "flowchart"; target: FlowTarget | null; kept: KeptFlow | null }
  | { kind: "image" }
  | { kind: "icon" }
  | { kind: "link" }
  | { kind: "icon-register" };

function describeOpenNote(note: OpenNote, t: Translate): string {
  switch (note.kind) {
    case "waiting":
      return t("insert.waiting");
    case "no-preview":
      return t("insert.no-preview", { reason: describeApiError(note.error, t) });
    case "opening":
      return t("flow.opening");
    case "changed":
      return t("flow.open-changed");
    case "too-big":
      return t("flow.open-failed", { reason: describeCheck(note.issue, t) });
    case "failed":
      return t("flow.open-failed", { reason: describeApiError(note.error, t) });
  }
}

/** 표 · 흐름도를 여는 중이거나 열지 못한 까닭 — 창이 뜨지 않으니 넣기 막대 곁에 적는다 */
function OpenNoteLine({ note }: { note: OpenNote }) {
  const t = useT();
  const isWaiting = note.kind === "waiting" || note.kind === "opening";
  return (
    <span data-testid={`${note.tool}-open-note`} data-kind={note.kind} role="status" className={`text-xs ${isWaiting ? "text-ink-3" : "text-danger"}`}>
      {describeOpenNote(note, t)}
    </span>
  );
}

/** 0부터 줄의 첫 글자 자리 — 줄이 글보다 많으면 끝 */
function findLineStart(text: string, line: number): number {
  let pos = 0;
  for (let index = 0; index < line; index += 1) {
    const next = text.indexOf("\n", pos);
    if (next === -1) return text.length;
    pos = next + 1;
  }
  return pos;
}

/** 들여온 초안의 확인 목록(D66) — 판 화면이 든다: 언어를 바꿔 편집기가 새로 떠도 펼친 채 누른 줄에서 이어 간다 */
export interface ImportCheckState {
  isOpen: boolean;
  setOpen: (isOpen: boolean) => void;
  currentId: string | null; // 마지막으로 누른 줄
  setCurrentId: (id: string) => void;
}

export interface EditorHeader {
  crumbs: PageHeaderProps["crumbs"];
  title: ReactNode;
  meta: ReactNode;
}

interface SourceEditorProps {
  revision: RevisionDetail;
  header: EditorHeader; // 판 화면이 지은 경로 · 제목 · 메타 — 단추는 자동 저장(flush)을 가진 이 칸이 얹는다
  source: SourceView;
  initialLine?: number; // 열 때 커서를 둘 줄(0부터) — 얼림 막힘 목록 · 언어 탭에서 다른 언어로 올 때
  isStateNew?: boolean; // 이 화면을 연 뒤에 상태가 바뀌었다 — 큰 글자와 막대가 움직이며 선다
  initialTop?: number; // px — 열 때 그 줄을 편집기 위에서 이만큼 아래에(언어를 바꿔 같은 높이로 올 때), 없으면 가운데
  requestedThreadId?: number | null; // 주소의 ?thread — 의견 칸을 열고 이 의견을 고른 채로
  sideWork?: SideWork; // 오른쪽 칸에서 하던 일(보던 칸 · 쓰던 의견과 답글) — 이 편집기는 언어 · version마다 새로 뜨므로 판 화면이 들고 넘긴다. 없으면 스스로 든다
  importCheck?: ImportCheckState; // 들여온 초안의 확인 목록 — 없으면 스스로 든다
  onReload: () => void; // 원문을 서버에서 다시 읽는다(충돌 · 되돌리기)
  onSaved?: (source: string) => void; // 저장이 받아들여진 글 — 판 화면이 머리(문서 번호 · 제목 · Rev.)를 맞춘다
  onRevisionChanged: () => void; // 판 상태가 바뀌었다(얼림 · 풀기 · 발행 · 언어 더하기 실패 · 초안이 아니라고 거절된 저장) — 판을 다시 읽는다
  onOpenedNext: (revisionId: number) => void;
  onOpenSource: (lang: DocLang, line: number, top?: number) => void; // 다른 언어 원문의 그 줄로(top이 있으면 그 높이에)
  onOpenView: (view: RevisionView, blockId?: string) => void; // 짝 보기 · 점검 보고서 · AI 초안 확인으로 — blockId가 있으면 그 문단으로
  onOpenThread: (lang: DocLang, threadId: number) => void; // 다른 언어 원문의 그 의견으로
  onLanguageAdded: (lang: DocLang, line: number, top?: number) => Promise<void>; // 더한 언어로 — 판을 다시 읽은 뒤에 옮긴다(낡은 판에는 새 원문이 없다)
}

/** 다른 원문 · 다른 판으로 다시 열 때는 부르는 쪽이 key를 바꿔 새로 마운트한다(편집기 · 자동 저장 · 미리보기가 함께 처음부터) */
export function SourceEditor({
  revision,
  header,
  source,
  initialLine,
  initialTop,
  isStateNew = false,
  requestedThreadId = null,
  sideWork,
  importCheck,
  onReload,
  onSaved,
  onRevisionChanged,
  onOpenedNext,
  onOpenSource,
  onOpenView,
  onOpenThread,
  onLanguageAdded,
}: SourceEditorProps) {
  const t = useT();
  const { id: revisionId, state: revisionState } = revision;
  const documentId = revision.document.id;
  const [view, setView] = useState<EditorView | null>(null);
  const [dialog, setDialog] = useState<InsertDialog | null>(null);
  const [insertNote, setInsertNote] = useState<PasteNote | null>(null);
  const [droppedWord, setDroppedWord] = useState<PickedFile | null>(null); // 편집기에 놓은 Word 파일 — 새 문서 창(Word에서)을 권한다
  const [isHistoryOpen, setIsHistoryOpen] = useState(false);
  const [isRestoring, setIsRestoring] = useState(false); // 저장된 글로 다시 여는 중(되돌림 · 답을 못 받은 받기) — 판이 다시 읽어 새로 그릴 때까지 잠근다. 그 사이 친 글은 새 판에 덮여 사라진다
  const [isFreezing, setIsFreezing] = useState(false); // 얼리는 중 — 얼린 판에는 저장할 수 없어, 그 사이 친 글은 갈 곳이 없다
  const [isRevisionBusy, setIsRevisionBusy] = useState(false); // 판 단추를 누른 때부터 답까지
  const [isSideShown, setIsSideShown] = useState(true);
  const ownSideWork = useSideWork(revisionId, source.lang, requestedThreadId !== null);
  const side = sideWork ?? ownSideWork;
  const [roundDialog, setRoundDialog] = useState<{ round: RoundView | null } | null>(null); // 연 때의 차수(null이면 새로) — 뒤에서 다시 읽어도 쓰던 창이 바뀌지 않게
  const [isSwitching, setIsSwitching] = useState(false); // 언어를 바꾸거나 더하는 중 — 옮기면 이 편집기는 내려간다
  const [switchFailure, setSwitchFailure] = useState<SwitchFailure | null>(null);
  const [ownCheckOpen, setOwnCheckOpen] = useState(false);
  const [ownCheckId, setOwnCheckId] = useState<string | null>(null);
  const check: ImportCheckState = importCheck ?? { isOpen: ownCheckOpen, setOpen: setOwnCheckOpen, currentId: ownCheckId, setCurrentId: setOwnCheckId };
  const checkBarRef = useRef<HTMLElement>(null);
  const { imported } = revision;
  const isAwaitingCheck = imported !== null && !imported.is_confirmed && revisionState === "draft"; // 대조를 끝내야 얼린다(D66)
  const seenVersion = useSeenVersion(isAwaitingCheck ? imported.import_id : null, source.lang, source.version);
  const [isReimporting, setIsReimporting] = useState(false); // 다시 들여오기 창을 열었다
  const [isDeletingOriginal, setIsDeletingOriginal] = useState(false); // 원래 Word를 지울지 묻는 중
  const [reimportFailure, setReimportFailure] = useState<SwitchFailure | null>(null);
  const signInAgain = useSignInAgain();
  const keptText = useKeptText(revisionId, source.lang, source.source);
  const keptFlows = useKeptFlows(revisionId, source.lang);
  const autosave = useAutosave({
    revisionId,
    lang: source.lang,
    view,
    initialVersion: source.version,
    canWrite: source.can_write,
    onSaved: handleSaved,
    onLeave: keptText.leave,
    onAccepted: seenVersion.accept,
    onNotDraft: onRevisionChanged,
  });
  const isThreadsShown = isSideShown && side.tab === "threads";
  const isComparing = isSideShown && side.isComparing && side.tab === "original" && imported?.has_file === true; // 원본과 미리보기를 크게 — 원문 칸은 가려진 채 커서와 굴림의 축으로 남는다
  const review = useEditorReview({ revisionId, lang: source.lang, view, autosave, requestedThreadId, isShown: isThreadsShown, onSourceMoved: reopenSource });
  const preview = usePreview({ revisionId, lang: source.lang, view });
  const isWritable = source.can_write && revisionState === "draft"; // 쓸 수 있는 판 — 저장이 거절돼 잠긴 것(isReadOnly)과는 다르다
  const [uiLang] = useLang();
  useDocumentMarks({ view, numbers: preview.numbers, guides: isWritable ? preview.guides : NO_GUIDES, tables: preview.tables, uiLang, findLinePos: preview.findLinePos });
  useDocLinks(view, preview.places, uiLang);
  const tableWidths = useTableWidths({ preview, applyEdits });
  const mediaLoader = useMediaLoader();
  const opening = useBlockOpening({
    preview,
    onOpenTable: (target) => setDialog({ kind: "table", target }),
    onOpenFlowchart: (target, openedView) => setDialog({ kind: "flowchart", target, kept: findKept(target, openedView) }),
  });
  // 확장은 마운트 때 한 번 짜인다 — 안에서 부르는 것은 늘 최신을 읽는 것만(setState · preview의 ref 함수 · 이 마운트 동안 바뀌지 않는 작성자 여부 · 문서 id)
  const [insertExtensions] = useState(() => [
    slashMenuExtension({
      readItems: () => INSERT_ITEMS.filter((item) => source.can_write || item.kind !== "image"),
      readLabel: (item) => describeInsertItem(item, formatMessage),
      onPick: (pickedView, item, slash) => runInsert(pickedView, item, slash),
    }),
    pasteExtension({
      canUploadImages: source.can_write,
      uploadImage: async (file) => (await createAsset(documentId, file)).id,
      onNote: setInsertNote,
    }),
    docxDropExtension(setDroppedWord),
    iconPreviewExtension(createIconUrlReader(mediaLoader)),
    docLinkExtension({
      describe: (places, blockId) => {
        const { text, isMissing } = describePlace(places, blockId, formatMessage);
        return { title: isMissing ? text : formatMessage("editor.link-hint", { place: text }), isMissing };
      },
      onFollow: (pressedView, blockId) => {
        const block = preview.readBlocks().find(({ id }) => id === blockId);
        if (block) moveCursorIn(pressedView, block.line_start);
      },
    }),
    reviewMarksExtension(),
    arrivalExtension({ insertEvent: INSERT_EVENT, fixEvent: CHECK_FIX_EVENT }),
    cursorWordExtension(),
  ]);
  useIconPreviewRefresh(view, mediaLoader);
  const langs = revision.sources.map((meta) => meta.lang);
  const otherLang = pickOtherLang(langs, source.lang);
  useLangShortcut(otherLang ? () => handleSelectTab(otherLang) : null); // 두 언어일 때만 Alt+L을 잡는다
  const isReadOnly = autosave.state === "readonly";
  const isMoveBlocked = isSwitching || isRevisionBusy || isFreezing; // 다른 언어로 옮기지 않는다 — 얼리는 잠금은 이 편집기의 것이라 거기까지 가지 못한다. 얼린 뒤에도 이 편집기가 내려갈 때까지(isFreezing)
  const isLocked = isReadOnly || isRestoring || isFreezing || autosave.isServerWriting; // 되돌린 뒤 다시 읽기 · 얼리기 · 의견 받기의 답을 기다리는 사이도 원문 · 고치는 단추가 함께 쉰다(까닭 띠는 읽기 전용일 때만)
  const { overview } = review;
  const keptFlow = keptFlows.offered;
  const round = overview ? review.round : revision.review.round; // 읽기 전에는 판이 준 요약으로
  const openCount = review.threads ? countOpen(review.threads) : (revision.review.open_counts[source.lang] ?? 0);

  let readOnlyReason: string | null = null;
  if (isReadOnly) {
    if (autosave.failure !== null) readOnlyReason = describeApiError(autosave.failure, t);
    else if (revisionState !== "draft") readOnlyReason = t("editor.readonly.not-draft", { state: t(`revision.state.${revisionState}`) });
    else readOnlyReason = t("editor.readonly.not-author", { name: source.author_name || source.author_login });
  }

  // 판이 새 원문으로 이 편집기를 새로 그리면(key의 version) isRestoring은 처음 값으로 돌아간다
  function reopenSource() {
    setIsRestoring(true);
    onReload();
  }

  // 되돌린 글이 앞 Word의 것이면 판의 들여오기(확인 목록 · 원래 Word · 확정)도 그것으로 돌아간다 — 판도 다시 읽는다
  function handleRestored() {
    reopenSource();
    if (imported) onRevisionChanged();
  }

  function handleSaved(savedText: string) {
    keptText.handleSaved(savedText);
    onSaved?.(savedText);
  }

  // 충돌 막대에서 내 글을 버리겠다고 확인했다 — 새 편집기에 남긴 글로 다시 내놓지 않는다
  function reopenDiscarding() {
    autosave.discard();
    onReload();
  }

  function readEditorText(): string {
    return view?.state.doc.toString() ?? "";
  }

  // 지금 여는 흐름도에 그리던 것 — 새 흐름도를 넣을 때는 원문에 없는 것을 내놓는다(고치던 흐름도가 사라졌으면 다시 열 길이 없다)
  function findKept(target: FlowTarget | null, openedView: EditorView): KeptFlow | null {
    const flows = keptFlows.read();
    if (target) return findKeptFlow(flows, target);
    return findLooseFlow(flows, { ids: preview.readBlocks().map(({ id }) => id), text: openedView.state.doc.toString() });
  }

  function showThreads() {
    setIsSideShown(true);
    side.showTab("threads");
  }

  // 원문의 칠한 글을 누르면 그 카드로 — 의견 칸이 보일 때만. 글을 고르는 중이면 그대로 둔다
  function handleSourceClick(event: MouseEvent<HTMLDivElement>) {
    if (!isThreadsShown || !(event.target instanceof Element) || !view?.state.selection.main.empty) return;
    review.selectMarked(readMarkedThreads(event.target));
  }

  // 얼리기 앞의 "의견 보기" — 이 언어에 남은 것이 있으면 여기서, 없으면 그 언어의 편집 화면으로
  function handleViewThreads(open: readonly ThreadView[]) {
    const [first] = open;
    const here = open.find((thread) => thread.lang === source.lang);
    if (!here && first) {
      onOpenThread(first.lang, first.id);
      return;
    }
    showThreads();
    review.reload(); // 얼리기가 새로 읽은 의견이다 — 이 칸의 목록은 그보다 낡았을 수 있다
    if (here) review.selectThread(here.id);
  }

  // 로그인이 끝나 저장이 401 — 지금 글을 이 탭에 남긴 뒤 로그인으로(돌아오면 남긴 글 막대가 보인다). 남기지 못하면 떠나지 않는다
  function handleSignInAgain(): boolean {
    if (!signInAgain || !keptText.keep(readEditorText())) return false;
    void signInAgain();
    return true;
  }

  async function prepareRestore(): Promise<RestorePreparation> {
    const saved = await autosave.flush();
    if (!saved.ok) return saved;
    return { ok: true, version: autosave.readVersion() ?? source.version };
  }

  // 친 글을 먼저 서버에 — 짝 줄은 저장된 글로 찾고(D25), 떠나는 편집기의 글을 잃지 않게. 못 보내면 까닭과 함께 머문다. 옮긴 뒤에는 바쁜 채로 둔다(이 편집기가 내려간다)
  async function runSwitch(move: () => Promise<void>) {
    if (isMoveBlocked) return;
    setIsSwitching(true);
    setSwitchFailure(null);
    const saved = await autosave.flush();
    if (!saved.ok) {
      stopSwitch(saved.failure);
      return;
    }
    try {
      await move();
    } catch (error) {
      stopSwitch(error);
    }
  }

  function stopSwitch(error: unknown) {
    releaseBar();
    setSwitchFailure({ error });
    setIsSwitching(false);
  }

  function readSpot(): CursorSpot {
    return view ? readCursorSpot(view) : { line: 0, top: 0 };
  }

  // 언어 탭 · Alt+L — 짝 보기는 저장 뒤 그 화면으로, 언어는 커서 줄의 짝 줄(서버)을 같은 높이로
  function handleSelectTab(target: LangTabTarget) {
    if (target === "pairs" || target === "report") {
      void runSwitch(async () => onOpenView(target));
      return;
    }
    if (view && !isMoveBlocked) holdCursorBar(view);
    void runSwitch(async () => {
      const spot = readSpot();
      const pair = await getPairLine(revisionId, source.lang, target, spot.line);
      onOpenSource(target, pair.line, spot.top);
    });
  }

  function handleAddLang(lang: DocLang) {
    void runSwitch(async () => {
      try {
        await addSource(revisionId, lang);
        const spot = readSpot();
        const pair = await getPairLine(revisionId, source.lang, lang, spot.line);
        await onLanguageAdded(lang, pair.line, spot.top);
      } catch (error) {
        // 화면의 판이 낡았다 — 규칙으로 거절했으면(이미 있음 · 남이 얼림 · 작성자가 바뀜) 서버가 앞서 있고, 답이 끊겼으면 이미 더해졌을 수 있다. 다시 읽어 탭을 서버와 맞춘다
        if (isAnswerLost(error) || (error instanceof ApiError && error.code !== null)) onRevisionChanged();
        throw error;
      }
    });
  }

  // 확인 목록의 줄 — 이 언어면 그 블록으로(미리보기가 아직 없으면 서버가 준 줄로), 다른 언어면 친 글을 저장하고 그 원문을 그 줄에서 연다. 원래 Word 칸은 커서를 따라온다
  function handleGoToCheck(place: { lang: DocLang; line: number }, id: string) {
    check.setCurrentId(id);
    if (place.lang !== source.lang) {
      void runSwitch(async () => onOpenSource(place.lang, place.line));
      return;
    }
    if (!view) return;
    goToPosition(view, preview.findLinePos(place.line) ?? view.state.doc.line(Math.min(place.line + 1, view.state.doc.lines)).from);
    view.focus();
  }

  // 보지 않은 글 — 다른 언어면(아직 안 열었거나 그 뒤 바뀌었다) 탭처럼 옮겨 가고, 이 언어면(다른 창에서 고쳤다) 저장된 글로 다시 연다
  function handleOpenUnseen(lang: DocLang) {
    if (lang === source.lang) onReload();
    else handleSelectTab(lang);
  }

  // 대조는 이 사람이 편집 화면에서 연 글로만 끝난다 — 열어 본 적 없는 언어는 0으로 보내 서버가 그 언어로 거절한다. 본 뒤에 남이 고쳤거나 새로 더한 언어도 같다
  async function prepareImportConfirm(): Promise<ConfirmPreparation> {
    const saved = await autosave.flush();
    if (!saved.ok) return saved;
    const seen = seenVersion.read();
    const versions = Object.fromEntries(revision.sources.map(({ lang }) => [lang, seen[lang] ?? 0]));
    return { ok: true, versions: { ...versions, [source.lang]: autosave.readVersion() ?? source.version } };
  }

  // 다시 들여오면 원문이 통째로 바뀐다 — 친 글을 먼저 저장해 앞 글과 함께 저장 기록에 남긴다
  async function handleReimport() {
    setReimportFailure(null);
    const saved = await autosave.flush();
    if (!saved.ok) setReimportFailure({ error: saved.failure });
    else setIsReimporting(true);
  }

  // 막힘 목록의 줄 — 이 언어면 지금 원문의 그 줄로, 다른 언어면 그 원문을 그 줄에서 열도록 부른 쪽에 맡긴다
  function handleSelectBlocker(blocker: FreezeBlocker) {
    if (blocker.code === "import_not_confirmed") {
      if (!isAwaitingCheck) onRevisionChanged(); // 화면이 아는 판이 낡았다
      flushSync(() => check.setOpen(true));
      checkBarRef.current?.focus();
      return;
    }
    if (blocker.lang !== source.lang) {
      onOpenSource(blocker.lang, blocker.line);
      return;
    }
    if (!view) return;
    goToPosition(view, view.state.doc.line(Math.min(blocker.line + 1, view.state.doc.lines)).from);
    view.focus();
  }

  // 미리보기 · 검사의 줄은 보인 미리보기 글 기준 — 그 뒤 친 글만큼 옮긴 자리로 간다
  function moveCursorIn(targetView: EditorView, line: number) {
    const pos = preview.findLinePos(line);
    if (pos === null) return;
    const whole = preview.readBlocks().find(({ kind, line_start: start, line_end: end }) => (kind === "table" || kind === "fence") && start <= line && line < end); // 표와 흐름도는 여러 줄이 한 덩이다
    goToPosition(targetView, pos, (whole && preview.findLinePos(whole.line_end - 1)) ?? pos);
    targetView.focus();
  }

  function moveCursorToLine(line: number) {
    if (view) moveCursorIn(view, line);
  }

  function moveCursorToText(spot: TextSpot): boolean {
    const pos = view && preview.findTextPos(spot);
    if (!view || pos === null) return false;
    goToPosition(view, pos);
    view.focus();
    return true;
  }

  // 읽기 전용은 사람의 입력만 막으므로(EditorState.readOnly) 서버 고침도 여기서 막는다 — 렌더 값이 아니라 편집기 상태로(답을 기다리는 사이 바뀐다). 한 번의 거래 = 한 번의 되돌리기
  function applyEdits(changes: ChangeSpec[], userEvent: string): boolean {
    if (!view || view.state.readOnly || changes.length === 0) return false;
    view.dispatch({ changes, userEvent });
    return true;
  }

  // 넣기 막대와 / 메뉴가 함께 쓴다 — slash는 / 메뉴에서 지울 "/…"
  // 커서가 제목에 있으면 그 제목의 번호를 켜고 끄고, 아니면 번호 없는 새 제목을 넣는다
  function handleUnnumbered() {
    if (!view || isLocked) return;
    if (!toggleHeadingNumber(view)) {
      dispatchInsertion(view, "heading", { level: 1 });
      toggleHeadingNumber(view);
    }
    view.focus();
  }

  function runInsert(targetView: EditorView, item: InsertItem, slash?: { from: number; to: number }) {
    if (targetView.state.readOnly) {
      setInsertNote({ kind: "readonly" });
      return;
    }
    setInsertNote(null);
    opening.cancel(); // 여는 중이던 표 · 흐름도가 이제 넣는 것 위에 뜨지 않게
    if (!DIALOG_KINDS.has(item.kind)) {
      dispatchInsertion(targetView, item.kind, { level: item.level, remove: slash });
      targetView.focus();
      return;
    }
    if (slash) targetView.dispatch({ changes: slash, userEvent: "delete" });
    if (item.kind === "table") opening.openTable(targetView);
    else if (item.kind === "flowchart") opening.openFlowchart(targetView);
    else if (item.kind === "link") openLinkPicker();
    else setDialog({ kind: item.kind === "image" ? "image" : "icon" });
  }

  // 새 문단은 저장이 표지를 달아야 가리킬 수 있다 — 저장을 시키고 창은 바로 연다. 목록은 새 미리보기를 따라 바뀌고, 저장하지 못했으면 이미 표지가 있는 곳만 보인다
  function openLinkPicker() {
    void autosave.flush();
    setDialog({ kind: "link" });
  }

  // 창을 먼저 거둔다(flushSync) — 모달이 열린 동안은 바깥이 inert라 원문 focus()가 먹지 않고, 닫히며 창이 연 단추로 포커스를 돌려준다
  function closeDialog() {
    if (dialog?.kind === "table" || dialog?.kind === "flowchart") dialog.target?.tracker.stop();
    flushSync(() => setDialog(null));
    view?.focus();
  }

  // 넣고 창을 닫는다 — 넣지 못했으면(읽기 전용 · 표가 바뀜) 창을 둔다
  function finishInsert(isInserted: boolean): boolean {
    if (isInserted) closeDialog();
    else setInsertNote({ kind: "readonly" });
    return isInserted;
  }

  function handleTableApply(markdown: string): boolean {
    if (!view || dialog?.kind !== "table") return false;
    const { target } = dialog;
    if (!target) return finishInsert(dispatchInsertion(view, "table", { payload: markdown }));
    const range = target.tracker.mapRange(target.from, target.to);
    if (!range) return false;
    return finishInsert(applyEdits([{ ...range, insert: markdown }], INSERT_EVENT));
  }

  // 고치던 흐름도면 그 줄만, 새것이면 커서 아래에 — 넣지 못하면(그 글이 바뀜 · 읽기 전용) 창이 까닭과 그린 글을 보인다
  function handleFlowApply(markdown: string): boolean {
    if (!view || dialog?.kind !== "flowchart") return false;
    const { target } = dialog;
    if (!target) {
      if (!dispatchInsertion(view, "flowchart", { payload: markdown })) return false;
    } else {
      const range = target.tracker.mapRange(target.from, target.to);
      if (!range) return false;
      const isSame = view.state.sliceDoc(range.from, range.to) === markdown; // 고친 것이 없으면 저장할 것도 만들지 않는다
      if (!isSame && !applyEdits([{ ...range, insert: markdown }], INSERT_EVENT)) return false;
    }
    closeDialog();
    return true;
  }

  function handleLinkPick(target: LinkTarget) {
    if (view) finishInsert(insertDocLink(view, target, (key) => MESSAGES[source.lang][key] ?? key)); // 원문에 남는 글이라 원문의 언어로
  }

  function handleIconPick(key: string) {
    if (view) finishInsert(dispatchInsertion(view, "icon", { payload: formatIconMarkdown(key) }));
  }

  function handleIconCreated(icon: IconEntry) {
    handleIconPick(icon.key);
  }

  function handleImageInsert(markdown: string) {
    if (view) finishInsert(dispatchInsertion(view, "image", { payload: markdown }));
  }

  function handleFix(issue: Issue) {
    applyEdits(preview.mapEdits(issue.fix), CHECK_FIX_EVENT);
  }

  // 끌었으면 포커스를 원문으로 — 되돌리기(Ctrl+Z)가 바로 듣는다. 커서는 옮기지 않는다: 이어서 치는 글이 구분 줄에 들어간다. 글쇠로 옮겼으면 이어 옮기게 경계에 둔다
  function handleResizeTable(table: TableWidths, shares: readonly number[] | null, isByKeys: boolean): Promise<boolean> {
    if (!isByKeys) view?.focus();
    return tableWidths.write(table, shares);
  }

  const compareHref = buildPreviousCompareHref(revision, source.lang);
  const menuItems: RevisionMenuItem[] = [
    ...(compareHref ? [{ testId: "compare-previous-menu", label: t("compare.previous", { rev: revision.previous?.rev ?? "-" }), href: compareHref }] : []),
    ...(overview?.actions.includes("open_round") ? [{ testId: "round-open-menu", label: t("review.ask"), onSelect: () => setRoundDialog({ round: null }) }] : []),
    ...(revision.reimport ? [{ testId: "reimport-menu", label: t("imports.reimport.menu"), onSelect: () => void handleReimport() }] : []),
    ...(imported?.actions.includes("delete_file") ? [{ testId: "original-delete-menu", label: t("imports.original.delete"), onSelect: () => setIsDeletingOriginal(true) }] : []),
  ];

  // 확정된 판은 고칠 것이 없고 EQUIS로 갈 차례다 — 판 단추를 머리 대신 지금 할 일 카드에 둔다(설계 S18)
  const isStepShown = revisionState === "frozen";
  const revisionButtons = (
    <>
      <PdfButton revisionId={revisionId} isDraft={revisionState === "draft"} flush={autosave.flush} look={isStepShown ? "full" : "short"} />
      <EquisOpenLink revision={revision} />
      <RevisionActions
        revision={revision}
        flush={autosave.flush}
        onChanged={onRevisionChanged}
        onOpenedNext={onOpenedNext}
        onSelectBlocker={handleSelectBlocker}
        onFreezing={setIsFreezing}
        onBusy={setIsRevisionBusy}
        isBlocked={isSwitching}
        onViewThreads={handleViewThreads}
        menuItems={menuItems}
      />
    </>
  );

  // 쓸 수 없는 판(확정된 판 · 다른 작성자의 글)에는 넣기 막대를 두지 않고 그 자리에 까닭을 적는다. 쓰던 판이 잠겼으면 막대는 쉬는 채로 두고 까닭은 아래에
  const shownNote = isReadOnly && insertNote?.kind === "uploading" ? ({ kind: "readonly" } as const) : insertNote; // 잠깐 잠긴 것이 아니면 다 올라가도 넣을 곳이 없다
  const readOnlyNote = readOnlyReason ? (
    <div className="flex flex-wrap items-center gap-2 text-sm text-ink-2">
      <Icon name="lock" className="text-ink-3" />
      <p data-testid="editor-readonly-reason">{readOnlyReason}</p>
      {/* 서버가 편집기 밖에서 잠근 뒤에도(남이 얼림 · 403) 친 글이 사라지지 않게 — 거절된 저장이 있으면 그 글이 서버에 없다 */}
      {autosave.failure !== null ? <CopyTextButton testId="editor-readonly-copy" readText={readEditorText} /> : null}
    </div>
  ) : null;

  return (
    // 창 높이에 맞춘 틀 — 머리 · 도구 줄 · 띠를 뺀 나머지가 두 칸이고, 두 칸 아래는 검사 알약 자리만큼 비운다(알약이 미리보기 끝 줄을 덮지 않게)
    <div className="flex h-[calc(100dvh-3rem)] min-h-[36rem] min-w-0 flex-col gap-3">
      <PageHeader
        testId="editor-header"
        crumbs={header.crumbs}
        title={header.title}
        meta={
          <>
            {header.meta}
            {round ? (
              <button type="button" data-testid="editor-round-chip" className="inline-flex hover:underline" onClick={showThreads}>
                <RoundChip round={round} />
              </button>
            ) : null}
            <LangTabs
              langs={langs}
              addable={revision.addable_langs}
              current={source.lang}
              busy={isMoveBlocked}
              openCounts={overview?.open_counts ?? revision.review.open_counts}
              onSelect={handleSelectTab}
              onAdd={handleAddLang}
            />
            {switchFailure ? (
              <span data-testid="lang-switch-error" role="alert" className="text-xs text-danger">
                {t("lang-tabs.switch-failed", { reason: describeApiError(switchFailure.error, t) })}
              </span>
            ) : null}
          </>
        }
        actions={
          <>
            <SaveStatus state={autosave.state} savedAt={autosave.savedAt} sourceUpdatedAt={source.updated_at} failure={autosave.failure} />
            <IconButton icon="clock" size="md" label={t("history.toggle")} tipSide="below" data-testid="history-toggle" aria-pressed={isHistoryOpen} onClick={() => setIsHistoryOpen((isOpen) => !isOpen)} />
            {isStepShown ? null : revisionButtons}
          </>
        }
      />
      {isStepShown ? (
        <NextStepCard revision={revision} onChecked={onRevisionChanged}>
          {revisionButtons}
        </NextStepCard>
      ) : null}
      {revisionState === "published" ? <PublishedBanner revision={revision} /> : null}
      {reimportFailure ? (
        <p data-testid="reimport-save-failed" role="alert" className="text-sm text-danger">
          {t("revision.action.save-failed", { reason: describeApiError(reimportFailure.error, t) })}
        </p>
      ) : null}
      {imported && isAwaitingCheck ? (
        <ImportCheckBar
          ref={checkBarRef}
          imported={imported}
          lang={source.lang}
          blocks={preview.isLoaded ? preview.blocks : null}
          isOpen={check.isOpen}
          onToggle={check.setOpen}
          currentId={check.currentId}
          onGo={handleGoToCheck}
          onOpenUnseen={handleOpenUnseen}
          prepareConfirm={prepareImportConfirm}
          onChanged={onRevisionChanged}
        />
      ) : null}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-y border-line py-2">
        {isWritable ? (
          <InsertToolbar
            disabled={isLocked || !view || isComparing}
            canInsertImages={source.can_write}
            onInsert={(item) => {
              if (view) runInsert(view, item);
            }}
            onUnnumbered={handleUnnumbered}
          />
        ) : (
          readOnlyNote
        )}
        {shownNote ? <InsertNote note={shownNote} /> : null}
        {opening.note ? <OpenNoteLine note={opening.note} /> : null}
        {tableWidths.failure ? (
          <span data-testid="table-widths-failed" role="status" className="text-xs text-danger">
            {t("table-widths.failed", { reason: describeApiError(tableWidths.failure, t) })}
          </span>
        ) : null}
        <div className="ml-auto flex flex-wrap items-center gap-2">
          {/* 끄면 오른쪽 칸을 숨기기만 한다 — 미리보기 계산 · 검사 · 표 자리는 계속 돌고, 쓰던 의견도 남는다 */}
          <IconButton icon="compare" size="md" label={t("review.side-toggle")} tipSide="left" data-testid="preview-toggle" aria-pressed={isSideShown} disabled={isComparing} onClick={() => setIsSideShown((isShown) => !isShown)} />
        </div>
      </div>
      {keptText.text !== null ? <KeptTextBanner text={keptText.text} olderCount={keptText.olderCount} onDiscard={keptText.discard} /> : null}
      {keptFlow ? <KeptFlowBanner flow={keptFlow} isReadOnly={isReadOnly} onDiscard={() => keptFlows.drop(keptFlow.origin)} /> : null}
      {autosave.state === "auth" ? <AuthBanner readText={readEditorText} onSignIn={signInAgain ? handleSignInAgain : null} /> : null}
      {autosave.state === "conflict" ? <ConflictBanner currentVersion={autosave.currentVersion} onReload={reopenDiscarding} readText={readEditorText} /> : null}
      {isWritable ? readOnlyNote : null}
      {/* 기록은 두 칸 위에 — 아래에 두면 창 높이에 맞춘 두 칸에 가려 누른 뒤 보이지 않는다 */}
      {isHistoryOpen ? (
        <HistoryPanel
          documentId={documentId}
          revisionId={revisionId}
          lang={source.lang}
          canRestore={source.can_write}
          prepareRestore={prepareRestore}
          onRestored={handleRestored}
          refreshKey={`${revisionState}-${source.version}`}
          previous={compareHref ? { rev: revision.previous?.rev ?? null, href: compareHref } : null}
        />
      ) : null}
      <div
        className={`relative mb-10 grid min-h-[16rem] flex-1 auto-rows-[minmax(0,1fr)] gap-4 ${isSideShown ? "lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]" : "grid-cols-1"}`}
      >
        <div className={`flex min-h-0 min-w-0 flex-col gap-2 ${isComparing ? "invisible [grid-area:1/1]" : ""}`}>
          {/* 오른쪽 칸 머리와 같은 높이 — 두 칸의 위 끝이 나란해야 굴림 맞춘 줄이 나란히 선다 */}
          {isSideShown ? <p className="flex h-7 items-center text-xs text-ink-3">{t(isWritable ? "editor.source" : "editor.source-read")}</p> : null}
          <div className="min-h-0 flex-1">
            <CodeMirrorPane
              initial={source.source}
              initialSelection={initialLine === undefined ? undefined : findLineStart(source.source, initialLine)}
              initialTop={initialTop}
              readOnly={isLocked}
              viewRef={setView}
              extraExtensions={insertExtensions}
              onClick={handleSourceClick}
            />
          </div>
        </div>
        <EditorSide
          isShown={isSideShown}
          isComparing={isComparing}
          side={side}
          review={review}
          openCount={openCount}
          imported={revision.imported}
          preview={preview}
          view={view}
          mediaLoader={mediaLoader}
          revisionId={revisionId}
          lang={source.lang}
          flush={autosave.flush}
          onSelectLine={moveCursorToLine}
          onSelectText={moveCursorToText}
          onOpenFlowchart={isLocked || !view ? null : (line) => opening.openFlowchartAt(view, line)}
          onResizeTable={isLocked || !view || isComparing ? null : handleResizeTable}
          onEditRound={() => setRoundDialog({ round: review.round })}
          onRevisionChanged={onRevisionChanged}
        />
        {isReadOnly && !isComparing ? <StateMark state={revisionState} isNew={isStateNew} /> : null}
      </div>
      {droppedWord ? <WordDropModal file={droppedWord} onClose={() => setDroppedWord(null)} /> : null}
      {isReimporting && revision.reimport ? <ReimportModal revisionId={revisionId} mode={revision.reimport} onClose={() => setIsReimporting(false)} /> : null}
      {isDeletingOriginal && imported?.actions.includes("delete_file") ? (
        <DeleteOriginalDialog importId={imported.import_id} isAwaitingCheck={isAwaitingCheck} onChanged={onRevisionChanged} onClose={() => setIsDeletingOriginal(false)} />
      ) : null}
      <CheckPill
        checks={preview.checks}
        canFix={!isLocked}
        onSelect={(issue) => moveCursorToLine(issue.line)}
        onFix={handleFix}
        onOpenView={revision.sources.length > 1 ? (view, blockId) => void runSwitch(async () => onOpenView(view, blockId)) : null}
      />
      {roundDialog && overview ? (
        <RoundDialog
          documentId={documentId}
          revisionId={revisionId}
          round={roundDialog.round}
          nextNo={(overview.rounds[0]?.no ?? 0) + 1}
          isMailOn={overview.is_mail_on}
          reviewUrl={overview.review_url}
          onChanged={review.placeRound}
          onRefused={review.reload}
          onClose={() => setRoundDialog(null)}
        />
      ) : null}
      {dialog?.kind === "table" ? <TableGridDialog target={dialog.target} onClose={closeDialog} onApply={handleTableApply} /> : null}
      {dialog?.kind === "flowchart" ? (
        <FlowDialog
          lang={source.lang}
          source={dialog.target}
          kept={dialog.kept}
          keeper={keptFlows}
          places={preview.places}
          onListPlaces={() => void autosave.flush()}
          onSignIn={signInAgain ? handleSignInAgain : null}
          onClose={closeDialog}
          onApply={handleFlowApply}
        />
      ) : null}
      {dialog?.kind === "image" ? <ImageDialog documentId={documentId} onInsert={handleImageInsert} onClose={closeDialog} /> : null}
      {dialog?.kind === "icon" ? (
        <IconPicker loader={mediaLoader} onPick={handleIconPick} onRegister={() => setDialog({ kind: "icon-register" })} onClose={closeDialog} />
      ) : null}
      {dialog?.kind === "link" ? <LinkPicker targets={preview.places.targets} onPick={handleLinkPick} onClose={closeDialog} /> : null}
      {dialog?.kind === "icon-register" ? <IconRegisterDialog onCreated={handleIconCreated} onClose={closeDialog} /> : null}
    </div>
  );
}
