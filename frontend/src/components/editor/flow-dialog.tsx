// 흐름도 그리기 창(D50 · S15) — 왼쪽 상자 셋(flow-palette) · 가운데 그림(flow-canvas: 끌기 · 잇기 · 그 자리에서 쓰기 · 확대) · 오른쪽 고른 상자 칸(flow-inspector), 되돌리기 · 적용은 머리에. 고친 그래프를 서버가 그리고(use-flow-drawing), 적용하면 서버가 쓴 글을 부르는 쪽이 그 줄에만 넣는다.
// 그래프 · 고른 것 · 되돌리기는 여기서 든다. 적용하지 못하면(그사이 원문이 바뀜 · 읽기 전용 · 로그인 끝 · 끊김) 창과 그림을 둔 채 까닭과 그린 글 복사를 보이고, 고친 뒤 닫으면 한 번 묻는다.
// 고칠 때마다 이 탭에 남긴다(kept-flow) — 로그인이 끝나 떠나거나 새로 고친 뒤 같은 흐름도를 열면 이어서 그릴지 먼저 묻고, 그사이 원문이 바뀌었으면 알리고 덮기 전에 또 묻는다.
"use client";

import dynamic from "next/dynamic";
import { useRef, useState } from "react";
import { flushSync } from "react-dom";

import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { Menu } from "@/components/ui/menu";
import { Modal } from "@/components/ui/modal";
import { ApiError } from "@/lib/api";
import type { DocLang } from "@/lib/api-documents";
import { drawFlowchart, formatFlowchart, isTooBigToDraw, type FlowGraph, type ParseFlowchartOut } from "@/lib/api-flowchart";
import {
  addBox,
  addBoxAt,
  addBoxBeside,
  addBranchAt,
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
  insertBoxOnArrow,
  isPinned,
  moveBox,
  pinDrawnCells,
  recordEdit,
  redoEdit,
  rewireArrow,
  setDirection,
  stepBox,
  undoEdit,
  updateArrow,
  updateBox,
  type DropSpot,
  type FlowHistory,
  type StepDirection,
} from "@/lib/flow-model";
import { describeFlowchart } from "@/lib/flow-outline";
import { useT } from "@/lib/i18n";
import { MESSAGES } from "@/lib/i18n-messages";
import { compareKept, type FlowOrigin, type KeptFlow } from "@/lib/kept-flow";
import type { LinkPlaces } from "@/lib/link-model";
import { useFlowDrawing } from "@/lib/use-flow-drawing";
import type { FlowKeeper } from "@/lib/use-kept-flows";
import { useLeaveWarning } from "@/lib/use-leave-warning";
import { useMountFocus } from "@/lib/use-mount-focus";
import { useUndoKeys } from "@/lib/use-undo-keys";

import type { FlowCanvasHandle, FlowCanvasProps } from "./flow-canvas";
import { FlowInspector, type FlowInspectorHandle } from "./flow-inspector";
import { FlowProblem, KeptOffer, LostLines, type ApplyFailure } from "./flow-notices";
import { FlowPalette } from "./flow-palette";
import { LinkPicker } from "./link-picker";

const WAITING_CLASS = "group-data-offered/kept:opacity-60"; // 그리던 것을 어떻게 할지 정하기 전에는 눌러도 먹지 않는다 — 그림은 견줄 수 있게 보인다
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

type Question = "leave" | "overwrite"; // 고친 것을 둔 채 닫으려 했다 · 그사이 바뀐 원문을 덮으려 했다

interface FlowDialogProps {
  lang: DocLang; // 원문의 언어 — 새 흐름도의 첫 상자 글
  source: { id: string | null; markdown: string; parsed: ParseFlowchartOut } | null; // 고칠 흐름도, null = 새 흐름도
  kept: KeptFlow | null; // 이 흐름도에 그리던 것 — 이어서 그릴지 먼저 묻는다
  keeper: FlowKeeper;
  places: LinkPlaces; // 상자의 링크가 갈 수 있는 곳
  onListPlaces: () => void; // 링크를 고르러 간다 — 방금 쓴 문단에도 표지가 붙게 저장을 시킨다
  onSignIn: (() => boolean) | null; // 원문의 글을 남기고 로그인하러 간다, 떠나지 못하면 false. 로그인이 없는 dev 모드는 null
  onApply: (markdown: string) => boolean; // false = 창이 열린 동안 그 글이 바뀌었거나 읽기 전용이 되어 넣지 못했다
  onClose: () => void;
}

function buildStarter(lang: DocLang): FlowGraph {
  const texts = MESSAGES[lang]; // 화면 언어가 아니라 원문의 언어로
  return createStarterGraph({ start: texts["flow.starter.start"], process: texts["flow.starter.process"], end: texts["flow.starter.end"] });
}

// 고치던 블록이 흐름도가 아니게 됐으면 새 울타리로 써서 원문에 붙일 수 있는 글을 남긴다 — 이것마저 못 쓰면 상자 · 화살표 목록을 복사하게 된다(까닭은 이미 보인다)
async function writeForCopy(graph: FlowGraph, error: unknown): Promise<string | null> {
  if (!(error instanceof ApiError) || error.code !== "not_a_flowchart") return null;
  return formatFlowchart(graph, null).catch(() => null);
}

export function FlowDialog({ lang, source, kept, keeper, places, onListPlaces, onSignIn, onApply, onClose }: FlowDialogProps) {
  const t = useT();
  const [initial] = useState(() => (source ? source.parsed.graph : buildStarter(lang)));
  const [history, setHistory] = useState(() => createHistory(initial));
  const [picked, setPicked] = useState<Picked>(source ? NOTHING : { boxId: STARTER_BOX_ID, arrow: null });
  const [askedId, setAskedId] = useState<string | null>(null); // 그림 위에서 글을 쓰기로 한 상자 — 방금 더했으면 새 그림이 온 뒤에 칸이 열린다
  const [steppedId, setSteppedId] = useState<string | null>(null); // 글쇠로 옮긴 상자 — 새 그림이 오면 어디에 놓였는지 소리로 알린다
  const [linkingId, setLinkingId] = useState<string | null>(null); // 링크를 고르는 창이 열린 상자
  const [isBusy, setIsBusy] = useState(false);
  const [failure, setFailure] = useState<ApplyFailure | null>(null);
  const [question, setQuestion] = useState<Question | null>(null);
  const [keptAnswer, setKeptAnswer] = useState<"resume" | "discard" | null>(null);
  const canvas = useRef<FlowCanvasHandle | null>(null);
  const inspector = useRef<FlowInspectorHandle | null>(null);
  const resumeButton = useRef<HTMLButtonElement | null>(null);
  const content = useRef<HTMLDivElement | null>(null); // 화면을 떠나면 null
  const isClosed = useRef(false); // 닫은 뒤에 온 답이 원문을 고치지 않게

  const offered = keptAnswer === null ? kept : null;
  const resumed = keptAnswer === "resume" ? kept : null;
  // 남길 때 적는 것은 그리기를 시작한 글이다 — 이어 그려도 그사이 바뀐 원문을 본 것이 되지 않게 지난번 것을 그대로
  const origin: FlowOrigin = resumed?.origin ?? { id: source?.id ?? null, markdown: source?.markdown ?? null };
  const isLocked = isBusy || offered !== null; // 보낸 그림의 답을 기다린다 · 그리던 것을 어떻게 할지 먼저 정한다

  const graph = history.present;
  const isDirty = graph !== initial; // 되돌려 처음으로 오면 고친 것이 없다
  const { drawn, issues, isPending, error: drawError, retry } = useFlowDrawing(graph, source?.parsed ?? null, history.mergeKey !== null);
  // 되돌리면 고른 상자 · 화살표가 사라질 수 있다 — 있는 것만
  const box = graph.boxes.find(({ id }) => id === picked.boxId) ?? null;
  const arrowIndex = picked.arrow !== null && box !== null && graph.arrows[picked.arrow]?.source === box.id ? picked.arrow : null;
  const writingId = askedId !== null && askedId === box?.id ? askedId : null;
  const stepped = steppedId === null || isPending ? undefined : drawn?.drawing?.boxes.find(({ id }) => id === steppedId);

  useLeaveWarning(isDirty);
  // 글 칸에 친 글은 그 칸의 되돌리기(브라우저)에 맡긴다. 친 것이 없으면 이 창의 것이다 — 상자를 더하면 포커스가 글 칸으로 가는데, 바로 누른 Ctrl+Z는 그 상자를 거두려는 것이다
  useUndoKeys((action, isInField) => {
    if (linkingId !== null) return false; // 고르는 창의 찾기 칸에서 친 것이다
    if (isLocked) return true; // 브라우저도 되돌리지 않게 글쇠를 삼킨다
    const next = action === "undo" ? undoEdit(history) : redoEdit(history);
    if (isInField && (history.mergeKey !== null || next === history)) return false;
    if (next !== history) showHistory(next);
    return true;
  });
  useMountFocus(() => {
    if (offered) resumeButton.current?.focus();
    else if (!source) inspector.current?.focusText({ isReplacing: true });
  });

  function showHistory(next: FlowHistory) {
    setHistory(next);
    setSteppedId(null);
    setFailure(null);
    setQuestion(null);
    if (next.present === initial) keeper.drop(origin); // 처음으로 되돌아왔다 — 남길 것이 없다
    else keeper.keep({ origin, graph: next.present });
  }

  // 그리던 것은 지금 원문의 그림에서 고친 것이 아니다 — 되돌리기로 원문의 것에 닿지 않는다(닫으면 원문은 그대로다)
  function resumeKept({ graph: keptGraph }: KeptFlow) {
    flushSync(() => {
      setKeptAnswer("resume");
      setHistory(createHistory(keptGraph));
      setPicked(NOTHING);
    });
    canvas.current?.focusPane();
  }

  function discardKept({ origin: keptOrigin }: KeptFlow) {
    keeper.drop(keptOrigin);
    flushSync(() => setKeptAnswer("discard"));
    if (source) canvas.current?.focusPane();
    else inspector.current?.focusText({ isReplacing: true });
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
    const id = createBoxId(history, initial);
    flushSync(() => edit(add(id), { boxId: id, arrow: null }));
    inspector.current?.focusText();
  }

  // 그림 위에서 더한 상자 — 글은 그 자리에서 쓴다. 바뀐 것이 없으면(놓을 수 없는 자리) 아무것도 고르지 않는다
  function addAndWriteThere(add: (id: string) => FlowGraph) {
    const id = createBoxId(history, initial);
    const next = add(id);
    if (next === graph) return;
    edit(next, { boxId: id, arrow: null });
    setAskedId(id);
  }

  function typeBox(id: string, text: string) {
    edit(updateBox(graph, id, { text }), { boxId: id, arrow: arrowIndex }, `text:${id}`);
  }

  function typeArrow(index: number, text: string) {
    edit(updateArrow(graph, index, { text }), { boxId: graph.arrows[index].source, arrow: index }, `arrow:${index}`);
  }

  function openLinks(id: string) {
    onListPlaces();
    setLinkingId(id);
  }

  // 창을 먼저 거둔 뒤 포커스를 — 고르기 앞의 단추는 링크가 생기며 다른 모양으로 바뀐다
  function linkBox(id: string, link: string) {
    flushSync(() => {
      edit(updateBox(graph, id, { link }), { boxId: id, arrow: arrowIndex });
      setLinkingId(null);
    });
    inspector.current?.focusLink();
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
    setQuestion(null);
    try {
      // 지금 그래프의 그림을 받은 뒤에만 쓴다 — 너무 커서 그리지 못하는 흐름도를 넣으면 다시 열 수 없고, 자동으로 놓인 칸도 그 그림에서 읽는다
      const current = drawn?.graph === graph ? drawn : { graph, drawing: (await drawFlowchart(graph)).drawing };
      sent = pinDrawnCells(graph, current);
      const markdown = await formatFlowchart(sent, source?.markdown ?? null);
      if (isClosed.current || content.current === null) return; // 닫았거나 화면을 떠났다 — 남긴 그림도 그대로 둔다
      if (onApply(markdown)) keeper.drop(origin);
      else setFailure({ kind: "not-applied", text: markdown });
    } catch (error) {
      setFailure({ kind: "failed", error, text: await writeForCopy(sent, error) });
    } finally {
      setIsBusy(false);
    }
  }

  function handleApplyClick() {
    if (resumed && compareKept(resumed, source) === "changed") setQuestion("overwrite");
    else void handleApply();
  }

  function leave() {
    isClosed.current = true;
    if (isDirty) keeper.drop(origin); // 버리기로 했다 — 고치지 않았으면 아직 정하지 않은 "그리던 것"이 남아 있을 수 있다
    onClose();
  }

  // 한 번만 묻는다 — 물은 뒤 또 닫으려 하면 닫는다(브라우저도 두 번째 Escape는 막지 못하게 한다)
  function handleClose() {
    if (isDirty && question !== "leave") setQuestion("leave");
    else leave();
  }

  // 그린 것은 고칠 때마다 남기지만, 저장소가 막혔으면 남지 않았다 — 그때는 떠나지 않는다
  function handleSignIn(): boolean {
    return (!isDirty || keeper.keep({ origin, graph })) && onSignIn !== null && onSignIn();
  }

  const actions = (
    <div className="flex items-center gap-1.5">
      <FlowToolbar
        isInert={isLocked}
        canUndo={history.past.length > 0}
        canRedo={history.future.length > 0}
        canArrange={isPinned(graph)}
        onUndo={() => showHistory(undoEdit(history))}
        onRedo={() => showHistory(redoEdit(history))}
        onArrange={() => edit(clearCells(graph), picked)}
      />
      <Button data-testid="flow-cancel" onClick={handleClose}>
        {t("common.cancel")}
      </Button>
      <Button variant="primary" data-testid="flow-apply" disabled={isLocked || question !== null || graph.boxes.length === 0 || isTooBigToDraw(drawError)} aria-busy={isBusy} onClick={handleApplyClick}>
        {t("flow.apply")}
      </Button>
    </div>
  );
  const footer =
    question === null ? undefined : (
      <FooterQuestion
        key={question}
        {...QUESTIONS[question]}
        onStay={() => setQuestion(null)}
        onGo={() => {
          if (question === "leave") leave();
          else void handleApply();
        }}
      />
    );

  return (
    <Modal title={t(source ? "flow.title-edit" : "flow.title-new")} onClose={handleClose} testId="flow-dialog" size="full" isFlush actions={actions} footer={footer}>
      <div ref={content} data-offered={offered ? "" : undefined} className="group/kept flex h-full min-h-0 flex-col">
        <div className="flex flex-col gap-2.5 px-4 not-empty:py-3">
          {offered ? <KeptOffer relation={compareKept(offered, source)} resumeRef={resumeButton} onResume={() => resumeKept(offered)} onDiscard={() => discardKept(offered)} /> : null}
          {source ? <LostLines issues={source.parsed.issues} /> : null}
          {failure || drawError !== null ? (
            <FlowProblem
              failure={failure}
              drawError={drawError}
              isDrawn={drawn !== null}
              readOutline={failure || isDirty ? () => describeFlowchart(graph, t) : null}
              onDrawAgain={retry}
              onSignIn={onSignIn && handleSignIn}
            />
          ) : null}
        </div>
        {/* 적용을 기다리는 동안은 고치지 못한다 — 답이 오면 창이 닫혀 그 사이 고친 것이 사라진다 */}
        <div inert={isLocked} className={`grid min-h-0 flex-1 grid-cols-[8.5rem_minmax(0,1fr)_18.75rem] grid-rows-[minmax(0,1fr)] ${WAITING_CLASS}`}>
          <FlowPalette onAdd={(kind) => addAndWrite((id) => addBox(graph, createBox(id, kind)))} />
          {/* 그림 칸을 받는 동안에도 오른쪽 칸이 제자리에 있게 자리를 먼저 잡는다 */}
          <div className="min-h-0 min-w-0">
            <FlowCanvas
              handleRef={canvas}
              graph={graph}
              drawn={drawn}
              issues={issues}
              isPending={isPending}
              boxId={box?.id ?? null}
              arrowIndex={arrowIndex}
              writingId={writingId}
              answers={[MESSAGES[lang]["flow.answer.yes"], MESSAGES[lang]["flow.answer.no"]]} // 원문의 언어로
              onSelectBox={(id) => pick({ boxId: id, arrow: null })}
              onSelectArrow={pickArrow}
              onMove={handleMove}
              onStep={handleStep}
              onConnect={(from, to) => connect(from, to, false)} // 고른 화살표 곁에 답 · 글 도구가 뜬다
              onConnectNew={(from, spot) => addAndWriteThere((id) => addBranchAt(graph, drawn, from, createBox(id, "process"), spot))}
              onAddAt={(kind, spot) => addAndWriteThere((id) => addBoxAt(graph, drawn, createBox(id, kind), spot))}
              onAddBeside={(from, side) => addAndWriteThere((id) => addBoxBeside(graph, drawn, from, side, createBox(id, "process")))}
              onRewire={(index, end, id) => {
                const next = rewireArrow(graph, index, end, id);
                if (next !== graph) edit(next, { boxId: next.arrows[index].source, arrow: index });
              }}
              onDeleteBox={removeBox}
              onDeleteArrow={removeArrow}
              onWrite={(id) => {
                if (id !== null) pick({ boxId: id, arrow: null });
                setAskedId(id);
              }}
              onTypeBox={typeBox}
              onChangeKind={(id, kind) => edit(updateBox(graph, id, { kind }), { boxId: id, arrow: arrowIndex })}
              onLink={openLinks}
              onTypeArrow={typeArrow}
              onInsertOnArrow={(index) => addAndWriteThere((id) => insertBoxOnArrow(graph, drawn, index, createBox(id, "process")))}
            />
          </div>
          <FlowInspector
            handleRef={inspector}
            graph={graph}
            places={places}
            boxId={box?.id ?? null}
            arrowIndex={arrowIndex}
            onSelectBox={writeText}
            onSelectArrow={pickArrow}
            onUpdateBox={(patch) => {
              if (box) edit(updateBox(graph, box.id, patch), { boxId: box.id, arrow: arrowIndex }, patch.text === undefined ? null : `text:${box.id}`);
            }}
            onLink={() => {
              if (box) openLinks(box.id);
            }}
            onUpdateArrow={(index, patch) => {
              if (patch.text === undefined) edit(updateArrow(graph, index, patch), { boxId: graph.arrows[index].source, arrow: index });
              else typeArrow(index, patch.text);
            }}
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
        {linkingId !== null ? <LinkPicker targets={places.targets} onPick={({ id }) => linkBox(linkingId, id)} onClose={() => setLinkingId(null)} /> : null}
      </div>
    </Modal>
  );
}

const QUESTIONS: Readonly<Record<Question, Omit<FooterQuestionProps, "onStay" | "onGo">>> = {
  leave: { testId: "flow-unsaved", textKey: "flow.unsaved", stay: { testId: "flow-stay", labelKey: "flow.unsaved-stay" }, go: { testId: "flow-leave", labelKey: "flow.unsaved-leave" } },
  overwrite: {
    testId: "flow-overwrite",
    textKey: "flow.overwrite",
    stay: { testId: "flow-overwrite-stay", labelKey: "flow.unsaved-stay" },
    go: { testId: "flow-overwrite-apply", labelKey: "flow.overwrite-apply" },
  },
};

interface FooterQuestionProps {
  testId: string;
  textKey: string;
  stay: { testId: string; labelKey: string };
  go: { testId: string; labelKey: string };
  onStay: () => void;
  onGo: () => void;
}

/** 창 아래의 물음 — 포커스는 그만두는 쪽에(누르던 Enter로 지나치지 않게) */
function FooterQuestion({ testId, textKey, stay, go, onStay, onGo }: FooterQuestionProps) {
  const t = useT();
  return (
    <>
      <p data-testid={testId} role="alert" className="mr-auto self-center text-sm">
        {t(textKey)}
      </p>
      <Button data-testid={stay.testId} autoFocus onClick={onStay}>
        {t(stay.labelKey)}
      </Button>
      <Button data-testid={go.testId} onClick={onGo}>
        {t(go.labelKey)}
      </Button>
    </>
  );
}

interface FlowToolbarProps {
  isInert: boolean;
  canUndo: boolean;
  canRedo: boolean;
  canArrange: boolean; // 사람이 자리를 정한 상자가 있을 때만 — 없으면 이미 자동 배치다
  onUndo: () => void;
  onRedo: () => void;
  onArrange: () => void;
}

const SHORTCUTS = ["double", "enter", "tab", "arrows", "delete", "undo", "wheel", "plus", "empty"] as const;

function FlowToolbar({ isInert, canUndo, canRedo, canArrange, onUndo, onRedo, onArrange }: FlowToolbarProps) {
  const t = useT();
  return (
    <div role="group" aria-label={t("flow.toolbar")} inert={isInert} className={`mr-2 flex items-center gap-1.5 ${WAITING_CLASS}`}>
      <Button data-testid="flow-undo" className="w-8.5 px-0" title={t("flow.undo")} aria-label={t("flow.undo")} disabled={!canUndo} onClick={onUndo}>
        <Icon name="undo" />
      </Button>
      <Button data-testid="flow-redo" className="w-8.5 px-0" title={t("flow.redo")} aria-label={t("flow.redo")} disabled={!canRedo} onClick={onRedo}>
        <Icon name="redo" />
      </Button>
      <Button data-testid="flow-auto-layout" disabled={!canArrange} onClick={onArrange}>
        {t("flow.auto-layout")}
      </Button>
      <Menu
        testId="flow-shortcuts-menu"
        label={t("flow.shortcuts")}
        align="end"
        panelClassName="w-96 p-3"
        trigger={(props) => (
          <Button {...props} variant="ghost" data-testid="flow-shortcuts">
            {t("flow.shortcuts")}
          </Button>
        )}
      >
        <dl className="grid grid-cols-[8.5rem_minmax(0,1fr)] gap-x-3 gap-y-1.5 text-xs">
          {SHORTCUTS.map((key) => (
            <div key={key} className="contents">
              <dt className="font-medium">{t(`flow.shortcut.${key}`)}</dt>
              <dd className="text-ink-2">{t(`flow.shortcut.${key}.does`)}</dd>
            </div>
          ))}
        </dl>
      </Menu>
    </div>
  );
}
