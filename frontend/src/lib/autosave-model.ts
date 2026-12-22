// 자동 저장의 순수 판단 — 저장 상태 차례 · 떠날 때 경고 · 저장 실패 가르기 · 다시 보낼지 · 저장 단축키. 타이머와 요청은 use-autosave.ts가 든다.
// auth = 로그인이 끝나 저장이 401(api.ts의 조용한 갱신도 실패한 뒤)이다 — 고침마다 다시 보내지 않고, Ctrl/Cmd+S · flush만 한 번 더 해 본다.
import { ApiError } from "./api";

export type SaveState = "idle" | "dirty" | "saving" | "saving-dirty" | "conflict" | "readonly" | "error" | "auth";

export type SaveEvent =
  | { type: "edit" }
  | { type: "send" }
  | { type: "server-write" } // 저장된 글을 서버가 바꾸기 시작했다(의견 받기) — 저장처럼 답을 기다린다
  | { type: "server-write-refused" } // 서버가 바꾸지 않았다 — 저장된 글 그대로다
  | { type: "saved"; version: number }
  | { type: "conflict"; currentVersion: number }
  | { type: "failed" }
  | { type: "readonly" }
  | { type: "auth" };

export const AUTOSAVE_DELAY_MS = 3000; // 마지막 타자 뒤 기다림 — 줄이면 저장 기록 · 요청이 늘어난다
export const AUTOSAVE_RETRY_MS = 10000; // 닿지 못함 · 서버 오류 뒤 다시 시도 간격 — 줄이면 서버가 멈췄을 때 요청이 쌓인다

const ANSWER_FOR: Record<Exclude<SaveEvent["type"], "edit" | "send" | "server-write">, SaveState> = {
  saved: "idle",
  "server-write-refused": "idle",
  conflict: "conflict",
  failed: "error",
  readonly: "readonly",
  auth: "auth",
};

/** 충돌 · 읽기 전용은 끝 상태다 — 다시 열기(새로 마운트)만 벗어난다. 저장 답은 보내는 중일 때만 받는다 */
export function nextSaveState(state: SaveState, event: SaveEvent): SaveState {
  if (state === "conflict" || state === "readonly") return state;
  switch (event.type) {
    case "edit":
      if (state === "idle") return "dirty";
      return state === "saving" ? "saving-dirty" : state;
    case "send":
      return state === "dirty" || state === "error" || state === "auth" ? "saving" : state;
    case "server-write":
      return state === "idle" ? "saving" : state;
    default:
      if (state !== "saving" && state !== "saving-dirty") return state;
      return ANSWER_FOR[event.type] === "idle" && state === "saving-dirty" ? "dirty" : ANSWER_FOR[event.type]; // 기다리는 동안 친 글이 남았다
  }
}

/** 서버에 없는 글이 있으면 떠날 때 묻는다 */
export function shouldWarnOnLeave(state: SaveState): boolean {
  return state !== "idle" && state !== "readonly";
}

/** 저장 거절을 상태 사건으로 — 판이 바뀜(409 version_conflict) · 쓸 수 없음(403, draft 아님) · 로그인 끝(401) · 그 밖은 다시 시도 */
export function classifySaveFailure(error: unknown): SaveEvent {
  if (!(error instanceof ApiError)) return { type: "failed" };
  if (error.code === "version_conflict") return { type: "conflict", currentVersion: Number(error.context.current_version) };
  if (error.status === 401) return { type: "auth" };
  if (error.status === 403 || error.code === "revision_not_draft") return { type: "readonly" };
  return { type: "failed" };
}

/** 친 글을 먼저 저장하지 못해 부탁을 보내지 않았다(받기 · 새 의견) — failure는 저장이 안 된 까닭, 편집기가 닫혀 끊겼으면 null */
export class UnsavedTypingError extends Error {
  constructor(readonly failure: unknown) {
    super("the typing could not be saved first, so the request was not sent");
    this.name = "UnsavedTypingError";
  }
}

/** 다시 보내면 될 수 있는 실패 — 서버에 닿지 못함(0) · 서버 오류(5xx). 그 밖의 거절(4xx)은 같은 글을 또 거절하므로 기다려 다시 보내지 않는다 */
export function shouldRetrySave(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 0 || error.status >= 500);
}

export type ShortcutKey = Pick<KeyboardEvent, "key" | "code" | "ctrlKey" | "metaKey" | "altKey">;

/** Ctrl/Cmd+S. 한글 입력 중에는 key가 "ㄴ"으로 오므로 라틴 글자가 아닐 때만 자판 자리(code)로 본다 */
export function isSaveShortcut(event: ShortcutKey): boolean {
  if (!(event.ctrlKey || event.metaKey) || event.altKey) return false;
  const key = event.key.toLowerCase();
  return key === "s" || (!/^[a-z]$/.test(key) && event.code === "KeyS");
}
