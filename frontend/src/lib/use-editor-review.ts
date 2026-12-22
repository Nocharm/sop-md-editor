// 편집 화면의 검토 — 차수와 이 언어의 의견을 읽고, 원문에 의견 자리를 칠하고, 고른 카드와 원문을 잇고, 카드의 부탁(답글 · 거절 · 받기 …)을 보낸다. effect는 여기에만 둔다.
// 의견의 자리는 서버가 저장된 글에서 찾은 것이다 — 편집기 글이 바로 그 version일 때만(syncedVersion) 새로 놓고, 저장 안 된 글이 있으면 놓아 둔 표시가 친 글을 따라간다(cm-review-marks).
"use client";

import type { EditorView } from "@codemirror/view";
import { useEffect, useEffectEvent, useRef, useState } from "react";

import type { DocLang } from "./api-documents";
import {
  acceptThread,
  getReviewOverview,
  listThreads,
  unacceptThread,
  type ActiveRound,
  type ReviewOverview,
  type RoundView,
  type ThreadView,
} from "./api-review";
import { placeReviewThreads, revealReviewThread, selectReviewThread } from "./cm-review-marks";
import { isAnswerLost } from "./review-errors";
import { pickActiveRound, pickNextThread, placeThread, type ThreadRequest } from "./review-model";
import { sendThreadRequest } from "./thread-requests";
import type { UseAutosaveResult } from "./use-autosave";
import { useKeptResource } from "./use-kept-resource";
import { useOnVisible } from "./use-on-visible";

export interface EditorReviewOptions {
  revisionId: number;
  lang: DocLang;
  view: EditorView | null;
  autosave: Pick<UseAutosaveResult, "syncedVersion" | "applyServerWrite">;
  requestedThreadId: number | null; // 주소의 ?thread — 열 때 고른 채로
  isShown: boolean; // 의견 칸이 보인다 — 고른 의견은 그동안만 진하게 칠한다
  onSourceMoved: () => void; // 답을 못 받은 받기가 원문을 이미 바꿨다 — 저장된 글로 다시 열어 달라(저장 안 된 글은 없다)
}

export interface EditorReview {
  overview: ReviewOverview | null;
  overviewError: unknown;
  round: (RoundView & ActiveRound) | null; // 지금 차수(초안 · 열림)
  threads: ThreadView[] | null; // null = 아직 못 읽음
  threadsError: unknown;
  selectedId: number | null;
  revealKey: string | null; // 고를 때마다 새 값 — 의견 칸이 그 카드로 굴린다
  selectThread: (id: number | null) => void;
  selectMarked: (ids: readonly number[]) => void; // 원문의 칠한 글을 눌렀다 — 겹쳐 있으면 다시 누를 때 다음 것
  sendRequest: (thread: ThreadView, request: ThreadRequest) => Promise<void>; // 못 하면 까닭을 던진다 — 카드가 보인다
  placeCreated: (thread: ThreadView) => void; // 방금 남긴 의견 — 목록에 얹고 고른다(기다리는 사이 다른 카드를 골랐으면 그대로)
  placeRound: (round: RoundView) => void;
  reload: () => void;
}

interface ThreadSelection {
  id: number | null;
  count: number; // 같은 카드를 다시 골라도 그 글로 굴리게
  isFromSource: boolean; // 원문을 눌러 골랐다 — 누른 글이 손 밑에서 움직이지 않게 원문은 굴리지 않는다
}

export function useEditorReview({ revisionId, lang, view, autosave, requestedThreadId, isShown, onSourceMoved }: EditorReviewOptions): EditorReview {
  const { syncedVersion } = autosave;
  const overview = useKeptResource(`review-${revisionId}`, () => getReviewOverview(revisionId));
  const threads = useKeptResource(`review-threads-${revisionId}-${lang}`, () => listThreads(revisionId, lang));
  const [selection, setSelection] = useState<ThreadSelection>({ id: requestedThreadId, count: 0, isFromSource: false });

  const list = threads.data?.threads ?? null;
  const readVersion = threads.data?.versions[lang] ?? null; // 의견의 자리를 찾은 원문의 version
  const placeable = syncedVersion !== null && readVersion === syncedVersion ? list : null;
  const round = pickActiveRound(overview.data?.rounds ?? []);
  const selected = list?.find((thread) => thread.id === selection.id) ?? null;
  const revealKey = selected ? `${selected.id}-${selection.count}` : null;
  const shownId = isShown ? selection.id : null;

  // 저장하고 나면 새 글에서 자리를 다시 찾은 목록을 읽는다 — 낡은 의견도 그때 드러난다. 읽는 중이면 그 답을 보고, 저장보다 앞선 글의 답이면 그때 읽는다
  const caughtUpFor = useRef<number | null>(null); // 이 version 때문에 이미 다시 읽었다 — 서버가 계속 낮은 version을 주어도(DB를 되살린 뒤) 되풀이하지 않게
  const catchUp = useEffectEvent(() => {
    const hasReview = round !== null || (list !== null && list.length > 0); // 검토를 연 적 없는 판에서는 저장마다 읽지 않는다
    const isBehind = readVersion !== null && syncedVersion !== null && readVersion < syncedVersion;
    if (!hasReview || !isBehind || threads.isFetching || caughtUpFor.current === syncedVersion) return;
    caughtUpFor.current = syncedVersion;
    threads.reload();
  });
  useEffect(() => {
    catchUp();
  }, [syncedVersion, threads.data]);

  // 받기의 답만 끊겼으면 다시 읽은 의견이 답을 대신한다 — 그 원문이 이 편집기보다 새것이면 서버는 이미 썼다. 그대로 치면 다음 저장이 충돌하니 저장된 글로 다시 연다.
  // 저장 안 된 글이 있으면(그 사이 쳤다) 열지 않고 충돌 막대에 맡긴다
  const isWriteUnsure = useRef(false);
  const settleWrite = useEffectEvent(() => {
    if (!isWriteUnsure.current || threads.isFetching || threads.error !== null || readVersion === null || syncedVersion === null) return;
    isWriteUnsure.current = false;
    if (readVersion > syncedVersion) onSourceMoved();
  });
  useEffect(() => {
    settleWrite();
  }, [syncedVersion, threads.data, threads.isFetching]);

  useEffect(() => {
    if (view && placeable) view.dispatch({ effects: placeReviewThreads.of(placeable) });
  }, [view, placeable]);

  useEffect(() => {
    view?.dispatch({ effects: selectReviewThread.of(shownId) });
  }, [view, shownId]);

  const revealSelected = useEffectEvent(() => {
    if (view && selected && !selection.isFromSource) revealReviewThread(view, selected);
  });
  useEffect(() => {
    if (view && revealKey !== null) revealSelected();
  }, [view, revealKey]);

  // 다른 탭에 있던 사이 검토자가 단 의견
  useOnVisible(() => {
    overview.reload();
    threads.reload();
  });

  function select(id: number | null, isFromSource: boolean) {
    setSelection(({ count }) => ({ id, count: count + 1, isFromSource }));
  }

  function selectMarked(ids: readonly number[]) {
    const next = pickNextThread((list ?? []).filter((thread) => ids.includes(thread.id)), selection.id);
    if (next) select(next.id, true);
  }

  // 서버 답을 목록에 얹고 다시 읽는다 — 의견째 지워졌으면(null) 뺀다
  function placeAnswer(id: number, answer: ThreadView | null) {
    threads.update((current) => ({
      ...current,
      threads: answer ? placeThread(current.threads, answer) : current.threads.filter((thread) => thread.id !== id),
    }));
    overview.reload(); // 그 사이 남이 차수를 닫거나 바꿨으면 새 의견 단추 · 요약을 맞춘다
  }

  function placeCreated(created: ThreadView) {
    placeAnswer(created.id, created);
    setSelection((current) => (current.id === null ? { id: created.id, count: current.count + 1, isFromSource: false } : current));
  }

  function placeRound(changed: RoundView) {
    overview.update((current) => {
      const isKnown = current.rounds.some(({ id }) => id === changed.id);
      return { ...current, rounds: isKnown ? current.rounds.map((entry) => (entry.id === changed.id ? changed : entry)) : [changed, ...current.rounds] };
    });
  }

  // 원문을 쓰는 일은 저장과 한 줄로(applyServerWrite) — 친 글을 먼저 저장하고, 서버가 바꾼 글을 얹는다. 제안 글은 카드에서 본 그대로 보내 그 사이 고친 제안을 모르고 받지 않는다
  async function writeSource(thread: ThreadView, type: "accept" | "unaccept"): Promise<void> {
    const applied = await autosave.applyServerWrite((version) =>
      type === "accept" ? acceptThread(thread.id, version, thread.suggestion_text ?? "") : unacceptThread(thread.id, version),
    );
    placeAnswer(thread.id, applied.thread);
    select(thread.id, false); // 바뀐 글이 보이게
  }

  async function sendRequest(thread: ThreadView, request: ThreadRequest): Promise<void> {
    try {
      if (request.type === "accept" || request.type === "unaccept") await writeSource(thread, request.type);
      else placeAnswer(thread.id, await sendThreadRequest(thread, request));
    } catch (error) {
      if ((request.type === "accept" || request.type === "unaccept") && isAnswerLost(error)) isWriteUnsure.current = true;
      threads.reload(); // 남이 먼저 처리했거나 제안을 고쳤을 수 있고, 답을 못 받았어도 서버는 했을 수 있다 — 카드를 서버와 맞춘다
      throw error;
    }
  }

  return {
    overview: overview.data,
    overviewError: overview.error,
    round,
    threads: list,
    threadsError: threads.error,
    selectedId: selection.id,
    revealKey,
    selectThread: (id) => select(id, false),
    selectMarked,
    sendRequest,
    placeCreated,
    placeRound,
    reload() {
      overview.reload();
      threads.reload();
    },
  };
}
