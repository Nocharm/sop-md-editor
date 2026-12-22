// 이 탭에 글 두기 시험 — 열쇠마다 주인, 저장소가 막히면 남기지 못했다고 알린다, 다른 사람의 것과 주인을 모르는 것만 지운다.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { buildOwnedKey, keepInTab, listOwnKeys, readInTab, readKeyOwner, removeInTab, removeOthersInTab } from "./tab-storage";

beforeEach(() => {
  window.sessionStorage.clear();
});

afterEach(() => {
  vi.restoreAllMocks();
  window.sessionStorage.clear();
});

describe("text kept in the tab", () => {
  it("is found again by its key until it is removed", () => {
    expect(keepInTab("a", "가!\n")).toBe(true);
    expect(readInTab("a")).toBe("가!\n");
    expect(readInTab("b")).toBeNull();
    removeInTab("a");
    expect(readInTab("a")).toBeNull();
  });

  it("is said not to be kept when the tab cannot (storage full or blocked)", () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("full", "QuotaExceededError");
    });
    expect(keepInTab("a", "가!\n")).toBe(false);
    expect(console.warn).toHaveBeenCalledWith(expect.stringContaining("kept text"), { error: "QuotaExceededError" });
  });
});

describe("the owner in the key", () => {
  it.each([
    ["x.", "x.qa.member.7.ko", "qa.member"], // 아이디에 점이 있다
    ["x.", "x.1234.7.en", "1234"],
    ["x.1.", "x.1.qa.member.7.ko", "qa.member"],
    ["x.", "x.7.ko", null], // 주인을 적지 않던 옛 꼴
    ["x.1.", "x.qa.member.7.ko", null], // 다른 꼴의 머리
    ["x.", "y.qa.member.7.ko", null],
  ])("%s · %s → %s", (prefix, key, owner) => {
    expect(readKeyOwner(prefix, key)).toBe(owner);
  });

  it("is what buildOwnedKey put there", () => {
    expect(buildOwnedKey("x.", "qa.member", 7, "ko")).toBe("x.qa.member.7.ko");
  });

  it("decides what stays when someone signs in: their own, and what is not kept text at all", () => {
    const mine = ["x.1.member.7.ko", "x.1.member.8.en"];
    const others = ["x.1.qa.member.7.ko", "x.1.lead.7.ko", "x.7.ko", "x.0.member.7.ko"];
    for (const key of [...mine, ...others, "oidc.user"]) window.sessionStorage.setItem(key, "글");
    expect(listOwnKeys("x.1.", "member").sort()).toEqual(mine);
    removeOthersInTab("x.", "x.1.", "member");
    expect(Object.keys(window.sessionStorage).sort()).toEqual([...mine, "oidc.user"].sort());
  });
});
