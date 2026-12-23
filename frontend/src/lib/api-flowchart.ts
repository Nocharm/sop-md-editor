// 흐름도 API — 흐름도 블록 글 ↔ 그래프 · 그림 값(backend app/checks/flowcharts.py, 계약 docs/architecture/flowchart-api.md 꼴 그대로). 저장하지 않는다.
// 배치 · 선 · 크기 · Mermaid 글은 서버가 정한다 — 화면은 받은 값을 그린다. 길이의 단위는 pt, 칸(행 · 열)은 1부터 위 · 왼쪽에서.
import { ApiError, apiFetch } from "./api";
import type { Issue } from "./api-preview";

export type FlowKind = "process" | "decision" | "terminal"; // 처리 · 판단 · 시작/끝
export type FlowDirection = "TD" | "LR";

export interface FlowBox {
  id: string;
  kind: FlowKind;
  text: string; // 이스케이프를 푼 글, 줄바꿈은 "\n"
  row: number | null; // null = 자리를 적지 않음(서버가 놓는다)
  col: number | null;
  link: string | null; // 누르면 갈 블록의 표지(b-xxxx) — 원문의 click 줄
}

export interface FlowArrow {
  source: string;
  target: string;
  text: string;
}

export interface FlowGraph {
  direction: FlowDirection;
  boxes: FlowBox[]; // 적힌 차례 — 자리 없는 상자를 놓는 차례이기도 하다
  arrows: FlowArrow[];
  comments: string[]; // 자리 줄이 아닌 %% 줄 — 그대로 돌려보낸다
}

export interface FlowLine {
  v: string;
  x: number; // 상자 글은 가운데, 화살표 글은 왼쪽 끝
  y: number; // 글자 밑줄(baseline)
}

export interface FlowRect {
  x: number;
  y: number;
  w: number;
  h: number;
}

export interface FlowDrawnBox extends FlowRect {
  id: string;
  kind: FlowKind;
  row: number; // 실제로 놓인 칸(자동 배치 포함)
  col: number;
  lines: FlowLine[];
  link: string | null;
  mark: FlowPoint[][]; // 링크가 있다는 표시(오른쪽 위의 작은 화살표)를 이루는 꺾은선들, 링크가 없으면 빈 것
}

export type FlowPoint = [number, number];

/** graph.arrows와 같은 차례 */
export interface FlowDrawnArrow {
  points: FlowPoint[]; // 꺾은선
  head: FlowPoint[]; // 화살촉 세모
  label: (FlowRect & { lines: FlowLine[] }) | null;
}

export interface FlowDrawing {
  w: number;
  h: number;
  size: number; // 글자 크기
  boxes: FlowDrawnBox[];
  arrows: FlowDrawnArrow[];
  rows: FlowPoint[]; // 행마다 처음과 끝(y) — 끌어 놓은 자리 → 칸
  cols: FlowPoint[]; // 열마다 처음과 끝(x)
}

export interface ParseFlowchartOut {
  graph: FlowGraph;
  drawing: FlowDrawing | null; // 상자를 하나도 못 읽었거나 너무 크면 null
  issues: Issue[]; // 줄은 보낸 글 기준
}

export interface DrawFlowchartOut {
  drawing: FlowDrawing | null; // 상자가 없으면 null
  issues: Issue[];
}

function buildPostInit(body: unknown, signal?: AbortSignal): RequestInit {
  return { method: "POST", body: JSON.stringify(body), signal };
}

/** 흐름도 블록의 줄 그대로(목록 · 인용 머리째) → 그래프와 그림. mermaid 울타리 하나가 아니면 422 not_a_flowchart */
export function parseFlowchart(markdown: string): Promise<ParseFlowchartOut> {
  return apiFetch<ParseFlowchartOut>("/api/dialect/flowcharts/parse", buildPostInit({ markdown }));
}

/** 그래프 → 그림. 꼴 · 한도가 틀리면 422 flowchart_invalid {reason} */
export function drawFlowchart(graph: FlowGraph, signal?: AbortSignal): Promise<DrawFlowchartOut> {
  return apiFetch<DrawFlowchartOut>("/api/dialect/flowcharts/draw", buildPostInit({ graph }, signal));
}

/** 그릴 수 없을 만큼 크다 — 쓰기(format)는 이것을 막지 않지만, 넣은 뒤에는 너무 커서 다시 열 수 없다 */
export function isTooBigToDraw(error: unknown): boolean {
  return error instanceof ApiError && error.code === "flowchart_invalid" && error.context.reason === "too_big";
}

/** 그래프 → 블록 글. markdown은 고치던 블록의 줄(안쪽만 새로 쓴다), 새 흐름도면 null(울타리째) */
export async function formatFlowchart(graph: FlowGraph, markdown: string | null): Promise<string> {
  const out = await apiFetch<{ markdown: string }>("/api/dialect/flowcharts/format", buildPostInit({ graph, markdown }));
  return out.markdown;
}
