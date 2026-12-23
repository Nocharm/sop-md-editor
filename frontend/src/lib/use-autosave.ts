// 자동 저장 — 조용해지면 원문을 보내고, 서버가 단 표지를 그 사이 친 글 위에 얹고, 충돌 · 읽기 전용 · 로그인 끝 · 실패를 상태로 알린다.
// 떠날 때 서버에 없는 글은 먼저 남기고(onLeave — kept-text) 한 번 더 보낸다. 곧바로 돌아온 화면은 그 저장의 답까지 기다렸다가 읽는다(last-saves). 답이 영영 오지 않으면 끊는다 — 글은 남긴 글로 보인다.
// 서버가 원문을 쓰는 일(의견 받기)도 이 길을 지난다(applyServerWrite) — 원문 version을 아는 곳이 하나라, 친 글을 잃거나 받은 글을 다음 저장이 덮지 않는다.
// 타이머 · 창 이벤트(떠날 때 · 탭 숨김 · Ctrl/Cmd+S)는 이 파일에만 둔다(ESLint — effect · 타이머는 공용 훅에만).
import { ChangeSet, Compartment, StateEffect, type ChangeSpec } from "@codemirror/state";
import { EditorView, type ViewUpdate } from "@codemirror/view";
import { useEffect, useEffectEvent, useRef, useState } from "react";
import { flushSync } from "react-dom";

import { ApiError } from "./api";
import { saveSource, type DocLang, type SaveSourceResult, type TextEdit } from "./api-documents";
import {
  AUTOSAVE_DELAY_MS,
  AUTOSAVE_RETRY_MS,
  classifySaveFailure,
  isSaveShortcut,
  LAST_SAVE_WAIT_MS,
  nextSaveState,
  shouldRetrySave,
  UnsavedTypingError,
  type SaveEvent,
  type SaveState,
} from "./autosave-model";
import { clearHistory } from "./cm-history";
import { buildServerEditSpec, mapServerEdits, serverEditAnnotation } from "./editor-sync";
import { trackLastSave } from "./last-saves";
import { isStateRefusal } from "./revision-actions-model";
import { endWithin } from "./use-deadline";

export interface AutosaveStatus {
  state: SaveState;
  version: number; // 서버가 받아들인 마지막 원문 version — state가 idle이면 편집기 글이 바로 그 글이다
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
  onSaved?: (source: string) => void; // 서버가 받은 글(보낸 그대로) — 남긴 글이 이제 서버에 있는지 본다
  onLeave?: (source: string) => () => void; // 서버에 없는 글을 둔 채 닫힌다 — 남겨 두고, 그 글이 서버에 들어가면 부를 것(남긴 것 지우기)을 돌려준다
  onAccepted?: (version: number) => void; // 서버가 이 편집기의 글을 이 version으로 가졌다 — 닫힌 뒤에 온 마지막 저장의 답에도 부른다
}

/** 서버가 원문을 쓴 답(의견 받기 · 받기 취소) — edits는 보낸 version의 저장된 글 기준 */
export interface ServerWriteAnswer {
  version: number;
  edits: readonly TextEdit[];
  saved_at: string;
}

/** 저장을 끝까지 기다린 결과 — 서버가 받았으면 ok, 아니면 까닭(떠나서 끊긴 때는 null) */
export type FlushResult = { ok: true } | { ok: false; failure: unknown };

export interface AutosaveController {
  saveNow: () => void;
  /** 저장 안 된 글을 지금 보내고 서버가 받을 때까지(또 친 글까지) 기다린다 — 얼림 · PDF · 되돌리기 앞에서 */
  flush: () => Promise<FlushResult>;
  /**
   * 서버가 원문을 쓰는 일 — 친 글을 먼저 저장하고, 그 version으로 요청하는 동안 저장을 멈췄다가, 답의 고침을 서버 고침(되돌리기 기록 밖)으로 얹고 그 앞의 되돌리기 기록을 비운다.
   * 저장하지 못했으면(UnsavedTypingError) 묻지 않고, 서버가 거절하면 그 까닭을 던진다 — 글 · version은 그대로다. 부르는 쪽은 그동안 편집기를 잠근다.
   */
  applyServerWrite: <T extends ServerWriteAnswer>(request: (version: number) => Promise<T>) => Promise<T>;
  /** 서버가 지금 가진 원문 version — 되돌리기의 base_version */
  readVersion: () => number;
  /** 서버에 없는 글이 있는가 — 거절당해 충돌 · 읽기 전용이 된 글도 */
  hasUnsaved: () => boolean;
  /** 지금 글을 버리기로 했다(저장된 글로 다시 열기) — 떠날 때 남기지 않는다. 그 뒤에 친 글은 다시 센다 */
  discard: () => void;
  /** 닫힌다 — 서버에 없는 글을 남기고 한 번 보낸다. 되든 안 되든 그 답까지 오면 끝난다 */
  stop: () => Promise<void>;
}

interface InFlight {
  sentText: string;
  changesSinceSend: ChangeSet; // 보낸 뒤의 고침 — 답의 표지를 그 위로 옮긴다
}

function buildInitialStatus(version: number): AutosaveStatus {
  return { state: "idle", version, savedAt: null, currentVersion: null, failure: null };
}

function isSameStatus(a: AutosaveStatus, b: AutosaveStatus): boolean {
  return a.state === b.state && a.version === b.version && a.savedAt === b.savedAt && a.currentVersion === b.currentVersion && a.failure === b.failure;
}

/**
 * 편집기 하나의 자동 저장 — 한 번에 요청 하나. stop()은 떠날 때 부른다: 저장 안 된 글을 남기고 한 번 보낸 뒤(보내는 중이면 그 답 뒤에 남은 글을),
 * 그 뒤로는 상태를 알리지 않는다. 시험을 위해 React 밖에 둔다.
 */
export function startAutosave({ view, baseVersion, save, onStatus, onSaved, onLeave, onAccepted }: AutosaveOptions): AutosaveController {
  let status = buildInitialStatus(baseVersion);
  let version = baseVersion;
  let inFlight: InFlight | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;
  let isSendAfterAnswer = false;
  let isStopped = false;
  let hasUnsaved = false; // 서버가 받은 글 뒤에 친 것이 있다. 상태로는 모른다 — 받기가 거절되어 충돌 · 읽기 전용이 된 때는 친 글이 없을 수 있다
  let forgetLeft: (() => void) | null = null; // 떠나며 남긴 글을 지운다 — 서버에 들어갔을 때만
  let finishLeaving: () => void = () => {};
  const left = new Promise<void>((resolve) => (finishLeaving = resolve));
  let waiters: ((result: FlushResult) => void)[] = []; // flush를 기다리는 호출
  const listener = new Compartment();

  function report(event: SaveEvent, patch: Partial<Omit<AutosaveStatus, "state" | "version">> = {}): void {
    const next = { ...status, ...patch, version: event.type === "saved" ? event.version : status.version, state: nextSaveState(status.state, event) };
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

  function startFlight(text: string): InFlight {
    const flight: InFlight = { sentText: text, changesSinceSend: ChangeSet.empty(text.length) };
    inFlight = flight;
    isSendAfterAnswer = false;
    return flight;
  }

  // 답을 기다리는 동안 친 글 — 곧바로 보내 달라고 했으면(Ctrl/Cmd+S · flush) 지금, 아니면 조용해진 뒤
  function sendRest(): void {
    if (status.state !== "dirty") return;
    if (isSendAfterAnswer) send();
    else schedule(AUTOSAVE_DELAY_MS);
  }

  function sendText(text: string): void {
    const flight = startFlight(text);
    report({ type: "send" });
    save({ source: text, base_version: version }).then(
      (result) => handleSaved(flight, result),
      (error: unknown) => handleFailed(error),
    );
  }

  function handleSaved(flight: InFlight, result: SaveSourceResult): void {
    inFlight = null;
    version = result.version; // 서버는 받았다 — 표지를 얹지 못해도 다음 저장은 새 version 위에
    onAccepted?.(version);
    hasUnsaved = !flight.changesSinceSend.empty; // 보낸 뒤 친 글만 남았다
    try {
      placeSaved(flight, result);
    } catch (error) {
      // 표지를 얹다 깨지면 "저장 중"에 멈추지 않게 실패로 — 글은 그대로 두고 다음 고침 · Ctrl/Cmd+S가 다시 보낸다(서버가 표지를 다시 단다). 원문은 싣지 않는다
      console.warn("autosave: the server markers could not be placed", { error: error instanceof Error ? error.name : null });
      if (isStopped) endLeaving();
      else report({ type: "failed" }, { failure: error, currentVersion: null });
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
    sendRest();
  }

  // 편집기가 닫혀 더 칠 수 없다 — 보내는 동안 친 글이 있으면 서버 표지를 얹은 글로 한 번 더 보낸다
  function sendRestAfterStop(flight: InFlight, changes: ChangeSpec[]): void {
    if (flight.changesSinceSend.empty) {
      endLeaving();
      return;
    }
    const doc = view.state.doc;
    sendText(ChangeSet.of(changes, doc.length).apply(doc).toString());
  }

  // 더 보낼 것도 기다릴 답도 없다 — 서버에 없는 글이 있으면 남긴 채로 둔다
  function endLeaving(): void {
    if (!hasUnsaved) forgetLeft?.();
    finishLeaving();
  }

  function handleFailed(error: unknown): void {
    inFlight = null;
    if (isStopped) {
      // 알릴 화면이 없다 — 원문은 싣지 않고 상태 코드만 남긴다. 글은 떠날 때 남겨 둔 것이 있다
      console.warn("autosave: the save sent on leaving the editor failed", { status: error instanceof ApiError ? error.status : null });
      endLeaving();
      return;
    }
    reportFailure(classifySaveFailure(error), error);
    if (status.state === "error" && shouldRetrySave(error)) schedule(AUTOSAVE_RETRY_MS);
  }

  function reportFailure(event: SaveEvent, error: unknown): void {
    report(event, { failure: error, currentVersion: event.type === "conflict" ? event.currentVersion : null });
  }

  async function applyServerWrite<T extends ServerWriteAnswer>(request: (version: number) => Promise<T>): Promise<T> {
    // 앞서 시작한 받기가 있으면 flush가 그 답까지 기다린다 — 함께 기다리던 다른 받기가 먼저 나갔으면 한 번 더
    do {
      const saved = await flush();
      if (!saved.ok) throw new UnsavedTypingError(saved.failure);
    } while (inFlight !== null || status.state !== "idle");
    const flight = startFlight(view.state.doc.toString()); // 요청이 나간 것으로 둬 그동안 자동 저장이 보내지 않는다
    report({ type: "server-write" });
    let answer: T;
    try {
      answer = await request(version);
    } catch (error) {
      refuseServerWrite(flight, error);
      throw error;
    }
    placeServerWrite(flight, answer);
    return answer;
  }

  function refuseServerWrite(flight: InFlight, error: unknown): void {
    inFlight = null;
    if (isStopped) {
      sendRestAfterStop(flight, []);
      return;
    }
    const event = classifySaveFailure(error);
    // 다른 곳에서 고쳤거나 더는 쓸 수 없는 원문이면 다음 저장도 같은 까닭으로 막힌다 — 지금 알린다. 그 밖의 거절에는 저장된 글이 그대로다
    if (event.type === "conflict" || event.type === "readonly") reportFailure(event, error);
    else report({ type: "server-write-refused" });
    sendRest();
  }

  function placeServerWrite(flight: InFlight, answer: ServerWriteAnswer): void {
    inFlight = null;
    version = answer.version; // 서버는 이미 썼다
    let changes: ChangeSpec[] | null = null;
    try {
      const mapped = mapServerEdits(answer.edits, flight.sentText.length, flight.changesSinceSend);
      if (mapped.length === answer.edits.length) changes = mapped; // 기다리는 사이 고친 글에 닿은 고침은 빠진다
      if (changes !== null && !isStopped) {
        view.dispatch(buildServerEditSpec(changes));
        clearHistory(view); // 서버가 바꾼 글 위에서 그 앞의 타자를 되돌리면 글이 깨진다 — 받은 것은 받기 취소로 되돌린다
      }
    } catch (error) {
      changes = null;
      console.warn("autosave: the text the server wrote could not be placed", { error: error instanceof Error ? error.name : null });
    }
    if (changes === null) {
      // 편집기 글이 서버 글과 어긋났다 — 이대로 저장하면 받은 글을 덮는다. 충돌로 두어 저장을 멈추고 저장된 글로 다시 열게 한다
      const conflict = new ApiError(409, "version_conflict", { current_version: version }, "the text the server wrote could not be placed");
      reportFailure({ type: "conflict", currentVersion: version }, conflict);
      if (isStopped) endLeaving();
    } else {
      onAccepted?.(version);
      if (isStopped) {
        sendRestAfterStop(flight, changes);
        return;
      }
      report({ type: "saved", version }, { savedAt: answer.saved_at, currentVersion: null, failure: null });
      sendRest();
    }
  }

  function handleUpdate(update: ViewUpdate): void {
    if (!update.docChanged || isStopped) return;
    for (const transaction of update.transactions) {
      if (!transaction.docChanged) continue;
      if (inFlight !== null) inFlight.changesSinceSend = inFlight.changesSinceSend.compose(transaction.changes);
      if (transaction.annotation(serverEditAnnotation)) continue;
      hasUnsaved = true;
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

  function flush(): Promise<FlushResult> {
    if (isStopped) return Promise.resolve({ ok: false, failure: null });
    if (status.state === "idle" && inFlight === null) return Promise.resolve({ ok: true });
    // 충돌 · 읽기 전용은 끝 상태 — 보낼 길이 없다
    if (status.state === "conflict" || status.state === "readonly") return Promise.resolve({ ok: false, failure: status.failure });
    return new Promise<FlushResult>((resolve) => {
      waiters.push(resolve);
      saveNow();
    });
  }

  return {
    saveNow,
    flush,
    applyServerWrite,
    readVersion: () => version,
    hasUnsaved: () => hasUnsaved,
    discard() {
      hasUnsaved = false;
    },
    stop() {
      if (isStopped) return left;
      isStopped = true;
      const leaving = waiters; // 떠나는 화면은 더 기다리지 않는다
      waiters = [];
      for (const resolve of leaving) resolve({ ok: false, failure: null });
      clearTimer();
      view.dispatch({ effects: listener.reconfigure([]) });
      if (hasUnsaved) forgetLeft = onLeave?.(view.state.doc.toString()) ?? null; // 보내기 전에 — 답이 오지 않거나 창이 먼저 닫힐 수 있다
      send();
      if (inFlight === null) endLeaving(); // 보낼 것이 없거나, 보낼 길이 없다(충돌 · 읽기 전용)
      return left;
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
  onLeave?: AutosaveOptions["onLeave"]; // 서버에 없는 글을 둔 채 화면을 떠날 때
  onAccepted?: AutosaveOptions["onAccepted"]; // 서버가 이 글을 이 version으로 가졌다 — 화면을 떠난 뒤에도
  onNotDraft?: () => void; // 판이 이미 초안이 아니라 저장 · 받기가 거절됐다 — 화면의 판이 낡았다
}

export interface UseAutosaveResult {
  state: SaveState;
  savedAt: string | null;
  saveNow: () => void;
  flush: () => Promise<FlushResult>; // 편집기가 없거나 쓸 수 없는 원문이면 보낼 글이 없어 곧바로 ok
  readVersion: () => number | null;
  syncedVersion: number | null; // 편집기 글이 서버의 이 version과 똑같다 — 저장 안 된 글이 있으면 null. 저장된 글 기준의 자리(의견)를 이때만 놓는다
  applyServerWrite: AutosaveController["applyServerWrite"]; // 그동안 isServerWriting — 부르는 쪽이 편집기를 읽기 전용으로 그린다
  discard: () => void; // 지금 글을 버리기로 했다 — 떠날 때 남기지 않는다
  isServerWriting: boolean;
  currentVersion: number | null; // 충돌일 때 서버의 지금 판 번호
  failure: unknown;
}

export function useAutosave({ revisionId, lang, view, initialVersion, canWrite, onSaved, onLeave, onAccepted, onNotDraft }: UseAutosaveOptions): UseAutosaveResult {
  const [status, setStatus] = useState<AutosaveStatus>(() => buildInitialStatus(initialVersion));
  const [serverWrites, setServerWrites] = useState(0); // 답을 기다리는 받기 수 — 잇달아 누르면 둘 이상
  const controllerRef = useRef<AutosaveController | null>(null);
  const state = canWrite ? status.state : "readonly";
  // 부르는 쪽의 최신 처리기를 부른다 — 바뀔 때마다 제어기를 다시 만들지 않게
  const handleSaved = useEffectEvent((source: string) => onSaved?.(source));
  const handleLeave = useEffectEvent((source: string) => onLeave?.(source) ?? (() => {}));
  const handleAccepted = useEffectEvent((version: number) => onAccepted?.(version));
  const handleStatus = useEffectEvent((next: AutosaveStatus) => {
    setStatus(next);
    if (isStateRefusal(next.failure)) onNotDraft?.(); // 읽기 전용은 끝 상태라 한 번만 온다
  });

  useEffect(() => {
    if (!view || !canWrite) return;
    const controller = startAutosave({
      view,
      baseVersion: initialVersion,
      save: (body) => saveSource(revisionId, lang, body),
      onStatus: (next) => handleStatus(next),
      onSaved: (source) => handleSaved(source),
      onLeave: (source) => handleLeave(source),
      onAccepted: (version) => handleAccepted(version),
    });
    controllerRef.current = controller;
    return () => {
      controllerRef.current = null;
      trackLastSave(revisionId, lang, endWithin(controller.stop(), LAST_SAVE_WAIT_MS));
    };
  }, [view, canWrite, revisionId, lang, initialVersion]);

  useEffect(() => {
    // 서버에 없는 글이 있으면 묻는다 — 남이 얼려 읽기 전용이 된 뒤에도
    function handleBeforeUnload(event: BeforeUnloadEvent) {
      if (controllerRef.current?.hasUnsaved()) event.preventDefault();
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

  async function applyServerWrite<T extends ServerWriteAnswer>(request: (version: number) => Promise<T>): Promise<T> {
    const controller = controllerRef.current;
    if (!controller) throw new Error("autosave: this source is not open for writing");
    flushSync(() => setServerWrites((count) => count + 1)); // 다음 타자보다 먼저 잠근다 — 저장이 끝난 뒤 친 글이 요청에서 빠지지 않게
    try {
      return await controller.applyServerWrite(request);
    } finally {
      setServerWrites((count) => count - 1);
    }
  }

  return {
    state,
    savedAt: status.savedAt,
    saveNow: () => controllerRef.current?.saveNow(),
    flush: () => controllerRef.current?.flush() ?? Promise.resolve({ ok: true }),
    readVersion: () => controllerRef.current?.readVersion() ?? null,
    syncedVersion: status.state === "idle" ? status.version : null,
    applyServerWrite,
    discard: () => controllerRef.current?.discard(),
    isServerWriting: serverWrites > 0,
    currentVersion: status.currentVersion,
    failure: status.failure,
  };
}
