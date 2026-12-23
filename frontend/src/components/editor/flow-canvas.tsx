// 흐름도 그림 칸 — 서버가 준 상자 자리 · 선 · 글 줄을 그대로 그린다. 끌기 · 변에서 끌어 잇기 · 확대만 React Flow에 맡기고, 자동 선 · 화살표 키 옮기기 · 지우기 글쇠는 끈다(글쇠는 여기서 받아 칸 단위로).
// React Flow를 들이는 파일은 여기 하나다 — 창을 열 때만 받고(flow-dialog의 next/dynamic), 막히면 이 파일만 바꾼다.
"use client";

import "@xyflow/react/style.css";

import {
  Background,
  ConnectionLineType,
  ConnectionMode,
  Controls,
  Handle,
  Position,
  ReactFlow,
  useConnection,
  ViewportPortal,
  type FinalConnectionState,
  type Node,
  type NodeProps,
  type NodeTypes,
  type ReactFlowInstance,
} from "@xyflow/react";
import { useId, useImperativeHandle, useMemo, useState, type FocusEvent, type KeyboardEvent, type Ref } from "react";

import type { FlowDrawing, FlowDrawnBox, FlowGraph, FlowKind, FlowPoint } from "@/lib/api-flowchart";
import { buildStraightArrow, computeStartView, findCenter, findDropSpot, hasPoint, MAX_ZOOM, measureDropMark, MIN_ZOOM } from "@/lib/flow-geometry";
import { matchDrawnArrow, type DrawnFlow, type DropSpot, type StepDirection } from "@/lib/flow-model";
import { useT } from "@/lib/i18n";
import { useFlowReveal } from "@/lib/use-flow-reveal";

const STROKE = 0.7; // pt — 서버 그림(svg.py STROKE)과 같은 굵기
const PICKED_STROKE = 1.6; // pt — 고른 상자 · 화살표
const HIT_WIDTH = 12; // pt — 가는 선을 누를 수 있는 폭
const HANDLE_SIZE = 8; // pt — 변의 잇기 점(size-2)
const DRAG_THRESHOLD = 4; // px — 이보다 덜 움직이면 누름이다
const CONNECT_RADIUS = 14; // pt — 변의 점에 붙는 거리. 상자 안 어디에 놓아도 이어지므로 작게
const NO_EDGES: never[] = []; // 선은 React Flow의 것이 아니라 서버가 준 꺾은선으로 그린다

const SIDES = [
  { side: "top", position: Position.Top, at: [0.5, 0] },
  { side: "right", position: Position.Right, at: [1, 0.5] },
  { side: "bottom", position: Position.Bottom, at: [0.5, 1] },
  { side: "left", position: Position.Left, at: [0, 0.5] },
] as const;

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
  onEditText: (id: string) => void;
}

function readBoxId(target: EventTarget): string | null {
  const box = target instanceof Element ? target.closest<HTMLElement>(".react-flow__node") : null;
  return box?.dataset.id ?? null;
}

export function FlowCanvas(props: FlowCanvasProps) {
  const { handleRef, graph, drawn, isPending, arrowIndex, onSelectBox, onStep, onDeleteBox, onDeleteArrow, onEditText } = props;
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
    const id = readBoxId(event.target);
    const isDelete = event.key === "Delete" || event.key === "Backspace";
    const direction = STEP_KEYS[event.key];
    if (id !== null && direction) onStep(id, direction);
    else if (id !== null && isDelete) onDeleteBox(id);
    else if (id !== null && event.key === "Enter") onEditText(id);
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
      className="relative h-full min-h-0 min-w-0 overflow-hidden rounded-md border border-line-2 bg-surface"
    >
      <p id={hintId} className="sr-only">
        {t("flow.canvas-hint")}
      </p>
      {pane && drawn?.drawing ? (
        <div className="absolute inset-0">
          <FlowSurface {...props} pane={pane} hintId={hintId} drawing={drawn.drawing} drawnGraph={drawn.graph} />
        </div>
      ) : null}
      {note ? (
        <p data-testid="flow-canvas-note" className="pointer-events-none absolute inset-0 flex items-center justify-center text-sm text-ink-3">
          {note}
        </p>
      ) : null}
    </div>
  );
}

type BoxNodeData = { box: FlowDrawnBox; fontSize: number; isPicked: boolean }; // interface는 React Flow의 Record 제약에 맞지 않는다
type BoxNode = Node<BoxNodeData, "flow-box">;

function toPath(points: readonly FlowPoint[]): string {
  return `M${points.map(([x, y]) => `${x} ${y}`).join("L")}`;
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

function BoxNodeView({ data: { box, fontSize, isPicked } }: NodeProps<BoxNode>) {
  return (
    <>
      <svg aria-hidden="true" width={box.w} height={box.h} fontSize={fontSize} fill="currentColor" className="block overflow-visible">
        <BoxShape kind={box.kind} w={box.w} h={box.h} isPicked={isPicked} />
        {box.lines.map(({ v, x, y }, index) => (
          <text key={index} x={x - box.x} y={y - box.y} textAnchor="middle">
            {v}
          </text>
        ))}
      </svg>
      {SIDES.map(({ side, position }) => (
        <Handle
          key={side}
          id={side}
          type="source" // 느슨한 잇기(ConnectionMode.Loose)라 어느 변에서든 나가고 들어온다
          position={position}
          data-testid={`flow-handle-${box.id}-${side}`}
          className={`size-2 border-accent bg-surface ${isPicked ? "" : "opacity-0 group-hover:opacity-100"}`}
        />
      ))}
    </>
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
  onSelectBox,
  onSelectArrow,
  onMove,
  onConnect,
  onEditText,
}: FlowSurfaceProps) {
  const t = useT();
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

  const nodes = useMemo(
    () =>
      boxes.map((box): BoxNode => {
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
          handles: SIDES.map(({ side, position, at }) => ({
            id: side,
            type: "source",
            position,
            x: w * at[0] - HANDLE_SIZE / 2,
            y: h * at[1] - HANDLE_SIZE / 2,
            width: HANDLE_SIZE,
            height: HANDLE_SIZE,
          })),
          data: { box, fontSize: drawing.size, isPicked: id === boxId },
          zIndex: id === boxId ? 3 : 0, // 고른 상자의 잇기 점이 화살표 글(층 2)에 가리지 않게 — 판단의 답은 꼭짓점 바로 곁에 있다
          className: "group",
          ariaLabel: t("flow.box-label", { kind: t(`flow.kind.${kind}`), text, row, col }),
          domAttributes: attributes,
        };
      }),
    [boxes, drawing.size, boxId, hintId, t],
  );
  const heldNodes = held ? nodes.map((node) => (node.id === held.id ? { ...node, position: { x: held.x, y: held.y }, zIndex: 3 } : node)) : nodes;

  const ariaLabelConfig = useMemo(
    () => ({
      "node.a11yDescription.default": t("flow.canvas-hint"),
      "edge.a11yDescription.default": "", // React Flow의 선은 쓰지 않는다
      "controls.ariaLabel": t("flow.zoom"),
      "controls.zoomIn.ariaLabel": t("flow.zoom-in"),
      "controls.zoomOut.ariaLabel": t("flow.zoom-out"),
      "controls.fitView.ariaLabel": t("flow.zoom-fit"),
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

  // 변의 점이 아니라 상자 안 어디에 놓아도 잇는다 — 점은 작아 맞히기 어렵다
  function handleConnectEnd(_event: unknown, { fromNode, toNode, to }: FinalConnectionState) {
    if (!fromNode || !to) return;
    const target = boxes.find((box) => hasPoint(box, [to.x, to.y]))?.id ?? toNode?.id;
    if (target !== undefined && target !== fromNode.id) onConnect(fromNode.id, target);
  }

  return (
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
      isValidConnection={({ source, target }) => source !== target}
      connectionLineType={ConnectionLineType.Straight}
      connectionLineStyle={{ stroke: "var(--accent)", strokeWidth: PICKED_STROKE }}
      onNodeClick={(_event, { id }) => onSelectBox(id)}
      onNodeDoubleClick={(_event, { id }) => onEditText(id)}
      onPaneClick={() => onSelectBox(null)}
      onNodeDrag={handleDrag}
      onNodeDragStop={handleDrop}
      onConnectEnd={handleConnectEnd}
    >
      <Background gap={14} size={1} color="var(--line-2)" />
      <Controls showInteractive={false} fitViewOptions={{ padding: 0.08, maxZoom: startView.zoom }} />
      <ViewportPortal>
        <ArrowLayer graph={graph} drawnGraph={drawnGraph} drawing={drawing} boxes={boxes} held={held} arrowIndex={arrowIndex} onSelectArrow={onSelectArrow} />
      </ViewportPortal>
    </ReactFlow>
  );
}

interface ArrowLayerProps {
  graph: FlowGraph;
  drawnGraph: FlowGraph;
  drawing: FlowDrawing;
  boxes: readonly FlowDrawnBox[];
  held: Drag | null;
  arrowIndex: number | null;
  onSelectArrow: (index: number) => void;
}

/** 선은 상자 아래에, 화살표 글과 놓일 자리는 상자 위에 — 서버 그림(svg.py)과 같은 차례. 끄는 상자에 이어진 선만 곧은 선으로 바꾸고 그 글은 놓을 때까지 감춘다 */
function ArrowLayer({ graph, drawnGraph, drawing, boxes, held, arrowIndex, onSelectArrow }: ArrowLayerProps) {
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
  const mark = heldBox ? measureDropMark(drawing, findDropSpot(drawing, findCenter(heldBox))) : null;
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
  return <rect x={target.x - 3} y={target.y - 3} width={target.w + 6} height={target.h + 6} rx={3} fill="none" stroke="var(--accent)" strokeWidth={PICKED_STROKE} />;
}
