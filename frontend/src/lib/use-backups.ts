// Backups 탭의 읽기 훅 — 목록 · 실행 기록을 읽고, 요청이 남아 있는 동안 몇 초마다 다시 읽는다. 다시 읽기가 실패해도 지난 자료를 두고 오류만 따로 알리며(타이머는 마지막으로 안 pending으로 계속), 읽는 중에는 다음 바퀴를 건너뛴다. effect · 타이머는 여기에만 둔다.
// 출처: sop-archivist eec50a98(실패해도 멈추지 않음) · 4b3465b0(진행 중 읽기를 끊지 않음), 2026-12-22.
"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { listBackups, listBatchRuns, type BackupList, type BatchRun } from "./api-admin";

export const BACKUPS_POLL_MS = 3000; // 요청이 남아 있는 동안 다시 읽는 간격

export type BackupsView = [BackupList, BatchRun[]];

export function loadBackupsView(): Promise<BackupsView> {
  return Promise.all([listBackups(), listBatchRuns()]);
}

interface ReadState {
  data: BackupsView | null;
  error: unknown;
  isFetching: boolean;
}

export interface BackupsResource {
  data: BackupsView | null;
  /** 가장 최근 읽기의 오류 — 실패해도 data는 지난 자료 그대로 */
  error: unknown;
  /** 첫 읽기를 기다리는 중(자료도 오류도 아직 없음) */
  isLoading: boolean;
  /** 지금 읽는 중 */
  isFetching: boolean;
  /** 읽는 중이면 그 읽기가 끝난 뒤 한 번 더 읽는다 — 요청 뒤의 답이 늘 더 새롭다 */
  reload: () => void;
}

export function useBackups(load: () => Promise<BackupsView> = loadBackupsView, pollMs: number = BACKUPS_POLL_MS): BackupsResource {
  const [state, setState] = useState<ReadState>({ data: null, error: null, isFetching: false });
  const isInFlight = useRef(false);
  const isQueued = useRef(false);

  const loadRef = useRef(load);
  useEffect(() => {
    loadRef.current = load; // 부르는 쪽이 매 렌더 새 함수를 줘도 읽기는 늘 최신 것을 쓴다
  });

  const read = useCallback(async (): Promise<void> => {
    if (isInFlight.current) return; // 3초보다 느린 답도 끝내 닿는다 — 진행 중 읽기를 끊지 않는다
    isInFlight.current = true;
    setState((prev) => ({ ...prev, isFetching: true }));
    try {
      const data = await loadRef.current();
      setState({ data, error: null, isFetching: false });
    } catch (error) {
      setState((prev) => ({ data: prev.data, error, isFetching: false }));
    } finally {
      isInFlight.current = false;
    }
    if (isQueued.current) {
      isQueued.current = false;
      await read();
    }
  }, []);
  const reload = useCallback(() => {
    if (isInFlight.current) isQueued.current = true;
    else void read();
  }, [read]);

  const isPending = state.data?.[0].pending != null;
  useEffect(() => {
    void read();
  }, [read]);
  useEffect(() => {
    if (!isPending) return;
    const timer = setInterval(() => void read(), pollMs);
    return () => clearInterval(timer);
  }, [isPending, pollMs, read]);

  return {
    data: state.data,
    error: state.error,
    isLoading: state.data === null && state.error === null,
    isFetching: state.isFetching,
    reload,
  };
}
