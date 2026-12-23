// 크게 대조의 굴림 맞추기 시험 — 맨 위 문단을 맨 위에, 사이는 비율로, 끝까지 가면 마지막 문단이 보이게, 틀린 짝 하나가 나머지를 망치지 않게.
import { describe, expect, it } from "vitest";

import { buildFollowAnchors, findFollowTop } from "./follow-model";

const PAIRS = [
  { original: 100, preview: 0 },
  { original: 500, preview: 200 },
  { original: 1_300, preview: 400 },
  { original: 2_000, preview: 1_000 },
];
const at = (scrollTop: number, bottom = 5_000) => ({ scrollTop, height: 600, bottom });

describe("findFollowTop", () => {
  const anchors = buildFollowAnchors(PAIRS);

  it("puts the same paragraph at the top of the other side, both ways", () => {
    expect([200, 300, 400].map((top) => findFollowTop(anchors, "preview", at(top), 600))).toEqual([500, 900, 1_300]);
    expect([500, 900, 1_300].map((top) => findFollowTop(anchors, "original", at(top), 600))).toEqual([200, 300, 400]);
  });

  it("stays at the first and the last paragraph of this language — the original goes on with the other one", () => {
    expect([findFollowTop(anchors, "original", at(0), 600), findFollowTop(anchors, "original", at(9_000), 600)]).toEqual([0, 1_000]);
  });

  it("shows the last paragraph when one side is at its end, though it is not at the top there", () => {
    expect(findFollowTop(anchors, "preview", at(450, 0), 600)).toBe(2_000 - 360);
    expect(findFollowTop(anchors, "preview", at(450, 300), 600)).toBeCloseTo(1_358, 0);
    expect(findFollowTop(anchors, "preview", at(0, 0), 600)).toBe(100); // 굴릴 것이 없는 짧은 미리보기는 처음이지 끝이 아니다
  });

  it("knows nothing without a pair", () => {
    expect(findFollowTop(buildFollowAnchors([]), "preview", at(10), 600)).toBeNull();
  });
});

describe("buildFollowAnchors", () => {
  it("leaves out the pair that is out of order, not everything after it", () => {
    const strayed = [PAIRS[0], { original: 9_000, preview: 50 }, ...PAIRS.slice(1)];
    expect(buildFollowAnchors(strayed)).toEqual(PAIRS.map(({ original, preview }) => ({ line: original, top: preview })));
  });

  it("takes one of two blocks that stand at the same height", () => {
    const anchors = buildFollowAnchors([PAIRS[0], { original: 500, preview: 200 }, { original: 500, preview: 260 }, PAIRS[3]]);
    expect(anchors.map(({ line }) => line)).toEqual([100, 500, 2_000]);
  });
});
