// 토큰 대비 시험 — tokens.css의 색을 읽어 흰 바탕 위 글 · 견본 여섯 · 상태 칩 · 주 단추가 WCAG 4.5:1 이상인지 잰다(설계 6.8).
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { ACCENT_IDS } from "@/lib/accent";
import { TEXT_SIZES } from "@/lib/text-size";

const NON_COLOUR = /^--(font|radius|text-scale|dur|ease)/; // 글꼴 · 모서리 · 글자 크기 · 시간 토큰은 색이 아니다

type Tokens = Record<string, string>;

/** 선택자마다 --이름: 값을 모은다. "a, b { … }"는 a와 b 모두에 얹는다 */
function readTokenBlocks(css: string): Map<string, Tokens> {
  const blocks = new Map<string, Tokens>();
  const withoutComments = css.replace(/\/\*[\s\S]*?\*\//g, "");
  for (const block of withoutComments.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    const declared: Tokens = {};
    for (const decl of block[2].matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g)) declared[decl[1]] = decl[2].trim();
    for (const selector of block[1].split(",").map((part) => part.trim())) {
      blocks.set(selector, { ...blocks.get(selector), ...declared });
    }
  }
  return blocks;
}

function readChannel(hex: string, offset: number): number {
  const value = parseInt(hex.slice(offset, offset + 2), 16) / 255;
  return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
}

function readLuminance(hex: string): number {
  if (!/^#[0-9a-f]{6}$/i.test(hex)) throw new Error(`not a #rrggbb colour: ${hex}`);
  return 0.2126 * readChannel(hex, 1) + 0.7152 * readChannel(hex, 3) + 0.0722 * readChannel(hex, 5);
}

function measureContrast(foreground: string, background: string): number {
  const [light, dark] = [readLuminance(foreground), readLuminance(background)].sort((a, b) => b - a);
  return (light + 0.05) / (dark + 0.05);
}

const blocks = readTokenBlocks(readFileSync(resolve(import.meta.dirname, "tokens.css"), "utf8"));
const root = blocks.get(":root") ?? {};
const accentBlocks = Object.fromEntries(
  [...blocks].flatMap(([selector, tokens]) => {
    const found = /^\[data-accent="([\w-]+)"\]$/.exec(selector);
    return found ? [[found[1], tokens]] : [];
  }),
);

describe("tokens.css colour values", () => {
  it("are all #rrggbb so this test can read them", () => {
    const wrong = [...blocks].flatMap(([selector, tokens]) =>
      Object.entries(tokens)
        .filter(([name, value]) => !NON_COLOUR.test(name) && !/^#[0-9a-f]{6}$/i.test(value))
        .map(([name, value]) => `${selector} ${name}: ${value}`),
    );
    expect(wrong, "tokens.css colour values must be #rrggbb so the contrast test can read them").toEqual([]);
  });
});

describe("tokens.css text size", () => {
  it("has a scale for every size, normal being the one without a block", () => {
    const scales = TEXT_SIZES.map((size) => Number((size === "normal" ? root : blocks.get(`[data-text-size="${size}"]`))?.["--text-scale"]));
    expect(scales).toEqual([...scales].sort((a, b) => a - b));
    expect(scales[TEXT_SIZES.indexOf("normal")]).toBe(1);
  });
});

describe("tokens.css contrast (WCAG 4.5:1 for text)", () => {
  it.each(["--ink", "--ink-2", "--ink-3", "--warn-ink", "--danger-ink", "--brand-pen"])("%s on --bg is at least 4.5:1", (name) => {
    expect(measureContrast(root[name], root["--bg"])).toBeGreaterThanOrEqual(4.5);
  });

  // 흐린 글은 흰 바탕 밖에도 놓인다 — 표 머리(sunken) · 막대(rail) · 호버된 줄(hover)
  it.each(["--sunken", "--rail", "--hover"])("--ink-3 on %s is at least 4.5:1", (background) => {
    expect(measureContrast(root["--ink-3"], root[background])).toBeGreaterThanOrEqual(4.5);
  });

  it.each(ACCENT_IDS)("accent %s passes text, button and soft contrast", (id) => {
    const accent = { ...root, ...accentBlocks[id] };
    expect(measureContrast(accent["--accent"], "#ffffff")).toBeGreaterThanOrEqual(4.5);
    expect(measureContrast(accent["--on-accent"], accent["--accent"])).toBeGreaterThanOrEqual(4.5);
    expect(measureContrast(accent["--on-accent"], accent["--accent-hover"])).toBeGreaterThanOrEqual(4.5);
    expect(measureContrast(accent["--accent-soft-ink"], accent["--accent-soft"])).toBeGreaterThanOrEqual(4.5);
  });

  it.each(["draft", "frozen", "published"])("status %s chip text is at least 4.5:1", (state) => {
    expect(measureContrast(root[`--status-${state}-ink`], root[`--status-${state}-bg`])).toBeGreaterThanOrEqual(4.5);
  });

  // 의견을 단 글은 문서 글 색 그대로 노랑 위에 놓인다 — 본문 · 인용과 그림 설명
  it.each(["--doc-ink", "--doc-ink-2"])("%s on the review highlights is at least 4.5:1", (name) => {
    expect(measureContrast(root[name], root["--review-mark"])).toBeGreaterThanOrEqual(4.5);
    expect(measureContrast(root[name], root["--review-mark-strong"])).toBeGreaterThanOrEqual(4.5);
  });

  // 고침 제안 카드의 지움 · 더함 낱말은 옅은 바탕 위에 danger · published 글 색으로 놓인다
  it.each([
    ["--danger-ink", "--diff-del-bg"],
    ["--status-published-ink", "--diff-ins-bg"],
    ["--danger-ink", "--danger-bg"],
  ])("%s on %s is at least 4.5:1", (ink, background) => {
    expect(measureContrast(root[ink], root[background])).toBeGreaterThanOrEqual(4.5);
  });

  it("the outline of a selected paragraph is at least 3:1 (WCAG non-text)", () => {
    expect(measureContrast(root["--review-mark-line"], root["--surface"])).toBeGreaterThanOrEqual(3);
  });

  it("primary button text is at least 4.5:1, also on hover", () => {
    expect(measureContrast(root["--on-primary"], root["--primary"])).toBeGreaterThanOrEqual(4.5);
    expect(measureContrast(root["--on-primary"], root["--primary-hover"])).toBeGreaterThanOrEqual(4.5);
  });

  it("has exactly the six accent blocks", () => {
    expect(Object.keys(accentBlocks).sort()).toEqual([...ACCENT_IDS].sort());
  });

  it("gives :root the indigo accent, so a page without data-accent still has one", () => {
    expect(root["--accent"]).toBe(accentBlocks.indigo?.["--accent"]);
  });
});
