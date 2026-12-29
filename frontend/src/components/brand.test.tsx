// 로고 시험 — 브라우저 탭 그림(app/icon.svg)이 화면의 로고와 같은 도형 · 색인지, 이름 글자가 두 언어의 app.name과 같은지.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { MESSAGES } from "@/lib/i18n-messages";
import { findTestId, installDomHarness, readTestId, renderUi } from "@/test-utils/dom-harness";

import { BRAND_PATHS, BrandMark, BrandName } from "./brand";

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
      [readToken("primary"), BRAND_PATHS.page],
      [readToken("brand-fold"), BRAND_PATHS.fold],
      [readToken("on-primary"), BRAND_PATHS.letters],
    ]);
  });

  it("writes one name in both languages", async () => {
    await renderUi(
      <p data-testid="name">
        <BrandName className="text-lg" />
      </p>,
    );
    expect([MESSAGES.en["app.name"], MESSAGES.ko["app.name"]]).toEqual([readTestId("name"), readTestId("name")]);
  });

  it("is read aloud only where no name stands beside it", async () => {
    await renderUi(
      <>
        <BrandMark className="size-9" testId="alone" label="DocuMD" />
        <BrandMark className="size-9" testId="beside" />
      </>,
    );
    expect([findTestId("alone").getAttribute("aria-label"), findTestId("alone").getAttribute("aria-hidden")]).toEqual(["DocuMD", null]);
    expect(findTestId("beside").getAttribute("aria-hidden")).toBe("true");
  });
});
