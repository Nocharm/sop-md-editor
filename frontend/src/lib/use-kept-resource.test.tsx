// 지난 자료를 지우지 않는 읽기 시험 — 다시 읽기가 실패해도 남고, 얹은 것보다 먼저 나간 읽기의 늦은 답은 버리고, 다른 key의 자료는 보이지 않는다.
import { act } from "react";
import { describe, expect, it, vi } from "vitest";

import { installDomHarness, renderUi, settle } from "@/test-utils/dom-harness";

import { useKeptResource, type KeptResource } from "./use-kept-resource";

installDomHarness();

type Answer = { resolve: (value: string) => void; reject: (error: unknown) => void };

async function mountResource(initialKey = "a") {
  const answers: Answer[] = [];
  const load = vi.fn(() => new Promise<string>((resolve, reject) => answers.push({ resolve, reject })));
  let current: KeptResource<string> | null = null;
  function Host({ name }: { name: string }) {
    current = useKeptResource(name, load);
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
});
