// 자동 저장 — 조용해지면 원문을 보내고, 서버가 단 표지를 그 사이 친 글 위에 얹고, 충돌 · 읽기 전용 · 로그인 끝 · 실패를 상태로 알린다.
// 타이머 · 창 이벤트(떠날 때 · 탭 숨김 · Ctrl/Cmd+S)는 이 파일에만 둔다(ESLint — effect · 타이머는 공용 훅에만).
import { ChangeSet, Compartment, StateEffect, type ChangeSpec } from "@codemirror/state";
import { EditorView, type ViewUpdate } from "@codemirror/view";
import { useEffect, useEffectEvent, useRef, useState } from "react";

import { ApiError } from "./api";
import { saveSource, type DocLang, type SaveSourceResult } from "./api-documents";
import {
  AUTOSAVE_DELAY_MS,
  AUTOSAVE_RETRY_MS,
  classifySaveFailure,
  isSaveShortcut,
  nextSaveState,
  shouldRetrySave,
  shouldWarnOnLeave,
  type SaveEvent,
  type SaveState,
} from "./autosave-model";
import { buildServerEditSpec, mapServerEdits, serverEditAnnotation } from "./editor-sync";

export interface AutosaveStatus {
  state: SaveState;
  savedAt: string | null; // 이 화면에서 마지막으로 저장한 때(서버 saved_at)
  currentVersion: number | null; // 충돌일 때 서버의 지금 판 번호
  failure: unknown; // 마지막 저장 거절(충돌 · 읽기 전용 · 다시 시도의 까닭), 저장되면 null
}

export interface SaveBody {
  source: string;
  base_version: number;
}

export interface AutosaveOptions {
  view: EditorView;
  baseVersion: number;
  save: (body: SaveBody) => Promise<SaveSourceResult>;
  onStatus: (status: AutosaveStatus) => void;
  onSaved?: (source: string) => void; // 서버가 받은 글(보낸 그대로) — 다시 로그인 전 남긴 글이 이제 서버에 있는지 본다
}

/** 저장을 끝까지 기다린 결과 — 서버가 받았으면 ok, 아니면 까닭(떠나서 끊긴 때는 null) */
export type FlushResult = { ok: true } | { ok: false; failure: unknown };

export interface AutosaveController {
  saveNow: () => void;
  /** 저장 안 된 글을 지금 보내고 서버가 받을 때까지(또 친 글까지) 기다린다 — 얼림 · PDF · 되돌리기 앞에서 */
  flush: () => Promise<FlushResult>;
  /** 서버가 지금 가진 원문 version — 되돌리기의 base_version */
  readVersion: () => number;
  stop: () => void;
}

interface InFlight {
  sentText: string;
  changesSinceSend: ChangeSet; // 보낸 뒤의 고침 — 답의 표지를 그 위로 옮긴다
}

const INITIAL_STATUS: AutosaveStatus = { state: "idle", savedAt: null, currentVersion: null, failure: null };

function isSameStatus(a: AutosaveStatus, b: AutosaveStatus): boolean {
  return a.state === b.state && a.savedAt === b.savedAt && a.currentVersion === b.currentVersion && a.failure === b.failure;
}

/**
 * 편집기 하나의 자동 저장 — 한 번에 요청 하나. stop()은 떠날 때 부른다: 저장 안 된 글을 한 번 보내고(보내는 중이면 그 답 뒤에 남은 글을),
 * 그 뒤로는 상태를 알리지 않는다. 시험을 위해 React 밖에 둔다.
 */
export function startAutosave({ view, baseVersion, save, onStatus, onSaved }: AutosaveOptions): AutosaveController {
  let status = INITIAL_STATUS;
  let version = baseVersion;
  let inFlight: InFlight | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;
  let isSendAfterAnswer = false;
  let isStopped = false;
  let waiters: ((result: FlushResult) => void)[] = []; // flush를 기다리는 호출
  const listener = new Compartment();

  function report(event: SaveEvent, patch: Partial<Omit<AutosaveStatus, "state">> = {}): void {
    const next = { ...status, ...patch, state: nextSaveState(status.state, event) };
    if (isSameStatus(next, status)) return; // 타자마다 다시 그리지 않게
    status = next;
    if (!isStopped) onStatus(next);
    settleWaiters();
  }

  function settleWaiters(): void {
    if (waiters.length === 0) return;
    let result: FlushResult | null = null;
    if (status.state === "idle") result = { ok: true };
    else if (status.state === "error" || status.state === "conflict" || status.state === "readonly" || status.state === "auth") {
      result = { ok: false, failure: status.failure };
    }
    if (!result) return;
    const settled = waiters;
    waiters = [];
    for (const resolve of settled) resolve(result);
  }

  function clearTimer(): void {
    if (timer === null) return;
    clearTimeout(timer);
    timer = null;
  }

  function schedule(ms: number): void {
    clearTimer();
    timer = setTimeout(() => {
      timer = null;
      send();
    }, ms);
  }

  function send(): void {
    if (inFlight !== null || (status.state !== "dirty" && status.state !== "error" && status.state !== "auth")) return;
    clearTimer();
    sendText(view.state.doc.toString());
  }

  function sendText(text: string): void {
    const flight: InFlight = { sentText: text, changesSinceSend: ChangeSet.empty(text.length) };
    inFlight = flight;
    isSendAfterAnswer = false;
    report({ type: "send" });
    save({ source: text, base_version: version }).then(
      (result) => handleSaved(flight, result),
      (error: unknown) => handleFailed(error),
    );
  }

  function handleSaved(flight: InFlight, result: SaveSourceResult): void {
    inFlight = null;
    version = result.version; // 서버는 받았다 — 표지를 얹지 못해도 다음 저장은 새 version 위에
    try {
      placeSaved(flight, result);
    } catch (error) {
      // 표지를 얹다 깨지면 "저장 중"에 멈추지 않게 실패로 — 글은 그대로 두고 다음 고침 · Ctrl/Cmd+S가 다시 보낸다(서버가 표지를 다시 단다). 원문은 싣지 않는다
      console.warn("autosave: the server markers could not be placed", { error: error instanceof Error ? error.name : null });
      if (!isStopped) report({ type: "failed" }, { failure: error, currentVersion: null });
    }
  }

  function placeSaved(flight: InFlight, result: SaveSourceResult): void {
    const changes = mapServerEdits(result.id_edits, flight.sentText.length, flight.changesSinceSend);
    if (isStopped) {
      sendRestAfterStop(flight, changes);
      return;
    }
    if (changes.length > 0) view.dispatch(buildServerEditSpec(changes));
    report({ type: "saved", version: result.version }, { savedAt: result.saved_at, currentVersion: null, failure: null });
    onSaved?.(flight.sentText);
    if (status.state !== "dirty") return;
    if (isSendAfterAnswer) send();
    else schedule(AUTOSAVE_DELAY_MS);
  }

  // 편집기가 닫혀 더 칠 수 없다 — 보내는 동안 친 글이 있으면 서버 표지를 얹은 글로 한 번 더 보낸다
  function sendRestAfterStop(flight: InFlight, changes: ChangeSpec[]): void {
    if (flight.changesSinceSend.empty) return;
    const doc = view.state.doc;
    sendText(ChangeSet.of(changes, doc.length).apply(doc).toString());
  }

  function handleFailed(error: unknown): void {
    inFlight = null;
    if (isStopped) {
      // 알릴 화면이 없다 — 원문은 싣지 않고 상태 코드만 남긴다
      console.warn("autosave: the save sent on leaving the editor failed", { status: error instanceof ApiError ? error.status : null });
      return;
    }
    const event = classifySaveFailure(error);
    report(event, { failure: error, currentVersion: event.type === "conflict" ? event.currentVersion : null });
    if (status.state === "error" && shouldRetrySave(error)) schedule(AUTOSAVE_RETRY_MS);
  }

  function handleUpdate(update: ViewUpdate): void {
    if (!update.docChanged || isStopped) return;
    for (const transaction of update.transactions) {
      if (!transaction.docChanged) continue;
      if (inFlight !== null) inFlight.changesSinceSend = inFlight.changesSinceSend.compose(transaction.changes);
      if (transaction.annotation(serverEditAnnotation)) continue;
      report({ type: "edit" });
      // 다시 시도를 기다리는 실패가 아니면(거절된 글) 고친 글을 조용해진 뒤 다시 보낸다
      if (status.state === "dirty" || (status.state === "error" && !shouldRetrySave(status.failure))) schedule(AUTOSAVE_DELAY_MS);
    }
  }

  view.dispatch({ effects: StateEffect.appendConfig.of(listener.of(EditorView.updateListener.of(handleUpdate))) });

  function saveNow(): void {
    if (isStopped) return;
    if (inFlight !== null) isSendAfterAnswer = true;
    else send();
  }

  return {
    saveNow,
    flush() {
      if (isStopped) return Promise.resolve({ ok: false, failure: null });
      if (status.state === "idle" && inFlight === null) return Promise.resolve({ ok: true });
      // 충돌 · 읽기 전용은 끝 상태 — 보낼 길이 없다
      if (status.state === "conflict" || status.state === "readonly") return Promise.resolve({ ok: false, failure: status.failure });
      return new Promise<FlushResult>((resolve) => {
        waiters.push(resolve);
        saveNow();
      });
    },
    readVersion: () => version,
    stop() {
      if (isStopped) return;
      isStopped = true;
      const leaving = waiters; // 떠나는 화면은 더 기다리지 않는다
      waiters = [];
      for (const resolve of leaving) resolve({ ok: false, failure: null });
      clearTimer();
      view.dispatch({ effects: listener.reconfigure([]) });
      send();
    },
  };
}

export interface UseAutosaveOptions {
  revisionId: number;
  lang: DocLang;
  view: EditorView | null;
  initialVersion: number;
  canWrite: boolean; // 서버 판정(SourceView.can_write) — 거짓이면 처음부터 읽기 전용
  onSaved?: (source: string) => void; // 저장이 받아들여질 때마다 보낸 글로
}

export interface UseAutosaveResult {
  state: SaveState;
  savedAt: string | null;
  saveNow: () => void;
  flush: () => Promise<FlushResult>; // 편집기가 없거나 쓸 수 없는 원문이면 보낼 글이 없어 곧바로 ok
  readVersion: () => number | null;
  currentVersion: number | null; // 충돌일 때 서버의 지금 판 번호
  failure: unknown;
}

export function useAutosave({ revisionId, lang, view, initialVersion, canWrite, onSaved }: UseAutosaveOptions): UseAutosaveResult {
  const [status, setStatus] = useState<AutosaveStatus>(INITIAL_STATUS);
  const controllerRef = useRef<AutosaveController | null>(null);
  const state = canWrite ? status.state : "readonly";
  // 부르는 쪽의 최신 처리기를 부른다 — 바뀔 때마다 제어기를 다시 만들지 않게
  const handleSaved = useEffectEvent((source: string) => onSaved?.(source));

  useEffect(() => {
    if (!view || !canWrite) return;
    const controller = startAutosave({
      view,
      baseVersion: initialVersion,
      save: (body) => saveSource(revisionId, lang, body),
      onStatus: setStatus,
      onSaved: (source) => handleSaved(source),
    });
    controllerRef.current = controller;
    return () => {
      controllerRef.current = null;
      controller.stop();
    };
  }, [view, canWrite, revisionId, lang, initialVersion]);

  const warnOnLeave = useEffectEvent((event: BeforeUnloadEvent) => {
    if (shouldWarnOnLeave(state)) event.preventDefault();
  });

  useEffect(() => {
    function handleBeforeUnload(event: BeforeUnloadEvent) {
      warnOnLeave(event);
    }
    // 탭을 닫거나 옮기기 전에 숨김이 먼저 온다 — 기다리지 않고 보낸다
    function handleVisibilityChange() {
      if (document.visibilityState === "hidden") controllerRef.current?.saveNow();
    }
    function handleKeyDown(event: KeyboardEvent) {
      if (!isSaveShortcut(event)) return;
      event.preventDefault(); // 브라우저의 "페이지 저장" 창 대신
      controllerRef.current?.saveNow();
    }
    window.addEventListener("beforeunload", handleBeforeUnload);
    document.addEventListener("visibilitychange", handleVisibilityChange);
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      window.removeEventListener("beforeunload", handleBeforeUnload);
      document.removeEventListener("visibilitychange", handleVisibilityChange);
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, []);

  return {
    state,
    savedAt: status.savedAt,
    saveNow: () => controllerRef.current?.saveNow(),
    flush: () => controllerRef.current?.flush() ?? Promise.resolve({ ok: true }),
    readVersion: () => controllerRef.current?.readVersion() ?? null,
    currentVersion: status.currentVersion,
    failure: status.failure,
  };
}
