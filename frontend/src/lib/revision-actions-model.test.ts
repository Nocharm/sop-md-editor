// 판 단추 자리 시험 — 서버 actions 가운데 주 단추 하나(freeze → publish → open_next 차례)와 나머지(받은 차례).
import { describe, expect, it } from "vitest";

import { pickPrimaryAction } from "./revision-actions-model";

describe("pickPrimaryAction", () => {
  it("makes publish the primary button and keeps unfreeze for the menu", () => {
    expect(pickPrimaryAction(["unfreeze", "publish"])).toEqual({ primary: "publish", rest: ["unfreeze"] });
  });

  it("makes open_next the primary button of a published revision", () => {
    expect(pickPrimaryAction(["open_next"])).toEqual({ primary: "open_next", rest: [] });
  });

  it("makes freeze the primary button of a draft", () => {
    expect(pickPrimaryAction(["freeze"])).toEqual({ primary: "freeze", rest: [] });
  });

  it("has no primary button for an empty list", () => {
    expect(pickPrimaryAction([])).toEqual({ primary: null, rest: [] });
  });

  it("puts only unfreeze in the menu when the server offers nothing else", () => {
    expect(pickPrimaryAction(["unfreeze"])).toEqual({ primary: null, rest: ["unfreeze"] });
  });
});
