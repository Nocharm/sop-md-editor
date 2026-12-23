// 흐름도 그림 칸 — 서버가 준 상자 자리 · 선 · 글 줄을 그대로 그린다. 끌기 · 변에서 끌어 잇기 · 확대만 React Flow에 맡기고, 자동 선 · 화살표 키 옮기기 · 지우기 글쇠는 끈다(글쇠는 여기서 받아 칸 단위로).
// 고치는 일은 그림 위에서 다 된다(설계 S15): 변의 +는 누르면 새 상자, 끌면 잇기 · 빈 곳에 놓으면 거기 새 상자 · 두 번 누르면 그 자리에서 글 쓰기 · 고른 상자 곁의 도구 · 고른 화살표의 답과 양 끝 끌기.
// React Flow를 들이는 파일은 여기 하나다 — 창을 열 때만 받고(flow-dialog의 next/dynamic), 막히면 이 파일만 바꾼다.
"use client";

import "@xyflow/react/style.css";

import {
  Background,
  ConnectionLineType,
  ConnectionMode,
  Handle,
  NodeToolbar,
  Position,
  ReactFlow,
  useConnection,
  useNodes,
  useReactFlow,
  useViewport,
  useViewportStore,
  ViewportPortal,
  type FinalConnectionState,
  type Node,
  type NodeProps,
  type NodeTypes,
  type ReactFlowInstance,
} from "@xyflow/react";
import { createContext, useContext, useId, useImperativeHandle, useMemo, useState, type DragEvent, type FocusEvent, type KeyboardEvent, type MouseEvent, type PointerEvent, type Ref } from "react";

import { Icon } from "@/components/ui/icons";

import type { FlowDrawing, FlowDrawnBox, FlowGraph, FlowKind, FlowPoint, FlowRect } from "@/lib/api-flowchart";
import type { Issue } from "@/lib/api-preview";
import { buildStraightArrow, computeStartView, findArrowMiddle, findCenter, findDropSpot, findToolsSide, hasPoint, MAX_ZOOM, measureDropMark, MIN_ZOOM, START_ZOOM, TOOLS_OFFSET } from "@/lib/flow-geometry";
import { FLOW_KINDS, matchDrawnArrow, MAX_FLOW_TEXT_LENGTH, type DrawnFlow, type DropSpot, type FlowSide, type StepDirection } from "@/lib/flow-model";
import { useT } from "@/lib/i18n";
import { useFlowReveal } from "@/lib/use-flow-reveal";

import { ArrowTools, FlowChecklist, TOOL_CLASS, ZoomPill } from "./flow-canvas-parts";
import { FLOW_KIND_TYPE } from "./flow-palette";

const STROKE = 0.7; // pt — 서버 그림(svg.py STROKE)과 같은 굵기
const PICKED_STROKE = 1.6; // pt — 고른 상자 · 화살표
const HIT_WIDTH = 12; // pt — 가는 선을 누를 수 있는 폭
const HANDLE_SIZE = 14; // pt — 변의 + 단추(size-3.5)
const HANDLE_GAP = 13; // pt — 상자의 변에서 + 가운데까지. 줄이면 상자를 옮기려다 선을 끌고, 늘리면 옆 상자에 닿는다
const END_RADIUS = 4; // pt — 고른 화살표 끝의 손잡이
const DRAG_THRESHOLD = 4; // px — 이보다 덜 움직이면 누름이다
const CONNECT_RADIUS = 14; // pt — 변의 점에 붙는 거리. 상자 안 어디에 놓아도 이어지므로 작게
const NO_EDGES: never[] = []; // 선은 React Flow의 것이 아니라 서버가 준 꺾은선으로 그린다

// at은 변의 가운데(폭 · 높이에 대한 몫), out은 바깥쪽
const SIDES = [
  { side: "top", position: Position.Top, at: [0.5, 0], out: [0, -1] },
  { side: "right", position: Position.Right, at: [1, 0.5], out: [1, 0] },
  { side: "bottom", position: Position.Bottom, at: [0.5, 1], out: [0, 1] },
  { side: "left", position: Position.Left, at: [0, 0.5], out: [-1, 0] },
] as const;

const SIDE_POSITION: Readonly<Record<FlowSide, Position>> = { top: Position.Top, right: Position.Right, bottom: Position.Bottom, left: Position.Left };

const STEP_KEYS: Readonly<Record<string, StepDirection | undefined>> = { ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right" };

export interface FlowCanvasHandle {
  focusBox: (id: string) => void;
  focusPane: () => void; // 포커스를 쥔 상자를 지우기 앞에 — 포커스가 페이지로 떨어지지 않게
}

export interface FlowCanvasProps {
  handleRef: Ref<FlowCanvasHandle>;
  graph: FlowGraph;
  drawn: DrawnFlow | null; // 보이는 그림 — 새 그림을 기다리는 동안은 graph보다 앞의 것
  isPending: boolean;
  boxId: string | null;
  arrowIndex: number | null; // 고른 화살표(graph.arrows의 자리)
  onSelectBox: (id: string | null) => void;
  onSelectArrow: (index: number) => void;
  onMove: (id: string, spot: DropSpot) => boolean; // 거짓이면 제자리 — 끈 상자를 바로 돌려놓는다
  onStep: (id: string, direction: StepDirection) => void;
  onConnect: (source: string, target: string) => void;
  onDeleteBox: (id: string) => void;
  onDeleteArrow: (index: number) => void;
  answers: readonly string[]; // 판단의 답 — 원문의 언어로
  issues: readonly Issue[]; // 보이는 그림의 검사(서버)
  writingId: string | null; // 그 자리에서 글을 쓰는 상자
  onWrite: (id: string | null) => void; // 그 자리에서 쓰기 시작 · 끝
  onTypeBox: (id: string, text: string) => void;
  onChangeKind: (id: string, kind: FlowKind) => void;
  onLink: (id: string) => void; // 상자의 링크를 고르는 창을 연다
  onAddBeside: (id: string, side: FlowSide) => void;
  onAddAt: (kind: FlowKind, spot: DropSpot) => void; // 팔레트에서 끌어 놓았거나 빈 곳을 두 번 눌렀다
  onConnectNew: (source: string, spot: DropSpot) => void; // 선을 빈 곳에 놓았다 — 거기에 새 상자
  onRewire: (index: number, end: ArrowEnd, id: string) => void;
  onTypeArrow: (index: number, text: string) => void;
  onInsertOnArrow: (index: number) => void;
}

type ArrowEnd = "source" | "target";
const FIRST_SPOT: DropSpot = { row: 1, col: 1, isNewRow: false, isNewCol: false };

function readDraggedKind(event: DragEvent): FlowKind | null {
  const kind = event.dataTransfer.getData(FLOW_KIND_TYPE);
  return FLOW_KINDS.find((each) => each === kind) ?? null;
}

function readBoxId(target: EventTarget): string | null {
  const box = target instanceof Element ? target.closest<HTMLElement>(".react-flow__node") : null;
  return box?.dataset.id ?? null;
}

export function FlowCanvas(props: FlowCanvasProps) {
  const { handleRef, graph, drawn, isPending, arrowIndex, issues, onSelectBox, onStep, onDeleteBox, onDeleteArrow, onWrite, onAddAt } = props;
  const t = useT();
  const hintId = useId();
  const [pane, setPane] = useState<HTMLDivElement | null>(null);
  let note: string | null = null;
  if (graph.boxes.length === 0) note = t("flow.canvas-empty");
  else if (!drawn?.drawing && isPending) note = t("flow.drawing");

  useImperativeHandle(
    handleRef,
    () => ({
      focusBox(id) {
        const boxes = pane?.querySelectorAll<HTMLElement>(".react-flow__node") ?? [];
        [...boxes].find((box) => box.dataset.id === id)?.focus({ preventScroll: true }); // 보이는 곳으로 옮기는 것은 useFlowReveal
      },
      focusPane: () => pane?.focus({ preventScroll: true }),
    }),
    [pane],
  );

  // 상자에 포커스가 가면 고른 것이다 — Tab으로 고르고, 누르면 브라우저가 포커스를 준다
  function handleFocus(event: FocusEvent<HTMLDivElement>) {
    const id = readBoxId(event.target);
    if (id !== null) onSelectBox(id);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.target instanceof HTMLTextAreaElement || event.target instanceof HTMLInputElement || event.target instanceof HTMLButtonElement) return; // 글을 쓰는 중이거나 도구 단추 위다
    const id = readBoxId(event.target);
    const isDelete = event.key === "Delete" || event.key === "Backspace";
    const direction = STEP_KEYS[event.key];
    if (id !== null && direction) onStep(id, direction);
    else if (id !== null && isDelete) onDeleteBox(id);
    else if (id !== null && (event.key === "Enter" || event.key === "F2")) onWrite(id);
    else if (event.target === pane && isDelete && arrowIndex !== null) onDeleteArrow(arrowIndex); // 선을 누르면 포커스는 칸에 있다
    else return;
    event.preventDefault();
  }

  return (
    <div
      ref={setPane}
      role="group"
      aria-label={t("flow.canvas")}
      aria-busy={isPending}
      data-testid="flow-canvas"
      tabIndex={-1}
      onFocus={handleFocus}
      onKeyDown={handleKeyDown}
      // 상자가 하나도 없으면 그림이 없다 — 끌어 온 첫 상자를 여기서 받는다
      onDragOver={(event) => {
        if (event.dataTransfer.types.includes(FLOW_KIND_TYPE)) event.preventDefault();
      }}
      onDrop={(event) => {
        const kind = drawn?.drawing && graph.boxes.length > 0 ? null : readDraggedKind(event);
        if (kind) onAddAt(kind, FIRST_SPOT);
      }}
      className="relative h-full min-h-0 min-w-0 overflow-hidden bg-surface"
    >
      <p id={hintId} className="sr-only">
        {t("flow.canvas-hint")}
      </p>
      {pane && drawn?.drawing ? (
        <div className="absolute inset-0">
          <FlowSurface {...props} pane={pane} hintId={hintId} drawing={drawn.drawing} drawnGraph={drawn.graph} />
        </div>
      ) : null}
      {graph.boxes.length > 0 ? <FlowChecklist graph={graph} issues={issues} onSelectBox={onSelectBox} /> : null}
      {note ? (
        <p data-testid="flow-canvas-note" className="pointer-events-none absolute inset-0 flex items-center justify-center text-sm text-ink-3">
          {note}
        </p>
      ) : null}
    </div>
  );
}

type BoxNodeData = { box: FlowDrawnBox; fontSize: number; isPicked: boolean; writing: string | null; busy: string; labels: readonly FlowRect[] }; // interface는 React Flow의 Record 제약에 맞지 않는다
type BoxNode = Node<BoxNodeData, "flow-box">;

function toPath(points: readonly FlowPoint[]): string {
  return `M${points.map(([x, y]) => `${x} ${y}`).join("L")}`;
}

function findNearSide(box: FlowDrawnBox, [x, y]: FlowPoint): FlowSide {
  const gaps: [FlowSide, number][] = [["top", y - box.y], ["right", box.x + box.w - x], ["bottom", box.y + box.h - y], ["left", x - box.x]];
  return gaps.reduce((near, gap) => (Math.abs(gap[1]) < Math.abs(near[1]) ? gap : near))[0];
}

/** +를 두지 않는 변들("top left") — 화살표가 들어오거나 글이 달린 화살표가 나가는 쪽. 화살촉과 답 글을 가리고, 그 화살표에 할 일은 화살표를 누르면 뜨는 도구에 있다 */
function findBusySides(box: FlowDrawnBox, drawing: FlowDrawing, drawnGraph: FlowGraph): string {
  const sides = drawing.arrows.flatMap(({ points: [start], head: [tip], label }, index) => {
    const arrow = drawnGraph.arrows[index];
    return [
      ...(arrow?.target === box.id && tip ? [findNearSide(box, tip)] : []),
      ...(arrow?.source === box.id && start && label ? [findNearSide(box, start)] : []),
    ];
  });
  return [...new Set(sides)].join(" ");
}

function BoxShape({ kind, w, h, isPicked }: { kind: FlowKind; w: number; h: number; isPicked: boolean }) {
  const paint = {
    fill: "var(--surface)",
    stroke: isPicked ? "var(--accent)" : "currentColor",
    strokeWidth: isPicked ? PICKED_STROKE : STROKE,
  };
  if (kind === "decision") return <path d={`${toPath([[w / 2, 0], [w, h / 2], [w / 2, h], [0, h / 2]])}Z`} {...paint} />;
  return <rect width={w} height={h} rx={kind === "terminal" ? Math.min(h / 2, 14) : 0} {...paint} />; // 모서리는 서버 그림(svg.py)과 같게
}

type NodeActions = Pick<FlowCanvasProps, "onWrite" | "onTypeBox" | "onChangeKind" | "onLink" | "onAddBeside" | "onDeleteBox">;
/** 상자 하나하나는 React Flow가 그린다 — 처리기를 자료(data)에 실으면 부를 때마다 모든 상자가 다시 그려져 따로 건넨다 */
const Actions = createContext<NodeActions | null>(null);

function BoxNodeView({ data: { box, fontSize, isPicked, writing, busy, labels } }: NodeProps<BoxNode>) {
  const t = useT();
  const actions = useContext(Actions);
  return (
    <>
      <svg aria-hidden="true" width={box.w} height={box.h} fontSize={fontSize} fill="currentColor" className="block overflow-visible">
        <BoxShape kind={box.kind} w={box.w} h={box.h} isPicked={isPicked} />
        {writing === null
          ? box.lines.map(({ v, x, y }, index) => (
              <text key={index} x={x - box.x} y={y - box.y} textAnchor="middle">
                {v}
              </text>
            ))
          : null}
        {box.mark.length > 0 ? <path data-testid={`flow-link-mark-${box.id}`} d={box.mark.map((line) => toPath(line.map(([x, y]) => [x - box.x, y - box.y]))).join("")} fill="none" stroke="currentColor" strokeWidth={STROKE} /> : null}
      </svg>
      {writing === null ? null : <BoxWriter key={box.id} box={box} fontSize={fontSize} text={writing} />}
      {actions && writing === null
        ? SIDES.filter(({ side }) => !busy.includes(side)).map(({ side, position }) => (
            <Handle
              key={side}
              id={side}
              type="source" // 느슨한 잇기(ConnectionMode.Loose)라 어느 변에서든 나가고 들어온다
              position={position}
              data-testid={`flow-handle-${box.id}-${side}`}
              title={t("flow.side-add")}
              onClick={(event) => {
                event.stopPropagation(); // 상자를 고르는 누름이 아니다
                actions.onAddBeside(box.id, side);
              }}
              // before는 상자와 + 사이의 틈을 덮는다 — 그 틈을 지날 때 +가 사라지지 않게
              className={`flex size-3.5 items-center justify-center rounded-full border-accent bg-surface text-accent before:absolute before:-inset-1.5 before:content-[''] hover:bg-accent hover:text-on-accent ${SIDE_SHIFT[side]} ${isPicked ? "" : "opacity-0 group-hover:opacity-100"}`}
            >
              <Icon name="plus" className="pointer-events-none size-2" />
            </Handle>
          ))
        : null}
      {actions && isPicked && writing === null ? <BoxTools box={box} labels={labels} actions={actions} /> : null}
    </>
  );
}

const SIDE_SHIFT: Record<FlowSide, string> = { top: "-translate-y-[13px]", right: "translate-x-[13px]", bottom: "translate-y-[13px]", left: "-translate-x-[13px]" }; // HANDLE_GAP

/** 상자 안에서 바로 쓴다 — Enter는 끝내기, Shift+Enter는 줄바꿈, Esc는 처음 글로. 크기와 줄 나눔은 친 뒤 서버가 다시 정한다 */
function BoxWriter({ box, fontSize, text }: { box: FlowDrawnBox; fontSize: number; text: string }) {
  const t = useT();
  const actions = useContext(Actions);
  const [first] = useState(text);
  if (!actions) return null;
  return (
    <span className={`absolute inset-0 flex items-center justify-center ${box.kind === "decision" ? "px-[22%]" : "px-1.5"}`}>
      <textarea
        autoFocus
        rows={1}
        data-testid="flow-box-writer"
        aria-label={t("flow.box-text")}
        value={text}
        maxLength={MAX_FLOW_TEXT_LENGTH}
        style={{ fontSize }}
        onFocus={(event) => event.target.select()}
        onBlur={() => actions.onWrite(null)}
        onChange={(event) => actions.onTypeBox(box.id, event.target.value)}
        onKeyDown={(event) => {
          if (event.nativeEvent.isComposing) return; // 한글을 만드는 중의 Enter
          if (event.key === "Escape") {
            event.preventDefault(); // 창을 닫는 Esc가 되지 않게
            actions.onTypeBox(box.id, first);
          } else if (event.key !== "Enter" || event.shiftKey) return;
          event.preventDefault();
          event.currentTarget.closest<HTMLElement>(".react-flow__node")?.focus(); // 포커스가 떠나면 쓰기가 끝난다(onBlur) — 상자에 남아 글쇠로 이어서 고친다
        }}
        className="nodrag nopan nowheel field-sizing-content max-h-full w-full resize-none bg-transparent text-center leading-tight outline-none!"
      />
    </span>
  );
}

/** 고른 상자 곁의 도구 — 종류 셋 · 글 쓰기 · 문서 안 링크 · 지우기. 다른 상자와 화살표 글(labels)을 덮지 않는 쪽에 뜬다(findToolsSide) */
function BoxTools({ box, labels, actions }: { box: FlowDrawnBox; labels: readonly FlowRect[]; actions: NodeActions }) {
  const t = useT();
  const view = useViewport();
  const [width, height] = [useViewportStore((pane) => pane.width), useViewportStore((pane) => pane.height)];
  const rects = new Map(useNodes<BoxNode>().map(({ id, position, data }) => [id, { ...position, w: data.box.w, h: data.box.h }])); // 끄는 동안의 자리까지
  const mine = rects.get(box.id) ?? box;
  rects.delete(box.id);
  const side = findToolsSide(mine, [...rects.values()], labels, view, { width, height });
  return (
    <NodeToolbar isVisible position={SIDE_POSITION[side]} offset={TOOLS_OFFSET}>
      <div data-testid="flow-box-tools" role="group" aria-label={t("flow.box-tools")} className="nodrag nopan flex items-center gap-0.5 rounded-md border border-line-2 bg-surface p-1 shadow-md">
        {FLOW_KINDS.map((kind) => (
          <button key={kind} type="button" data-testid={`flow-tool-${kind}`} title={t(`flow.kind.${kind}`)} aria-label={t(`flow.kind.${kind}`)} aria-pressed={box.kind === kind} onClick={() => actions.onChangeKind(box.id, kind)} className={TOOL_CLASS}>
            <Icon name={`flow-${kind}`} />
          </button>
        ))}
        <span aria-hidden="true" className="mx-0.5 h-5 w-px bg-line-2" />
        <button type="button" data-testid="flow-tool-write" title={t("flow.tool-write")} aria-label={t("flow.tool-write")} onClick={() => actions.onWrite(box.id)} className={TOOL_CLASS}>
          <Icon name="edit" />
        </button>
        <button type="button" data-testid="flow-tool-link" title={t("insert.link")} aria-label={t("insert.link")} aria-pressed={box.link !== null} onClick={() => actions.onLink(box.id)} className={TOOL_CLASS}>
          <Icon name="link" />
        </button>
        <button type="button" data-testid="flow-tool-delete" title={t("flow.box-delete")} aria-label={t("flow.box-delete")} onClick={() => actions.onDeleteBox(box.id)} className={TOOL_CLASS}>
          <Icon name="trash" />
        </button>
      </div>
    </NodeToolbar>
  );
}

const NODE_TYPES: NodeTypes = { "flow-box": BoxNodeView };

interface Drag {
  id: string;
  x: number; // 끈 상자의 왼쪽 위
  y: number;
  drawing: FlowDrawing; // 끌던 때의 그림 — 새 그림이 오면 그 자리를 따른다
  isDropped: boolean; // 놓았고 새 그림을 기다린다 — 놓은 자리에 그대로 둔다
}

interface FlowSurfaceProps extends FlowCanvasProps {
  pane: HTMLDivElement;
  hintId: string;
  drawing: FlowDrawing;
  drawnGraph: FlowGraph;
}

function FlowSurface({
  pane,
  hintId,
  drawing,
  drawnGraph,
  graph,
  isPending,
  boxId,
  arrowIndex,
  answers,
  writingId,
  onSelectBox,
  onSelectArrow,
  onMove,
  onConnect,
  onConnectNew,
  onAddAt,
  onRewire,
  onTypeArrow,
  onInsertOnArrow,
  onDeleteArrow,
  onWrite,
  onTypeBox,
  onChangeKind,
  onLink,
  onAddBeside,
  onDeleteBox,
}: FlowSurfaceProps) {
  const t = useT();
  const [isRewiring, setIsRewiring] = useState(false); // 화살표 끝을 끄는 동안 — 그 곁의 도구를 거둔다
  const [aim, setAim] = useState<DropSpot | null>(null); // 팔레트에서 끌어 온 상자가 놓일 자리
  const actions: NodeActions = { onWrite, onTypeBox, onChangeKind, onLink, onAddBeside, onDeleteBox };
  const [view, setView] = useState<ReactFlowInstance<BoxNode> | null>(null);
  const [startView] = useState(() => computeStartView(drawing, { width: pane.clientWidth, height: pane.clientHeight }));
  const [drag, setDrag] = useState<Drag | null>(null);
  const held = drag && drag.drawing === drawing && (!drag.isDropped || isPending) ? drag : null;
  useFlowReveal(view, pane, drawing.boxes.find(({ id }) => id === boxId) ?? null);

  // 지운 상자는 새 그림을 기다리지 않고 거둔다
  const boxes = useMemo(() => {
    const ids = new Set(graph.boxes.map(({ id }) => id));
    return drawing.boxes.filter(({ id }) => ids.has(id));
  }, [graph.boxes, drawing]);

  const toolsId = arrowIndex === null ? boxId : null; // 화살표를 골랐으면 그 상자의 도구와 +는 거둔다 — 화살표의 것과 겹친다
  const texts = useMemo(() => new Map(graph.boxes.map((box) => [box.id, box.text])), [graph.boxes]);
  const nodes = useMemo(
    () => {
      const labels = drawing.arrows.flatMap(({ label }) => label ?? []);
      return boxes.map((box): BoxNode => {
        const { id, kind, row, col, x, y, w, h, lines } = box;
        const text = lines.map(({ v }) => v).join("").trim() || t("flow.no-text");
        const attributes = {
          "data-testid": `flow-box-${id}`,
          "data-kind": kind,
          "data-row": row,
          "data-col": col,
          "data-picked": id === boxId ? "" : undefined,
          "aria-roledescription": t("flow.box"),
          "aria-describedby": hintId,
        };
        return {
          id,
          type: "flow-box",
          position: { x, y },
          // 크기 · 잇기 점의 자리를 함께 준다 — 서버 값 그대로 쓰고, 재기를 기다리지 않는다
          width: w,
          height: h,
          measured: { width: w, height: h },
          handles: SIDES.map(({ side, position, at, out }) => ({
            id: side,
            type: "source",
            position,
            x: w * at[0] + out[0] * HANDLE_GAP - HANDLE_SIZE / 2,
            y: h * at[1] + out[1] * HANDLE_GAP - HANDLE_SIZE / 2,
            width: HANDLE_SIZE,
            height: HANDLE_SIZE,
          })),
          data: { box, fontSize: drawing.size, isPicked: id === toolsId, busy: findBusySides(box, drawing, drawnGraph), writing: id === writingId ? (texts.get(id) ?? "") : null, labels },
          zIndex: id === toolsId ? 3 : 0, // 고른 상자의 +가 화살표 글(층 2)에 가리지 않게
          className: "group outline-none!", // 포커스가 온 상자는 늘 고른 상자라 굵은 테두리가 이미 말한다
          ariaLabel: t("flow.box-label", { kind: t(`flow.kind.${kind}`), text, row, col }),
          domAttributes: attributes,
        };
      });
    },
    [boxes, drawing, drawnGraph, boxId, toolsId, writingId, texts, hintId, t],
  );
  const heldNodes = held ? nodes.map((node) => (node.id === held.id ? { ...node, position: { x: held.x, y: held.y }, zIndex: 3 } : node)) : nodes;

  const ariaLabelConfig = useMemo(
    () => ({
      "node.a11yDescription.default": t("flow.canvas-hint"),
      "edge.a11yDescription.default": "", // React Flow의 선은 쓰지 않는다
    }),
    [t],
  );

  function handleDrag(_event: unknown, { id, position }: BoxNode) {
    setDrag({ id, ...position, drawing, isDropped: false });
  }

  function handleDrop(_event: unknown, { id, position }: BoxNode) {
    const box = boxes.find((other) => other.id === id);
    const isMoved = box !== undefined && onMove(id, findDropSpot(drawing, findCenter({ ...box, ...position })));
    setDrag(isMoved ? { id, ...position, drawing, isDropped: true } : null);
  }

  // 변의 +가 아니라 상자 안 어디에 놓아도 잇는다 — +는 작아 맞히기 어렵다. 빈 곳이면 거기에 새 상자를 만들어 잇는다
  function handleConnectEnd(_event: unknown, { fromNode, toNode, to }: FinalConnectionState) {
    if (!fromNode || !to) return;
    const target = boxes.find((box) => hasPoint(box, [to.x, to.y]))?.id ?? toNode?.id;
    if (target === undefined) onConnectNew(fromNode.id, findDropSpot(drawing, [to.x, to.y]));
    else if (target !== fromNode.id) onConnect(fromNode.id, target);
  }

  function readSpot(event: { clientX: number; clientY: number }): DropSpot | null {
    const at = view?.screenToFlowPosition({ x: event.clientX, y: event.clientY });
    return at ? findDropSpot(drawing, [at.x, at.y]) : null;
  }

  function handleDragOver(event: DragEvent) {
    if (!event.dataTransfer.types.includes(FLOW_KIND_TYPE)) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
    const spot = readSpot(event);
    if (JSON.stringify(spot) !== JSON.stringify(aim)) setAim(spot);
  }

  function handleDropKind(event: DragEvent) {
    const [kind, spot] = [readDraggedKind(event), readSpot(event)];
    setAim(null);
    if (!kind || !spot) return;
    event.preventDefault();
    onAddAt(kind, spot);
  }

  function handlePaneClick(event: MouseEvent) {
    const spot = event.detail === 2 ? readSpot(event) : null;
    if (spot) onAddAt("process", spot);
    else onSelectBox(null);
  }

  // 고른 화살표가 보이는 그림의 몇째 선인가 — 새 그림을 기다리는 동안은 아직 없을 수 있다
  const pickedLine = arrowIndex === null ? undefined : drawing.arrows.find((_, drawnIndex) => matchDrawnArrow(graph, drawnGraph, drawnIndex) === arrowIndex);
  const pickedArrow = arrowIndex === null ? undefined : graph.arrows[arrowIndex];

  return (
    <Actions value={actions}>
    <ReactFlow<BoxNode>
      nodes={heldNodes}
      edges={NO_EDGES}
      nodeTypes={NODE_TYPES}
      defaultViewport={startView}
      minZoom={MIN_ZOOM}
      maxZoom={MAX_ZOOM}
      onInit={setView}
      aria-label={t("flow.canvas")}
      ariaLabelConfig={ariaLabelConfig}
      forceColorMode="light"
      proOptions={{ hideAttribution: true }} // 구석의 "React Flow" — 사내 도구에서는 숨긴다(MIT 라이선스가 막지 않는다. BPM과 같게, 사용자 요청 2026-12-23)
      // 고르기 · 옮기기 · 지우기의 글쇠는 이 창의 것 — React Flow의 것은 모두 끈다
      disableKeyboardA11y
      elementsSelectable={false}
      deleteKeyCode={null}
      selectionKeyCode={null}
      multiSelectionKeyCode={null}
      panActivationKeyCode={null}
      // 바퀴는 위아래로 굴리고(긴 흐름도) Ctrl/Cmd+바퀴가 확대
      panOnScroll
      zoomOnDoubleClick={false}
      nodeDragThreshold={DRAG_THRESHOLD}
      connectionMode={ConnectionMode.Loose}
      connectionRadius={CONNECT_RADIUS}
      connectOnClick={false}
      connectionDragThreshold={DRAG_THRESHOLD} // 이보다 덜 움직이면 +를 누른 것이다
      isValidConnection={({ source, target }) => source !== target}
      connectionLineType={ConnectionLineType.Straight}
      connectionLineStyle={{ stroke: "var(--accent)", strokeWidth: PICKED_STROKE }}
      onNodeClick={(_event, { id }) => onSelectBox(id)}
      onNodeDoubleClick={(_event, { id }) => onWrite(id)}
      onPaneClick={handlePaneClick}
      onDragOver={handleDragOver}
      onDragLeave={() => setAim(null)}
      onDrop={handleDropKind}
      onNodeDrag={handleDrag}
      onNodeDragStop={handleDrop}
      onConnectEnd={handleConnectEnd}
    >
      <Background gap={14} size={1} color="var(--line-2)" />
      <FlowZoom />
      <ViewportPortal>
        <ArrowLayer graph={graph} drawnGraph={drawnGraph} drawing={drawing} boxes={boxes} held={held} aim={aim} arrowIndex={arrowIndex} onSelectArrow={onSelectArrow} onRewire={onRewire} onRewiring={setIsRewiring} />
      </ViewportPortal>
      {pickedLine && pickedArrow && arrowIndex !== null && writingId === null && held === null && !isRewiring ? (
        <PickedArrowTools
          key={arrowIndex}
          at={findArrowMiddle(pickedLine)}
          paneWidth={pane.clientWidth}
          isDecision={graph.boxes.some(({ id, kind }) => id === pickedArrow.source && kind === "decision")}
          answers={answers}
          text={pickedArrow.text}
          onType={(text) => onTypeArrow(arrowIndex, text)}
          onInsert={() => onInsertOnArrow(arrowIndex)}
          onDelete={() => onDeleteArrow(arrowIndex)}
        />
      ) : null}
    </ReactFlow>
    </Actions>
  );
}

/** 화살표 가운데는 그림의 자리다 — 지금 보기(옮김 · 배율)로 칸 안의 자리를 셈한다 */
function PickedArrowTools({ at: [atX, atY], ...rest }: { at: FlowPoint } & Omit<Parameters<typeof ArrowTools>[0], "at">) {
  const { x, y, zoom } = useViewport();
  return <ArrowTools at={{ x: atX * zoom + x, y: atY * zoom + y }} {...rest} />;
}

function FlowZoom() {
  const { zoom } = useViewport();
  const { zoomIn, zoomOut, fitView } = useReactFlow();
  return <ZoomPill zoom={zoom} onZoomIn={() => void zoomIn()} onZoomOut={() => void zoomOut()} onFit={() => void fitView({ padding: 0.12, maxZoom: START_ZOOM })} />;
}

interface ArrowLayerProps {
  graph: FlowGraph;
  drawnGraph: FlowGraph;
  drawing: FlowDrawing;
  boxes: readonly FlowDrawnBox[];
  held: Drag | null;
  aim: DropSpot | null;
  arrowIndex: number | null;
  onSelectArrow: (index: number) => void;
  onRewire: (index: number, end: ArrowEnd, id: string) => void;
  onRewiring: (isRewiring: boolean) => void;
}

/** 끌고 있는 화살표 끝 — 다른 상자에 놓으면 그리로 이어진다 */
interface Rewiring {
  end: ArrowEnd;
  at: FlowPoint;
}

/** 선은 상자 아래에, 화살표 글과 놓일 자리는 상자 위에 — 서버 그림(svg.py)과 같은 차례. 끄는 상자에 이어진 선만 곧은 선으로 바꾸고 그 글은 놓을 때까지 감춘다 */
function ArrowLayer({ graph, drawnGraph, drawing, boxes, held, aim, arrowIndex, onSelectArrow, onRewire, onRewiring }: ArrowLayerProps) {
  const { screenToFlowPosition } = useReactFlow();
  const [rewiring, setRewiring] = useState<Rewiring | null>(null);
  const rects = new Map(boxes.map((box) => [box.id, held?.id === box.id ? { ...box, x: held.x, y: held.y } : box]));
  const arrows = drawing.arrows.flatMap((drawn, drawnIndex) => {
    const index = matchDrawnArrow(graph, drawnGraph, drawnIndex);
    if (index === null) return [];
    const { source, target } = graph.arrows[index];
    if (held === null || (source !== held.id && target !== held.id)) return [{ index, line: drawn }];
    const [from, to] = [rects.get(source), rects.get(target)];
    const line = from && to ? buildStraightArrow(from, to) : null;
    return line ? [{ index, line }] : [];
  });
  const heldBox = held && !held.isDropped ? rects.get(held.id) : undefined;
  const spot = heldBox ? findDropSpot(drawing, findCenter(heldBox)) : aim;
  const mark = spot ? measureDropMark(drawing, spot) : null;
  const picked = held === null ? arrows.find(({ index }) => index === arrowIndex) : undefined;
  const ends: [ArrowEnd, FlowPoint][] = picked ? [["source", picked.line.points[0]], ["target", picked.line.head[0]]] : [];
  const still = rewiring ? ends.find(([end]) => end !== rewiring.end)?.[1] : undefined; // 끌지 않는 쪽 끝
  const aimed = rewiring ? boxes.find((box) => hasPoint(box, rewiring.at)) : undefined;

  function readPoint(event: PointerEvent): FlowPoint {
    const { x, y } = screenToFlowPosition({ x: event.clientX, y: event.clientY });
    return [x, y];
  }

  function handleEndDown(event: PointerEvent<SVGCircleElement>, end: ArrowEnd) {
    event.currentTarget.setPointerCapture(event.pointerId);
    setRewiring({ end, at: readPoint(event) });
    onRewiring(true);
  }

  function stopRewiring() {
    setRewiring(null);
    onRewiring(false);
  }

  function handleEndUp() {
    if (rewiring && aimed && picked) onRewire(picked.index, rewiring.end, aimed.id);
    stopRewiring();
  }
  const layer = { width: drawing.w, height: drawing.h, fontSize: drawing.size, fill: "currentColor", className: "absolute top-0 left-0 overflow-visible text-ink" };

  return (
    <>
      <svg {...layer} style={{ zIndex: -1 }}>
        {arrows.map(({ index, line }) => (
          <g key={index} data-testid={`flow-line-${index}`} data-picked={index === arrowIndex ? "" : undefined} className={index === arrowIndex ? "text-accent" : undefined} onClick={() => onSelectArrow(index)}>
            <path d={toPath(line.points)} fill="none" stroke="transparent" strokeWidth={HIT_WIDTH} pointerEvents="stroke" className="cursor-pointer" />
            <path d={toPath(line.points)} fill="none" stroke="currentColor" strokeWidth={index === arrowIndex ? PICKED_STROKE : STROKE} />
            <path d={`${toPath(line.head)}Z`} />
          </g>
        ))}
      </svg>
      <svg {...layer} style={{ zIndex: 2 }}>
        {arrows.map(({ index, line: { label } }) =>
          label ? (
            <g key={index} pointerEvents="all" onClick={() => onSelectArrow(index)} className={`cursor-pointer ${index === arrowIndex ? "text-accent" : ""}`}>
              <rect x={label.x} y={label.y} width={label.w} height={label.h} fill="var(--surface)" />
              {label.lines.map(({ v, x, y }, row) => (
                <text key={row} x={x} y={y}>
                  {v}
                </text>
              ))}
            </g>
          ) : null,
        )}
        {mark ? <rect data-testid="flow-drop-mark" x={mark.x} y={mark.y} width={mark.w} height={mark.h} fill="none" stroke="var(--accent)" strokeWidth={PICKED_STROKE} strokeDasharray="4 3" /> : null}
        <ConnectTarget boxes={boxes} />
        {rewiring && still ? <path d={toPath([still, rewiring.at])} fill="none" stroke="var(--accent)" strokeWidth={PICKED_STROKE} strokeDasharray="4 3" /> : null}
        {aimed ? <TargetMark box={aimed} /> : null}
        {ends.map(([end, at]) => (
          <circle
            key={end}
            data-testid={`flow-arrow-end-${end}`}
            cx={rewiring?.end === end ? rewiring.at[0] : at[0]}
            cy={rewiring?.end === end ? rewiring.at[1] : at[1]}
            r={END_RADIUS}
            fill="var(--surface)"
            stroke="var(--accent)"
            strokeWidth={PICKED_STROKE}
            pointerEvents="all"
            className="nodrag nopan cursor-grab active:cursor-grabbing"
            onPointerDown={(event) => handleEndDown(event, end)}
            onPointerMove={(event) => {
              if (rewiring) setRewiring({ ...rewiring, at: readPoint(event) });
            }}
            onPointerUp={handleEndUp}
            onPointerCancel={stopRewiring}
          />
        ))}
      </svg>
    </>
  );
}

/** 잇는 동안 손 밑의 상자 — 놓으면 여기로 이어진다 */
function ConnectTarget({ boxes }: { boxes: readonly FlowDrawnBox[] }) {
  const { fromNode, toNode, to } = useConnection();
  if (!fromNode) return null;
  const target = boxes.find((box) => hasPoint(box, [to.x, to.y])) ?? boxes.find(({ id }) => id === toNode?.id);
  if (!target || target.id === fromNode.id) return null;
  return <TargetMark box={target} />;
}

function TargetMark({ box: { x, y, w, h } }: { box: FlowDrawnBox }) {
  return <rect data-testid="flow-target-mark" x={x - 3} y={y - 3} width={w + 6} height={h + 6} rx={3} fill="none" stroke="var(--accent)" strokeWidth={PICKED_STROKE} />;
}
