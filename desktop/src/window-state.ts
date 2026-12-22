// Window size and place across restarts (userData/window-state.json): read, fit to the screens there are now, write. Pure: no electron import.
import { readFileSync } from "node:fs";

import { writeFileAtomic } from "./atomic-file";
import { readErrorName } from "./error-name";

export interface WindowBounds {
  x?: number;
  y?: number;
  width: number;
  height: number;
}

export interface WindowState {
  bounds: WindowBounds;
  isMaximized: boolean;
}

export interface WorkArea {
  x: number;
  y: number;
  width: number;
  height: number;
}

export const DEFAULT_WINDOW_SIZE = { width: 1440, height: 900 } as const; // px — a 16" laptop shows the editor's two columns
export const MIN_WINDOW_SIZE = { width: 1080, height: 700 } as const; // px — the web app's narrowest layout
const GRAB_WIDTH = 100; // px of the title bar that must lie on a screen to drag the window back
const GRAB_HEIGHT = 30; // px — the title bar height Windows draws

function isFiniteNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

export function parseWindowState(value: unknown): WindowState | null {
  if (typeof value !== "object" || value === null || Array.isArray(value)) return null;
  const record: Record<string, unknown> = { ...value };
  const { x, y, width, height, isMaximized } = record;
  if (!isFiniteNumber(width) || !isFiniteNumber(height) || width <= 0 || height <= 0 || typeof isMaximized !== "boolean") return null;
  if (x === undefined && y === undefined) return { bounds: { width, height }, isMaximized };
  if (!isFiniteNumber(x) || !isFiniteNumber(y)) return null;
  return { bounds: { x, y, width, height }, isMaximized };
}

function isGrabbable(x: number, y: number, width: number, area: WorkArea): boolean {
  const overlap = Math.min(x + width, area.x + area.width) - Math.max(x, area.x);
  return overlap >= GRAB_WIDTH && y >= area.y && y + GRAB_HEIGHT <= area.y + area.height;
}

/** A place whose title bar is on no screen (a screen was unplugged) is dropped so the window opens centered */
export function fitWindowState(state: WindowState | null, workAreas: readonly WorkArea[]): WindowState {
  if (state === null) return { bounds: { ...DEFAULT_WINDOW_SIZE }, isMaximized: false };
  const width = Math.max(MIN_WINDOW_SIZE.width, Math.round(state.bounds.width));
  const height = Math.max(MIN_WINDOW_SIZE.height, Math.round(state.bounds.height));
  const { x, y } = state.bounds;
  if (x === undefined || y === undefined || !workAreas.some((area) => isGrabbable(x, y, width, area))) {
    return { bounds: { width, height }, isMaximized: state.isMaximized };
  }
  return { bounds: { x: Math.round(x), y: Math.round(y), width, height }, isMaximized: state.isMaximized };
}

export function readWindowState(file: string): WindowState | null {
  let text: string;
  try {
    text = readFileSync(file, "utf8");
  } catch (error) {
    // No file is the first start; any other failure is logged, and the default size is the answer either way
    if (!(error instanceof Error && "code" in error && error.code === "ENOENT")) console.warn("window state unreadable", { error: readErrorName(error) });
    return null;
  }
  try {
    return parseWindowState(JSON.parse(text));
  } catch (error) {
    console.warn("window state unreadable", { error: readErrorName(error) });
    return null;
  }
}

export function writeWindowState(file: string, state: WindowState): void {
  writeFileAtomic(file, `${JSON.stringify({ ...state.bounds, isMaximized: state.isMaximized })}\n`);
}
