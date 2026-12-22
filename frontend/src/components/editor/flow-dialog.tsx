// 흐름도 그리기 창(D50) — 왼쪽 그림(flow-canvas: 끌기 · 잇기 · 확대) · 오른쪽 고른 상자 칸(flow-inspector) · 위 도구 줄. 고친 그래프를 서버가 그리고(use-flow-drawing), 적용하면 서버가 쓴 글을 부르는 쪽이 그 줄에만 넣는다.
// 그래프 · 고른 것 · 되돌리기는 여기서 든다. 적용하지 못하면(그사이 원문이 바뀜 · 읽기 전용) 창과 그림을 둔 채 까닭과 그린 글 복사를 보이고, 고친 뒤 닫으면 한 번 묻는다.
"use client";

import dynamic from "next/dynamic";
import { useRef, useState } from "react";
import { flushSync } from "react-dom";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { Modal } from "@/components/ui/modal";
import { ApiError, describeApiError } from "@/lib/api";
import type { DocLang } from "@/lib/api-documents";
import { drawFlowchart, formatFlowchart, isTooBigToDraw, type FlowGraph, type FlowKind, type ParseFlowchartOut } from "@/lib/api-flowchart";
import type { Issue } from "@/lib/api-preview";
import {
  addBox,
  addNextBox,
  clearCells,
  connectBoxes,
  createBox,
  createBoxId,
  createHistory,
  createStarterGraph,
  deleteArrow,
  deleteBox,
  endTyping,
  findArrowIndex,
  FLOW_KINDS,
  insertBoxOnArrow,
  isPinned,
  moveBox,
  pinDrawnCells,
  recordEdit,
  redoEdit,
  setDirection,
  stepBox,
  undoEdit,
  updateArrow,
  updateBox,
  type DropSpot,
  type FlowHistory,
  type StepDirection,
} from "@/lib/flow-model";
import { useT, type Translate } from "@/lib/i18n";
import { MESSAGES } from "@/lib/i18n-messages";
import { useFlowDrawing } from "@/lib/use-flow-drawing";
import { useLeaveWarning } from "@/lib/use-leave-warning";
import { useMountFocus } from "@/lib/use-mount-focus";
import { useUndoKeys } from "@/lib/use-undo-keys";

import { CopyTextButton } from "./copy-text-button";
import type { FlowCanvasHandle, FlowCanvasProps } from "./flow-canvas";
import { FlowInspector, type FlowInspectorHandle } from "./flow-inspector";

const CANVAS_FRAME_CLASS = "flex h-full items-center justify-center rounded-md border border-line-2 px-8 text-sm";

/** 그림 칸을 받지 못했다 — 새로 배포한 뒤 열어 둔 화면에는 옛 조각이 서버에 없다. 던지면 편집 화면이 쓰던 글째 사라지므로 이 칸만 까닭을 보이고, 오른쪽 칸은 그대로 쓴다 */
function MissingCanvas() {
  const t = useT();
  return (
    <p data-testid="flow-canvas-missing" role="alert" className={`${CANVAS_FRAME_CLASS} text-warn`}>
      {t("flow.canvas-missing")}
    </p>
  );
}

// React Flow는 창을 열 때만 받는다 — 편집 화면을 여는 데 짐이 되지 않게
const FlowCanvas = dynamic<FlowCanvasProps>(
  () =>
    import("./flow-canvas").then(
      (module) => module.FlowCanvas,
      (error: unknown) => {
        console.warn("flowchart: the drawing area could not be loaded", { error: error instanceof Error ? error.name : typeof error });
        return MissingCanvas;
      },
    ),
  { ssr: false, loading: () => <div className={CANVAS_FRAME_CLASS} /> },
);

const STARTER_BOX_ID = "n2"; // 새 흐름도의 처리 상자 — 열면 여기부터 쓴다

interface Picked {
  boxId: string | null;
  arrow: number | null; // graph.arrows의 자리 — 고르면 boxId는 그 화살표가 나가는 상자
}

const NOTHING: Picked = { boxId: null, arrow: null };

type ApplyFailure =
  | { kind: "not-applied"; text: string } // 서버는 썼지만 원문에 넣지 못했다
  | { kind: "failed"; error: unknown; text: string | null };

interface FlowDialogProps {
  lang: DocLang; // 원문의 언어 — 새 흐름도의 첫 상자 글
  source: { markdown: string; parsed: ParseFlowchartOut } | null; // 고칠 흐름도, null = 새 흐름도
  onApply: (markdown: string) => boolean; // false = 창이 열린 동안 그 글이 바뀌었거나 읽기 전용이 되어 넣지 못했다
  onClose: () => void;
}

function buildStarter(lang: DocLang): FlowGraph {
  const texts = MESSAGES[lang]; // 화면 언어가 아니라 원문의 언어로
  return createStarterGraph({ start: texts["flow.starter.start"], process: texts["flow.starter.process"], end: texts["flow.starter.end"] });
}

// 고치던 블록이 흐름도가 아니게 됐으면 새 울타리로 써서 복사할 글을 남긴다 — 이것마저 못 쓰면 복사 단추만 빠진다(까닭은 이미 보인다)
async function writeForCopy(graph: FlowGraph, error: unknown): Promise<string | null> {
  if (!(error instanceof ApiError) || error.code !== "not_a_flowchart") return null;
  return formatFlowchart(graph, null).catch(() => null);
}

export function FlowDialog({ lang, source, onApply, onClose }: FlowDialogProps) {
  const t = useT();
  const [initial] = useState(() => (source ? source.parsed.graph : buildStarter(lang)));
  const [history, setHistory] = useState(() => createHistory(initial));
  const [picked, setPicked] = useState<Picked>(source ? NOTHING : { boxId: STARTER_BOX_ID, arrow: null });
  const [steppedId, setSteppedId] = useState<string | null>(null); // 글쇠로 옮긴 상자 — 새 그림이 오면 어디에 놓였는지 소리로 알린다
  const [isBusy, setIsBusy] = useState(false);
  const [failure, setFailure] = useState<ApplyFailure | null>(null);
  const [isAsking, setIsAsking] = useState(false); // 고친 것을 둔 채 닫으려 했다
  const canvas = useRef<FlowCanvasHandle | null>(null);
  const inspector = useRef<FlowInspectorHandle | null>(null);
  const isClosed = useRef(false); // 닫은 뒤에 온 답이 원문을 고치지 않게

  const graph = history.present;
  const isDirty = graph !== initial; // 되돌려 처음으로 오면 고친 것이 없다
  const { drawn, isPending, error: drawError, retry } = useFlowDrawing(graph, source?.parsed.drawing ?? null);
  // 되돌리면 고른 상자 · 화살표가 사라질 수 있다 — 있는 것만
  const box = graph.boxes.find(({ id }) => id === picked.boxId) ?? null;
  const arrowIndex = picked.arrow !== null && box !== null && graph.arrows[picked.arrow]?.source === box.id ? picked.arrow : null;
  const stepped = steppedId === null || isPending ? undefined : drawn?.drawing?.boxes.find(({ id }) => id === steppedId);

  useLeaveWarning(isDirty);
  // 글 칸에 친 글은 그 칸의 되돌리기(브라우저)에 맡긴다. 친 것이 없으면 이 창의 것이다 — 상자를 더하면 포커스가 글 칸으로 가는데, 바로 누른 Ctrl+Z는 그 상자를 거두려는 것이다
  useUndoKeys((action, isInField) => {
    if (isBusy) return true; // 보낸 그림이 답을 기다린다 — 브라우저도 되돌리지 않게 글쇠를 삼킨다
    const next = action === "undo" ? undoEdit(history) : redoEdit(history);
    if (isInField && (history.mergeKey !== null || next === history)) return false;
    if (next !== history) showHistory(next);
    return true;
  });
  useMountFocus(() => {
    if (!source) inspector.current?.focusText({ isReplacing: true });
  });

  function showHistory(next: FlowHistory) {
    setHistory(next);
    setSteppedId(null);
    setFailure(null);
    setIsAsking(false);
  }

  /** 고침 하나 = 되돌리기 한 번. mergeKey가 같으면(한 칸에 이어 친 글) 앞 고침에 붙는다 */
  function edit(next: FlowGraph, nextPicked: Picked, mergeKey: string | null = null) {
    showHistory(recordEdit(history, next, mergeKey));
    setPicked(nextPicked);
  }

  // 다른 것을 고르면 이어 친 글이 끊긴다 — 돌아와 다시 친 글은 따로 되돌린다
  function pick(next: Picked) {
    setPicked(next);
    if (next.boxId !== picked.boxId || next.arrow !== picked.arrow) setHistory(endTyping);
  }

  // 새 상자는 고른 채로 글부터 — 칸이 그 상자로 바뀐 뒤에 포커스를 준다
  function addAndWrite(add: (id: string) => FlowGraph) {
    const id = createBoxId(history);
    flushSync(() => edit(add(id), { boxId: id, arrow: null }));
    inspector.current?.focusText();
  }

  function removeArrow(index: number) {
    edit(deleteArrow(graph, index), { boxId: graph.arrows[index].source, arrow: null });
  }

  function removeBox(id: string) {
    canvas.current?.focusPane();
    edit(deleteBox(graph, id), NOTHING);
  }

  // 이미 이어져 있으면 그 화살표를 고르기만 한다
  function connect(source: string, target: string, isWriting: boolean) {
    const next = connectBoxes(graph, source, target);
    const arrow = findArrowIndex(next, source, target);
    flushSync(() => edit(next, { boxId: source, arrow }));
    if (isWriting && arrow !== null) inspector.current?.focusArrow(arrow);
  }

  function handleMove(id: string, spot: DropSpot): boolean {
    const next = moveBox(graph, drawn, id, spot);
    if (next === graph) return false;
    edit(next, { boxId: id, arrow: null });
    return true;
  }

  function handleStep(id: string, direction: StepDirection) {
    const next = stepBox(graph, drawn, id, direction);
    if (next === graph) return;
    edit(next, { boxId: id, arrow: null });
    setSteppedId(id);
  }

  function pickArrow(index: number) {
    pick({ boxId: graph.arrows[index].source, arrow: index });
  }

  // 목록에서 고르기 · 상자 두 번 누름 · Enter — 그 상자의 글 칸으로
  function writeText(id: string) {
    flushSync(() => pick({ boxId: id, arrow: null }));
    inspector.current?.focusText();
  }

  async function handleApply() {
    let sent = graph;
    setIsBusy(true);
    setFailure(null);
    setIsAsking(false);
    try {
      // 지금 그래프의 그림을 받은 뒤에만 쓴다 — 너무 커서 그리지 못하는 흐름도를 넣으면 다시 열 수 없고, 자동으로 놓인 칸도 그 그림에서 읽는다
      const current = drawn?.graph === graph ? drawn : { graph, drawing: (await drawFlowchart(graph)).drawing };
      sent = pinDrawnCells(graph, current);
      const markdown = await formatFlowchart(sent, source?.markdown ?? null);
      if (!isClosed.current && !onApply(markdown)) setFailure({ kind: "not-applied", text: markdown });
    } catch (error) {
      setFailure({ kind: "failed", error, text: await writeForCopy(sent, error) });
    } finally {
      setIsBusy(false);
    }
  }

  function leave() {
    isClosed.current = true;
    onClose();
  }

  // 한 번만 묻는다 — 물은 뒤 또 닫으려 하면 닫는다(브라우저도 두 번째 Escape는 막지 못하게 한다)
  function handleClose() {
    if (isDirty && !isAsking) setIsAsking(true);
    else leave();
  }

  const footer = isAsking ? (
    <>
      <p data-testid="flow-unsaved" role="alert" className="mr-auto self-center text-sm">
        {t("flow.unsaved")}
      </p>
      <Button data-testid="flow-stay" autoFocus onClick={() => setIsAsking(false)}>
        {t("flow.unsaved-stay")}
      </Button>
      <Button data-testid="flow-leave" onClick={leave}>
        {t("flow.unsaved-leave")}
      </Button>
    </>
  ) : (
    <>
      <Button data-testid="flow-cancel" onClick={handleClose}>
        {t("common.cancel")}
      </Button>
      <Button variant="primary" data-testid="flow-apply" disabled={isBusy || graph.boxes.length === 0 || isTooBigToDraw(drawError)} aria-busy={isBusy} onClick={() => void handleApply()}>
        {t("flow.apply")}
      </Button>
    </>
  );

  return (
    <Modal title={t(source ? "flow.title-edit" : "flow.title-new")} onClose={handleClose} testId="flow-dialog" size="full" footer={footer}>
      {/* 적용을 기다리는 동안은 고치지 못한다 — 답이 오면 창이 닫혀 그 사이 고친 것이 사라진다 */}
      <div inert={isBusy} className="flex h-full min-h-0 flex-col gap-2.5">
        <FlowToolbar
          canUndo={history.past.length > 0}
          canRedo={history.future.length > 0}
          canArrange={isPinned(graph)}
          onAdd={(kind) => addAndWrite((id) => addBox(graph, createBox(id, kind)))}
          onUndo={() => showHistory(undoEdit(history))}
          onRedo={() => showHistory(redoEdit(history))}
          onArrange={() => edit(clearCells(graph), picked)}
        />
        {source ? <LostLines issues={source.parsed.issues} /> : null}
        {failure || drawError !== null ? <FlowProblem failure={failure} drawError={drawError} isDrawn={drawn !== null} onDrawAgain={retry} /> : null}
        <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)_18.75rem] grid-rows-[minmax(0,1fr)] gap-3">
          {/* 그림 칸을 받는 동안에도 오른쪽 칸이 제자리에 있게 자리를 먼저 잡는다 */}
          <div className="min-h-0 min-w-0">
            <FlowCanvas
              handleRef={canvas}
              graph={graph}
              drawn={drawn}
              isPending={isPending}
              boxId={box?.id ?? null}
              arrowIndex={arrowIndex}
              onSelectBox={(id) => pick({ boxId: id, arrow: null })}
              onSelectArrow={pickArrow}
              onMove={handleMove}
              onStep={handleStep}
              onConnect={(from, to) => connect(from, to, graph.boxes.some(({ id, kind }) => id === from && kind === "decision"))} // 판단의 답은 바로 적게
              onDeleteBox={removeBox}
              onDeleteArrow={removeArrow}
              onEditText={writeText}
            />
          </div>
          <FlowInspector
            handleRef={inspector}
            graph={graph}
            boxId={box?.id ?? null}
            arrowIndex={arrowIndex}
            onSelectBox={writeText}
            onSelectArrow={pickArrow}
            onUpdateBox={(patch) => {
              if (box) edit(updateBox(graph, box.id, patch), { boxId: box.id, arrow: arrowIndex }, patch.text === undefined ? null : `text:${box.id}`);
            }}
            onUpdateArrow={(index, patch) => edit(updateArrow(graph, index, patch), { boxId: graph.arrows[index].source, arrow: index }, patch.text === undefined ? null : `arrow:${index}`)}
            onInsertOnArrow={(index) => addAndWrite((id) => insertBoxOnArrow(graph, drawn, index, createBox(id, "process")))}
            onDeleteArrow={(index) => {
              flushSync(() => removeArrow(index));
              inspector.current?.focusText(); // 누른 단추가 줄째 사라진다
            }}
            onAddNext={() => {
              if (box) addAndWrite((id) => addNextBox(graph, drawn, box.id, createBox(id, "process")));
            }}
            onConnect={(target) => {
              if (box) connect(box.id, target, true);
            }}
            onDeleteBox={() => {
              if (box) removeBox(box.id);
            }}
            onDirection={(direction) => edit(setDirection(graph, direction), picked)}
            onReturn={() => {
              if (box) canvas.current?.focusBox(box.id);
            }}
          />
        </div>
        <p role="status" className="sr-only">
          {stepped ? t("flow.moved", { row: stepped.row, col: stepped.col }) : null}
        </p>
      </div>
    </Modal>
  );
}

interface FlowToolbarProps {
  canUndo: boolean;
  canRedo: boolean;
  canArrange: boolean; // 사람이 자리를 정한 상자가 있을 때만 — 없으면 이미 자동 배치다
  onAdd: (kind: FlowKind) => void;
  onUndo: () => void;
  onRedo: () => void;
  onArrange: () => void;
}

function FlowToolbar({ canUndo, canRedo, canArrange, onAdd, onUndo, onRedo, onArrange }: FlowToolbarProps) {
  const t = useT();
  return (
    <div role="group" aria-label={t("flow.toolbar")} className="flex flex-wrap items-center gap-1.5">
      {FLOW_KINDS.map((kind) => (
        <Button key={kind} data-testid={`flow-add-${kind}`} className="gap-1.5" title={t("flow.add", { kind: t(`flow.kind.${kind}`) })} onClick={() => onAdd(kind)}>
          <Icon name={`flow-${kind}`} />
          {t(`flow.kind.${kind}`)}
        </Button>
      ))}
      <span aria-hidden="true" className="mx-1 h-5 w-px bg-line-2" />
      <Button data-testid="flow-auto-layout" disabled={!canArrange} onClick={onArrange}>
        {t("flow.auto-layout")}
      </Button>
      <Button data-testid="flow-undo" disabled={!canUndo} onClick={onUndo}>
        {t("flow.undo")}
      </Button>
      <Button data-testid="flow-redo" disabled={!canRedo} onClick={onRedo}>
        {t("flow.redo")}
      </Button>
    </div>
  );
}

/** 읽지 못한 줄 — 그래프에 없으니 적용하면 사라진다. 상자를 하나도 못 읽었으면 뒤엣줄은 이슈도 없이 버려지므로 블록 전체가 바뀐다고 알린다 */
function LostLines({ issues }: { issues: readonly Issue[] }) {
  const t = useT();
  const lines = issues.filter(({ code }) => code === "flowchart_syntax");
  const isUnread = issues.some(({ code }) => code === "flowchart_empty");
  if (lines.length === 0 && !isUnread) return null;
  return (
    <div data-testid="flow-lost-lines" role="alert" className="border-l-2 border-warn bg-sunken px-3 py-2 text-sm">
      <p>{t(isUnread ? "flow.lost-all" : "flow.lost-lines")}</p>
      {lines.length > 0 ? (
        <ul className="mt-1 max-h-16 overflow-auto font-mono text-xs text-ink-2">
          {lines.map(({ line, args }) => (
            <li key={line} className="[overflow-wrap:anywhere]">
              {args.text}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

interface FlowProblemProps {
  failure: ApplyFailure | null;
  drawError: unknown;
  isDrawn: boolean; // 앞의 그림이라도 보인다
  onDrawAgain: () => void;
}

function describeProblem({ failure, drawError, isDrawn }: FlowProblemProps, t: Translate): string {
  if (failure?.kind === "not-applied") return t("flow.not-applied");
  const error = failure ? failure.error : drawError;
  if (isTooBigToDraw(error)) return t("flow.too-big");
  const reason = describeApiError(error, t);
  if (failure) return t("flow.apply-failed", { reason });
  return t(isDrawn ? "flow.draw-failed" : "flow.draw-none", { reason });
}

function FlowProblem(props: FlowProblemProps) {
  const t = useT();
  const { failure, drawError, onDrawAgain } = props;
  const text = failure?.text ?? null;
  const canDrawAgain = drawError !== null && !(drawError instanceof ApiError && drawError.code !== null); // 규칙으로 거절한 그래프는 다시 청해도 같은 답이다
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <p data-testid="flow-error" role="alert" className="text-danger">
        {describeProblem(props, t)}
      </p>
      {canDrawAgain ? (
        <Button size="sm" data-testid="flow-draw-again" onClick={onDrawAgain}>
          {t("flow.draw-again")}
        </Button>
      ) : null}
      {text !== null ? <CopyTextButton testId="flow-copy" size="sm" label={t("flow.copy")} readText={() => text} /> : null}
    </div>
  );
}
