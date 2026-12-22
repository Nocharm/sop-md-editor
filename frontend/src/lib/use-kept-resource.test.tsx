// 지난 자료를 지우지 않는 읽기 시험 — 다시 읽기가 실패해도 남고(닿지 못했으면 닿을 때까지 다시), 얹은 것보다 먼저 나간 읽기의 늦은 답은 버리고, 얹기만 할 때는 다시 읽지 않으며, 다른 key의 자료는 보이지 않는다.
import { act } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { installDomHarness, renderUi, settle } from "@/test-utils/dom-harness";

import { ApiError } from "./api";
import { REREAD_RETRY_MS, useKeptResource, useRereadUntilReached, type KeptResource } from "./use-kept-resource";

installDomHarness();

afterEach(() => {
  vi.useRealTimers();
});

type Answer = { resolve: (value: string) => void; reject: (error: unknown) => void };

async function mountResource(initialKey = "a", options?: Parameters<typeof useRereadUntilReached>[1]) {
  const answers: Answer[] = [];
  const load = vi.fn(() => new Promise<string>((resolve, reject) => answers.push({ resolve, reject })));
  let current: KeptResource<string> | null = null;
  function Host({ name }: { name: string }) {
    current = useKeptResource(name, load);
    useRereadUntilReached(current, options);
    return null;
  }
  const read = () => current as KeptResource<string>;
  await renderUi(<Host name={initialKey} />);
  return { answers, read };
}

async function answer(run: () => void): Promise<void> {
  await act(async () => run());
  await settle();
}

describe("useKeptResource", () => {
  it("keeps what it had when reading again fails, and says so", async () => {
    const { answers, read } = await mountResource();
    expect(read().isLoading).toBe(true);
    await answer(() => answers[0].resolve("첫 자료"));
    expect(read()).toMatchObject({ data: "첫 자료", error: null, isLoading: false, isFetching: false });

    await act(async () => read().reload());
    expect(read()).toMatchObject({ data: "첫 자료", isFetching: true });
    const down = new Error("down");
    await answer(() => answers[1].reject(down));
    expect(read()).toMatchObject({ data: "첫 자료", error: down, isFetching: false });
  });

  it("puts a change on top, reads again and drops the answer that left before the change", async () => {
    const { answers, read } = await mountResource();
    await answer(() => answers[0].resolve("1"));
    await act(async () => read().reload());
    await act(async () => read().update((data) => `${data}+`));
    expect(read().data).toBe("1+");
    await answer(() => answers[1].resolve("낡은 답"));
    expect(read().data).toBe("1+");
    await answer(() => answers[2].resolve("2"));
    expect(read()).toMatchObject({ data: "2", isFetching: false });
  });

  it("puts a change on top without reading again — unless an older answer was on its way", async () => {
    const { answers, read } = await mountResource();
    await answer(() => answers[0].resolve("1"));
    await act(async () => read().patch((data) => `${data}+`));
    await settle();
    expect(read()).toMatchObject({ data: "1+", isFetching: false });
    expect(answers).toHaveLength(1);

    await act(async () => read().reload());
    await act(async () => read().patch((data) => `${data}+`));
    await settle();
    expect(answers).toHaveLength(3); // 나가 있던 읽기는 얹은 것보다 낡다 — 그 대신 한 번
    await answer(() => answers[1].resolve("낡은 답"));
    expect(read().data).toBe("1++");
    await answer(() => answers[2].resolve("2"));
    expect(read()).toMatchObject({ data: "2", isFetching: false });
    await act(async () => read().patch((data) => `${data}+`));
    await settle();
    expect(answers).toHaveLength(3);
  });

  it("lets the caller keep what did not change when everything is read again", async () => {
    const reuse = vi.fn((previous: { text: string }, next: { text: string }) => (previous.text === next.text ? previous : next));
    const texts = ["같은 글", "같은 글", "다른 글"];
    const load = vi.fn(async () => ({ text: texts[load.mock.calls.length - 1] }));
    let current: KeptResource<{ text: string }> | null = null;
    function Host() {
      current = useKeptResource("a", load, { reuse });
      return null;
    }
    await renderUi(<Host />);
    const read = () => current as KeptResource<{ text: string }>;
    const first = read().data;
    await act(async () => read().reload());
    await settle();
    expect(read().data).toBe(first);
    await act(async () => read().reload());
    await settle();
    expect(read().data).toEqual({ text: "다른 글" });
    expect(load).toHaveBeenCalledTimes(3);
  });

  it("reads again on its own until the server is reached — but not what it refused, and not a first read that failed", async () => {
    const { answers, read } = await mountResource();
    await answer(() => answers[0].resolve("1"));
    await act(async () => read().reload());
    vi.useFakeTimers();
    const wait = () => act(async () => vi.advanceTimersByTimeAsync(REREAD_RETRY_MS));
    await act(async () => answers[1].reject(new ApiError(0, null, {}, "down")));
    await wait();
    await wait(); // 간격보다 느린 답 — 버리고 또 읽지 않는다
    expect(answers).toHaveLength(3);
    await act(async () => answers[2].reject(new ApiError(503, null, {}, "down")));
    await wait();
    expect(answers).toHaveLength(4);
    await act(async () => answers[3].resolve("2"));
    expect(read()).toMatchObject({ data: "2", error: null });
    await wait();
    expect(answers).toHaveLength(4);

    await act(async () => read().reload());
    await act(async () => answers[4].reject(new ApiError(404, "revision_not_found", {}, "gone")));
    await wait();
    expect(answers).toHaveLength(5);
  });

  it.each([
    ["leaves a screen that has nothing yet to the person", undefined, 1],
    ["tries the first read again too when the screen says nobody is there to do it", { withFirst: true }, 2],
  ])("%s", async (_, options, reads) => {
    const { answers } = await mountResource("a", options);
    vi.useFakeTimers();
    await act(async () => answers[0].reject(new ApiError(0, null, {}, "down")));
    await act(async () => vi.advanceTimersByTimeAsync(REREAD_RETRY_MS));
    expect(answers).toHaveLength(reads);
  });
});
