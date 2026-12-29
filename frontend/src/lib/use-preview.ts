// 서버 미리보기 — 조용해지면 지금 글을 보내 HTML · 검사 · 블록을 받고, 보인 미리보기(또는 다른 요청)의 글 이후 친 글을 따라가 서버 고침 · 줄을 지금 글로 옮긴다.
// 타이머 · 편집기 듣기는 이 파일에만 둔다(ESLint — effect · 타이머는 공용 훅에만).
import { ChangeSet, Compartment, StateEffect, type ChangeSpec, type Line, type Text } from "@codemirror/state";
import { EditorView, type ViewUpdate } from "@codemirror/view";
import { useEffect, useMemo, useRef, useState } from "react";

import type { DocLang, TextEdit } from "./api-documents";
import { createPreview, type BlockInfo, type ChapterGuide, type Issue, type NumberedLine, type PreviewOut, type TableWidths, type TextPlace } from "./api-preview";
import { mapServerEdits } from "./editor-sync";
import { buildLinkPlaces, type LinkPlaces } from "./link-model";
import { findSourcePos, findTextSpot, type TextSpot } from "./text-places";

export const PREVIEW_DELAY_MS = 400; // 마지막 타자 뒤 미리보기 요청 — 줄이면 서버 부하, 늘리면 늦게 보인다

export interface PreviewStatus {
  result: PreviewOut | null; // 보이는 미리보기 — 실패해도 앞의 것을 둔다
  pending: boolean; // 보인 것이 지금 글의 미리보기가 아니다(기다리는 중 · 받는 중)
  error: unknown; // 마지막 요청의 실패, 다음 답이 오면 null
}

/** 서버에 보낸 글의 줄 하나가 지금 있는 곳 */
export interface LineNow {
  line: number; // 지금 글에서 몇째 줄(0부터)
  from: number;
  to: number;
  text: string;
  sentText: string; // 보낸 때의 그 줄 — text와 다르면 그사이 고쳤다
}

/** 서버에 보낸 글 하나와 그 뒤의 고침 — 서버가 그 글 기준으로 준 위치를 지금 글로 옮긴다 */
export interface EditTracker {
  readonly source: string; // 따라가기를 시작한 때의 글 — 이것을 서버에 보낸다
  mapRange: (from: number, to: number) => { from: number; to: number } | null; // 범위 안쪽을 고쳤으면 null, 양 끝에 붙은 글(표 위 표지 줄 등)은 범위 밖
  findLinePos: (line: number) => number;
  readLine: (line: number) => LineNow;
  stop: () => void;
}

export interface PreviewOptions {
  view: EditorView;
  request: (source: string, signal: AbortSignal) => Promise<PreviewOut>;
  onStatus: (status: PreviewStatus) => void;
}

export interface PreviewController {
  mapEdits: (edits: readonly TextEdit[]) => ChangeSpec[]; // 보인 미리보기 글 기준 고침 → 지금 글(친 글과 닿는 고침은 버린다)
  findLinePos: (line: number) => number | null; // 보인 미리보기 글의 줄 → 지금 글의 그 줄 머리, 보인 것이 없으면 null
  readLine: (line: number) => LineNow | null; // 보인 미리보기 글의 줄이 지금은 어떤 글인지, 보인 것이 없으면 null
  readBlocks: () => BlockInfo[]; // 보인 미리보기의 블록 — 렌더 밖(편집기 확장 · 창)에서 최신을 읽는다
  findTextPos: (spot: TextSpot) => number | null; // 보인 미리보기의 글자 → 지금 글의 자리, 모르면 null
  findSpotAt: (pos: number) => TextSpot | null; // 지금 글의 자리 → 보인 미리보기의 글자, 그 뒤 친 줄이거나 글이 없는 줄이면 null
  trackEdits: () => EditTracker;
  /** 보인 것이 있으면 참 — 첫 미리보기 전이면 그것이 올 때까지. 받지 못하면 까닭을 던지고(다시 부르면 다시 청한다), 편집기가 내려가면 거짓 */
  waitForShown: () => Promise<boolean>;
  stop: () => void;
}

interface Waiter {
  resolve: (isShown: boolean) => void;
  reject: (error: unknown) => void;
}

interface TrackedText {
  doc: Text;
  changes: ChangeSet;
}

const INITIAL_PREVIEW_STATUS: PreviewStatus = { result: null, pending: true, error: null };

function mapTrackedEdits(tracked: TrackedText, edits: readonly TextEdit[]): ChangeSpec[] {
  return mapServerEdits(edits, tracked.doc.length, tracked.changes);
}

function getSentLine(tracked: TrackedText, line: number): Line {
  return tracked.doc.line(Math.min(Math.max(Math.floor(line), 0) + 1, tracked.doc.lines));
}

function findTrackedLinePos(tracked: TrackedText, line: number): number {
  return tracked.changes.mapPos(getSentLine(tracked, line).from, -1); // 줄 머리에 친 글은 그 줄 안 — 머리는 친 글 앞
}

function readTrackedLine(tracked: TrackedText, doc: Text, line: number): LineNow {
  const sent = getSentLine(tracked, line);
  const now = doc.lineAt(tracked.changes.mapPos(sent.from, 1)); // 줄 머리에서 Enter를 쳤으면 새 빈 줄이 아니라 밀려난 그 줄
  return { line: now.number - 1, from: now.from, to: now.to, text: now.text, sentText: sent.text };
}

// 양 끝에 붙은 글(표 위에 단 표지 줄 등)은 범위 밖으로 두고, 안쪽이 고쳐졌으면 null
function mapTrackedRange(tracked: TrackedText, from: number, to: number): { from: number; to: number } | null {
  const isTouched = to - from > 1 ? tracked.changes.touchesRange(from + 1, to - 1) : tracked.changes.touchesRange(from, to);
  if (isTouched) return null;
  return { from: tracked.changes.mapPos(from, 1), to: tracked.changes.mapPos(to, -1) };
}

function isSameStatus(a: PreviewStatus, b: PreviewStatus): boolean {
  return a.result === b.result && a.pending === b.pending && a.error === b.error;
}

/**
 * 편집기 하나의 미리보기 — 열면 바로 한 번, 그 뒤로는 타자가 PREVIEW_DELAY_MS 조용하면 보낸다. 요청마다 번호를 달고 늦게 온 옛 답은 버리며,
 * 새 요청이 나가면 옛 요청을 끊는다. 시험을 위해 React 밖에 둔다.
 */
export function startPreview({ view, request, onStatus }: PreviewOptions): PreviewController {
  let status = INITIAL_PREVIEW_STATUS;
  let seq = 0;
  let inFlight: { tracked: TrackedText; abort: AbortController } | null = null;
  let shown: TrackedText | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;
  let isStopped = false;
  let waiters: Waiter[] = []; // 첫 미리보기를 기다리는 호출
  const tracked = new Set<TrackedText>(); // 친 글을 이어 붙일 글들 — 받는 중인 요청 · 보인 미리보기 · 다른 요청
  const listener = new Compartment();

  function report(patch: Partial<PreviewStatus>): void {
    const next = { ...status, ...patch };
    if (isSameStatus(next, status)) return; // 타자마다 다시 그리지 않게
    status = next;
    if (!isStopped) onStatus(next);
  }

  function trackNow(): TrackedText {
    const text: TrackedText = { doc: view.state.doc, changes: ChangeSet.empty(view.state.doc.length) };
    tracked.add(text);
    return text;
  }

  function clearTimer(): void {
    if (timer === null) return;
    clearTimeout(timer);
    timer = null;
  }

  function settleWaiters(settle: (waiter: Waiter) => void): void {
    const settled = waiters;
    waiters = [];
    settled.forEach(settle);
  }

  function send(): void {
    clearTimer();
    if (inFlight !== null) {
      inFlight.abort.abort();
      tracked.delete(inFlight.tracked);
    }
    seq += 1;
    const sent = seq;
    const flight = { tracked: trackNow(), abort: new AbortController() };
    inFlight = flight;
    report({ pending: true });
    request(flight.tracked.doc.toString(), flight.abort.signal).then(
      (result) => {
        if (sent !== seq || isStopped) return; // 끊었거나 늦게 온 옛 답
        inFlight = null;
        if (shown !== null) tracked.delete(shown);
        shown = flight.tracked;
        report({ result, pending: timer !== null, error: null });
        settleWaiters(({ resolve }) => resolve(true));
      },
      (error: unknown) => {
        if (sent !== seq || isStopped) return;
        inFlight = null;
        tracked.delete(flight.tracked);
        report({ pending: timer !== null, error });
        if (timer === null) settleWaiters(({ reject }) => reject(error)); // 그 뒤 친 글의 요청이 남았으면 그 답까지 기다린다
      },
    );
  }

  function readTexts(): readonly TextPlace[] {
    return status.result?.texts ?? [];
  }

  function handleUpdate(update: ViewUpdate): void {
    if (!update.docChanged || isStopped) return;
    for (const text of tracked) text.changes = text.changes.compose(update.changes);
    clearTimer();
    timer = setTimeout(send, PREVIEW_DELAY_MS);
    report({ pending: true });
  }

  view.dispatch({ effects: StateEffect.appendConfig.of(listener.of(EditorView.updateListener.of(handleUpdate))) });
  send();

  return {
    mapEdits: (edits) => (shown === null ? [] : mapTrackedEdits(shown, edits)),
    findLinePos: (line) => (shown === null ? null : findTrackedLinePos(shown, line)),
    readLine: (line) => (shown === null ? null : readTrackedLine(shown, view.state.doc, line)),
    readBlocks: () => status.result?.blocks ?? [],
    findTextPos(spot) {
      const pos = shown === null ? null : findSourcePos(readTexts(), spot);
      return shown === null || pos === null ? null : shown.changes.mapPos(pos, -1);
    },
    findSpotAt: (pos) => (shown === null ? null : findTextSpot(readTexts(), shown.doc, shown.changes.invertedDesc.mapPos(pos, -1))),
    trackEdits() {
      const text = trackNow();
      return {
        source: text.doc.toString(),
        mapRange: (from, to) => mapTrackedRange(text, from, to),
        findLinePos: (line) => findTrackedLinePos(text, line),
        readLine: (line) => readTrackedLine(text, view.state.doc, line),
        stop: () => tracked.delete(text),
      };
    },
    waitForShown() {
      if (isStopped) return Promise.resolve(false);
      if (shown !== null) return Promise.resolve(true);
      const waiting = new Promise<boolean>((resolve, reject) => waiters.push({ resolve, reject }));
      if (inFlight === null && timer === null) send(); // 앞의 요청이 실패한 채다
      return waiting;
    },
    stop() {
      if (isStopped) return;
      isStopped = true;
      settleWaiters(({ resolve }) => resolve(false));
      clearTimer();
      inFlight?.abort.abort();
      tracked.clear();
      view.dispatch({ effects: listener.reconfigure([]) });
    },
  };
}

export interface UsePreviewOptions {
  revisionId: number;
  lang: DocLang;
  view: EditorView | null;
}

export interface UsePreviewResult {
  html: string;
  checks: Issue[];
  blocks: BlockInfo[];
  numbers: readonly NumberedLine[];
  guides: readonly ChapterGuide[];
  tables: readonly TableWidths[]; // 표마다의 열 폭
  places: LinkPlaces; // 문서 안 링크가 갈 수 있는 곳 — 답마다 하나
  pending: boolean;
  error: unknown;
  isLoaded: boolean; // 첫 미리보기가 왔다 — 그전에만 "불러오는 중"
  mapEdits: (edits: readonly TextEdit[]) => ChangeSpec[];
  findLinePos: (line: number) => number | null;
  readLine: PreviewController["readLine"];
  readBlocks: () => BlockInfo[]; // 보인 미리보기의 블록 — blocks와 같되 낡은 렌더의 함수에서도 최신
  findTextPos: PreviewController["findTextPos"];
  findSpotAt: PreviewController["findSpotAt"];
  trackEdits: () => EditTracker | null; // 편집기가 없으면 null
  waitForShown: PreviewController["waitForShown"]; // 편집기가 없으면 거짓
}

const NO_NUMBERS: readonly NumberedLine[] = []; // 답이 없는 동안에도 같은 것 — 번호를 놓는 효과가 그릴 때마다 돌지 않게
export const NO_GUIDES: readonly ChapterGuide[] = [];
const NO_TABLES: readonly TableWidths[] = [];

export function usePreview({ revisionId, lang, view }: UsePreviewOptions): UsePreviewResult {
  const [status, setStatus] = useState<PreviewStatus>(INITIAL_PREVIEW_STATUS);
  const controllerRef = useRef<PreviewController | null>(null);

  useEffect(() => {
    if (!view) return;
    const controller = startPreview({
      view,
      request: (source, signal) => createPreview(revisionId, lang, source, signal),
      onStatus: setStatus,
    });
    controllerRef.current = controller;
    return () => {
      controllerRef.current = null;
      controller.stop();
    };
  }, [view, revisionId, lang]);
  const places = useMemo(() => buildLinkPlaces(status.result), [status.result]);

  return {
    html: status.result?.html ?? "",
    checks: status.result?.checks ?? [],
    blocks: status.result?.blocks ?? [],
    numbers: status.result?.numbers ?? NO_NUMBERS,
    guides: status.result?.guides ?? NO_GUIDES,
    tables: status.result?.tables ?? NO_TABLES,
    places,
    pending: status.pending,
    error: status.error,
    isLoaded: status.result !== null,
    mapEdits: (edits) => controllerRef.current?.mapEdits(edits) ?? [],
    findLinePos: (line) => controllerRef.current?.findLinePos(line) ?? null,
    readLine: (line) => controllerRef.current?.readLine(line) ?? null,
    readBlocks: () => controllerRef.current?.readBlocks() ?? [],
    findTextPos: (spot) => controllerRef.current?.findTextPos(spot) ?? null,
    findSpotAt: (pos) => controllerRef.current?.findSpotAt(pos) ?? null,
    trackEdits: () => controllerRef.current?.trackEdits() ?? null,
    waitForShown: () => controllerRef.current?.waitForShown() ?? Promise.resolve(false),
  };
}
