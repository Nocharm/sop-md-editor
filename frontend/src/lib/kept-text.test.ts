// 다시 로그인 전 남긴 글 단위 시험 — 사람 · 판 · 언어마다 열쇠 하나, 로그인한 사람이 바뀌면 앞사람의 것(주인을 모르는 옛 꼴까지)은 지운다, 서버 글과 같으면 보일 것이 없다.
import { beforeEach, describe, expect, it } from "vitest";

import { buildKeptTextKey, forgetOthersText, pickOfferedText } from "./kept-text";

beforeEach(() => {
  window.sessionStorage.clear();
});

describe("kept text", () => {
  it("has one place per person, revision and language", () => {
    expect(buildKeptTextKey("qa.member", 7, "ko")).toBe("smde.keptText.qa.member.7.ko");
  });

  it("stays for the same person and goes when someone else signs in", () => {
    const keys = [buildKeptTextKey("qa.member", 7, "ko"), buildKeptTextKey("qa.lead", 7, "ko"), "smde.keptText.7.ko"];
    for (const key of keys) window.sessionStorage.setItem(key, "가!\n");
    forgetOthersText("qa.member");
    expect(Object.keys(window.sessionStorage)).toEqual([keys[0]]);
    forgetOthersText("qa.member");
    expect(window.sessionStorage.getItem(keys[0])).toBe("가!\n");
  });

  it("offers a kept text only when it differs from the server text", () => {
    expect(pickOfferedText(null, "가\n")).toBeNull();
    expect(pickOfferedText("가\n", "가\n")).toBeNull();
    expect(pickOfferedText("가!\n", "가\n")).toBe("가!\n");
    expect(pickOfferedText("", "가\n")).toBe("");
  });
});
