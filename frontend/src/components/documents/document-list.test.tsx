// 문서 목록 시험 — 종류를 못 읽어도 목록은 보이고, 거르기에 "모든 종류"만 있는 까닭을 알린다.
import { describe, expect, it, vi } from "vitest";

import { hasTestId, installDomHarness, json, readTestId, renderUi, stubApi } from "@/test-utils/dom-harness";

import { DocumentList } from "./document-list";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

installDomHarness();

describe("DocumentList", () => {
  it("says so when the document kinds cannot be read, and still lists documents", async () => {
    stubApi({
      "GET /api/documents": () => json(200, []),
      "GET /api/doc-kinds": () => json(500, { detail: "boom" }),
      "GET /api/review/assigned": () => json(200, []),
    });
    await renderUi(<DocumentList />);
    expect(hasTestId("docs-empty")).toBe(true);
    expect(readTestId("docs-kinds-error")).toContain("All kinds");
  });

  it("shows no kinds note when the kinds load", async () => {
    stubApi({
      "GET /api/documents": () => json(200, []),
      "GET /api/doc-kinds": () => json(200, [{ kind: "SOP", version: 1 }]),
      "GET /api/review/assigned": () => json(200, []),
    });
    await renderUi(<DocumentList />);
    expect(hasTestId("docs-empty")).toBe(true);
    expect(hasTestId("docs-kinds-error")).toBe(false);
  });
});
