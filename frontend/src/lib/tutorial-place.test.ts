// 튜토리얼 카드의 자리 — 밝힌 곳을 덮지 않는 첫째 쪽, 둘 데가 없으면 먼 아래 구석, 늘 창 안.
import { describe, expect, it } from "vitest";

import { intersect, placeCard, type Box } from "./tutorial-place";

const VIEW = { width: 1360, height: 820 };
const CARD = { width: 340, height: 230 };

describe("placeCard", () => {
  it.each<[string, Box, { left: number; top: number }]>([
    ["right of a small button, tops level", { left: 80, top: 140, width: 90, height: 34 }, { left: 186, top: 135 }],
    ["left when there is no room on the right", { left: 1120, top: 300, width: 200, height: 40 }, { left: 764, top: 295 }],
    ["below something as wide as the window", { left: 40, top: 100, width: 1280, height: 60 }, { left: 40, top: 176 }],
    ["above something wide at the bottom", { left: 40, top: 500, width: 1280, height: 250 }, { left: 40, top: 254 }],
    ["held up from the bottom edge", { left: 1000, top: 770, width: 300, height: 34 }, { left: 644, top: 574 }],
  ])("goes %s", (_, target, place) => {
    expect(placeCard(target, CARD, VIEW)).toEqual(place);
  });

  it("sits in the far bottom corner when nothing is left free, or when nothing is pointed at", () => {
    expect(placeCard({ left: 100, top: 10, width: 1100, height: 780 }, CARD, VIEW)).toEqual({ left: 1004, top: 574 });
    expect(placeCard({ left: 340, top: 10, width: 1010, height: 780 }, CARD, VIEW)).toEqual({ left: 16, top: 574 });
    expect(placeCard(null, CARD, VIEW)).toEqual({ left: 1004, top: 574 });
  });

  it("stays inside a window smaller than the card", () => {
    expect(placeCard(null, CARD, { width: 300, height: 200 })).toEqual({ left: 16, top: 16 });
  });
});

it("intersect gives the shared part, or null", () => {
  expect(intersect({ left: 0, top: 0, width: 10, height: 10 }, { left: 5, top: 5, width: 10, height: 10 })).toEqual({ left: 5, top: 5, width: 5, height: 5 });
  expect(intersect({ left: 0, top: 0, width: 5, height: 5 }, { left: 5, top: 0, width: 5, height: 5 })).toBeNull();
});
