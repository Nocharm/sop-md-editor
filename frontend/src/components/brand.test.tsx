// 로고 시험 — 브라우저 탭 그림(app/icon.svg)이 화면의 로고와 같은 도형 · 색인지, 이름이 두 언어에서 하나이고 그림 이름이 낭독되는지.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { MESSAGES } from "@/lib/i18n-messages";
import { findTestId, installDomHarness, renderUi } from "@/test-utils/dom-harness";

import { BRAND_PATHS, BrandMark, BrandWord } from "./brand";

const APP = resolve(import.meta.dirname, "../app");

function readToken(name: string): string | undefined {
  return new RegExp(`--${name}:\\s*(#[0-9a-f]{6});`).exec(readFileSync(resolve(APP, "../styles/tokens.css"), "utf8"))?.[1];
}

installDomHarness();

describe("brand", () => {
  it("draws the tab icon with the same shapes and colours as the mark", () => {
    const icon = readFileSync(resolve(APP, "icon.svg"), "utf8");
    const drawn = [...icon.matchAll(/fill="(#[0-9a-f]{6})"[^>]* d="([^"]+)"/g)].map(([, fill, d]) => [fill, d]);
    expect(drawn).toEqual([
      [readToken("primary"), BRAND_PATHS.board],
      [readToken("on-primary"), BRAND_PATHS.book],
      [readToken("brand-pen-on-dark"), BRAND_PATHS.pen],
    ]);
  });

  it("writes one name in both languages", async () => {
    expect([MESSAGES.en["app.name"], MESSAGES.ko["app.name"]]).toEqual(["Markdown", "Markdown"]);
    await renderUi(<BrandWord className="h-9" testId="word" label={MESSAGES.ko["app.name"]} />);
    expect([findTestId("word").getAttribute("role"), findTestId("word").getAttribute("aria-label")]).toEqual(["img", "Markdown"]); // 그림이라 글자가 없다
  });

  it("is read aloud only where no name stands beside it", async () => {
    await renderUi(
      <>
        <BrandMark className="size-9" testId="alone" label="Markdown" />
        <BrandMark className="size-9" testId="beside" />
      </>,
    );
    expect([findTestId("alone").getAttribute("aria-label"), findTestId("alone").getAttribute("aria-hidden")]).toEqual(["Markdown", null]);
    expect(findTestId("beside").getAttribute("aria-hidden")).toBe("true");
  });
});
