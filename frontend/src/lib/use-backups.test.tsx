// use-backups 시험 — 받기가 한 번 실패해도 지난 자료를 두고 오류만 따로 알리며 타이머는 계속 돎, 진행 중인 받기는 다음 바퀴가 끊지 않음, 받는 중 reload는 끝난 뒤 한 번 더.
import { act } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { BackupList } from "./api-admin";
import { clickTestId, installDomHarness, readTestId, renderUi } from "@/test-utils/dom-harness";

import { useBackups, type BackupsView } from "./use-backups";

installDomHarness();

interface Deferred<T> {
  promise: Promise<T>;
  resolve: (value: T) => void;
  reject: (reason: unknown) => void;
}

function defer<T>(): Deferred<T> {
  let resolve!: (value: T) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<T>((onResolve, onReject) => {
    resolve = onResolve;
    reject = onReject;
  });
  return { promise, resolve, reject };
}

function makeView(isPending: boolean): BackupsView {
  const list: BackupList = {
    state: "ready",
    files: [],
    days: [],
    next_at: null,
    pending: isPending ? { stage: "running", since: "2026-12-22T06:00:00+09:00", age_seconds: 5 } : null,
    failed: null,
  };
  return [list, []];
}

function Probe({ load }: { load: () => Promise<BackupsView> }) {
  const backups = useBackups(load);
  return (
    <div>
      <p data-testid="pending">{String(backups.data?.[0].pending != null)}</p>
      <p data-testid="has-data">{String(backups.data !== null)}</p>
      <p data-testid="error">{backups.error ? "error" : "none"}</p>
      <p data-testid="fetching">{String(backups.isFetching)}</p>
      <button type="button" data-testid="reload" onClick={backups.reload}>
        reload
      </button>
    </div>
  );
}

async function advance(ms: number): Promise<void> {
  await act(async () => {
    vi.advanceTimersByTime(ms);
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

describe("useBackups", () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] }); // setTimeout stays real — renderUi's settle waits on it
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("keeps the last data and keeps polling when a re-read fails, and clears the error on the next answer", async () => {
    const load = vi
      .fn<() => Promise<BackupsView>>()
      .mockResolvedValueOnce(makeView(true))
      .mockRejectedValueOnce(new Error("network"))
      .mockResolvedValueOnce(makeView(false));
    await renderUi(<Probe load={load} />);
    await advance(0);
    expect(readTestId("pending")).toBe("true");

    await advance(3000);
    expect(readTestId("has-data")).toBe("true");
    expect(readTestId("pending")).toBe("true");
    expect(readTestId("error")).toBe("error");

    await advance(3000);
    expect(load).toHaveBeenCalledTimes(3);
    expect(readTestId("pending")).toBe("false");
    expect(readTestId("error")).toBe("none");

    await advance(9000);
    expect(load).toHaveBeenCalledTimes(3);
  });

  it("does not start another read while one is in flight, so a slow answer still lands", async () => {
    const first = defer<BackupsView>();
    const second = defer<BackupsView>();
    const load = vi.fn<() => Promise<BackupsView>>().mockReturnValueOnce(Promise.resolve(makeView(true))).mockReturnValueOnce(second.promise);
    void first;
    await renderUi(<Probe load={load} />);
    await advance(0);

    await advance(3000);
    expect(load).toHaveBeenCalledTimes(2);
    await advance(9000);
    expect(load).toHaveBeenCalledTimes(2);
    expect(readTestId("fetching")).toBe("true");

    await act(async () => {
      second.resolve(makeView(false));
    });
    expect(readTestId("fetching")).toBe("false");
    expect(readTestId("pending")).toBe("false");
  });

  it("reads once more after a read in flight when reload is called, so the answer is newer than the request", async () => {
    const first = defer<BackupsView>();
    const load = vi.fn<() => Promise<BackupsView>>().mockReturnValueOnce(first.promise).mockResolvedValueOnce(makeView(true));
    await renderUi(<Probe load={load} />);
    await clickTestId("reload");
    expect(load).toHaveBeenCalledTimes(1);

    await act(async () => {
      first.resolve(makeView(false));
    });
    await advance(0);
    expect(load).toHaveBeenCalledTimes(2);
    expect(readTestId("pending")).toBe("true");
  });
});
