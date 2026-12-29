// 마지막 저장을 기다리는 일의 시험 — 답이 온 뒤에 돌아오는지, 끝난 시험이 남긴 기다림이 다음 시험에서 깨어나 요청을 보내지 않는지.
import { beforeEach, describe, expect, it, vi } from "vitest";

import { forgetLastSaves, trackLastSave, waitForLastSaves } from "./last-saves";

beforeEach(() => forgetLastSaves());

/** 밖에서 끝낼 수 있는 저장 하나 */
function startSave(): { ended: Promise<void>; end: () => void } {
  let end = () => {};
  const ended = new Promise<void>((resolve) => {
    end = resolve;
  });
  return { ended, end };
}

const flush = () => new Promise((resolve) => setTimeout(resolve, 0));

describe("waitForLastSaves", () => {
  it("comes back only after the save has ended", async () => {
    const save = startSave();
    trackLastSave(5, "en", save.ended);
    const opened = vi.fn();
    void waitForLastSaves(5).then(opened);
    await flush();
    expect(opened).not.toHaveBeenCalled();
    save.end();
    await flush();
    expect(opened).toHaveBeenCalledTimes(1);
  });

  it("never wakes a wait that a finished test left behind, while new waits still work", async () => {
    const save = startSave();
    trackLastSave(5, "en", save.ended);
    const leftover = vi.fn();
    void waitForLastSaves(5).then(leftover);
    forgetLastSaves();
    save.end();
    await flush();
    expect(leftover).not.toHaveBeenCalled();
    await waitForLastSaves(5);
  });
});
