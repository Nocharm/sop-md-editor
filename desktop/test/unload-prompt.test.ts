// unload-prompt 시험 — 페이지가 떠나기를 막을 때(저장하지 않은 변경) 묻는 창: 나가기만 페이지를 보내고, Esc · 창 닫기 · 그 밖의 답은 머무른다.
import { describe, expect, it } from "vitest";

import { buildUnloadPrompt, shouldLeavePage, UNLOAD_LEAVE, UNLOAD_STAY } from "../src/unload-prompt";

describe("buildUnloadPrompt", () => {
  it("asks to leave or stay, with Stay as the default and as the answer to Esc", () => {
    const prompt = buildUnloadPrompt("en");
    expect(prompt.type).toBe("question");
    expect(prompt.buttons[UNLOAD_LEAVE]).toBe("Leave");
    expect(prompt.buttons[UNLOAD_STAY]).toBe("Stay");
    expect(prompt.buttons).toHaveLength(2);
    expect(prompt.defaultId).toBe(UNLOAD_STAY);
    expect(prompt.cancelId).toBe(UNLOAD_STAY);
    expect(prompt.message).toMatch(/not saved/);
  });

  it("speaks the app language", () => {
    expect(buildUnloadPrompt("ko").buttons).toEqual(["나가기", "머무르기"]);
  });
});

describe("shouldLeavePage", () => {
  it("lets the page go only when the person picks Leave", () => {
    expect(shouldLeavePage(UNLOAD_LEAVE)).toBe(true);
    expect(shouldLeavePage(UNLOAD_STAY)).toBe(false);
    expect(shouldLeavePage(-1)).toBe(false);
    expect(shouldLeavePage(2)).toBe(false);
  });
});
