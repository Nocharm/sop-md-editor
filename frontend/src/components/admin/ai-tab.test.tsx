// AI 탭 시험 — 켜짐 · 꺼짐 · 설정 문제마다의 글, 모델 표와 기능별 수(0건 · 긴 이름), 시험(성공 · 까닭 · 서버 오류 · 멈춤 · 차례로), 시험 뒤 다시 읽기, 수만 복사(주소 · 사람이 들어갈 길이 없음 · 폴백).
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AiAdmin, AiTestResult } from "@/lib/api-admin";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, stubApi } from "@/test-utils/dom-harness";

import { AiTab } from "./ai-tab";

installDomHarness();

const LIST = "GET /api/admin/ai";
const TEST = "POST /api/admin/ai/test";

function makeData(over: Partial<AiAdmin> = {}): AiAdmin {
  return {
    is_on: true,
    problems: [],
    days: 30,
    models: [{ name: "main/model-a", last_ok_at: "2026-12-22T09:00:00+09:00", last_failed_at: "2026-12-21T10:00:00+09:00", last_code: "timeout" }],
    uses: [{ feature: "draft", calls: 12, items: 40, failed: { timeout: 1, language: 3 }, median_ms: 3200, tokens: 12345 }],
    ...over,
  };
}

function makeResult(over: Partial<AiTestResult> = {}): AiTestResult {
  return { ok: true, code: "ok", model: "main/model-a", latency_ms: 1200, ...over };
}

function bodyOf(init: RequestInit | undefined): unknown {
  return JSON.parse(String(init?.body));
}

afterEach(() => {
  Reflect.deleteProperty(navigator, "clipboard");
});

describe("AiTab status", () => {
  it("says AI is on with the test button enabled and no problem list", async () => {
    stubApi({ [LIST]: () => json(200, makeData()) });
    await renderUi(<AiTab />);
    expect(findTestId("ai-state").getAttribute("data-on")).toBe("true");
    expect(hasTestId("ai-problem-bad_url")).toBe(false);
    expect(findTestId<HTMLButtonElement>("ai-test-run-0").disabled).toBe(false);
    expect(readTestId("ai-model-0")).toContain("main/model-a");
    expect(readTestId("ai-model-failed-0")).toContain("timeout");
    expect(hasTestId("ai-test-all")).toBe(false); // one model: nothing to run in order
  });

  it("says AI is off and how to turn it on, with every test button off", async () => {
    stubApi({ [LIST]: () => json(200, makeData({ is_on: false, models: [{ name: "model-b", last_ok_at: null, last_failed_at: null, last_code: null }], uses: [] })) });
    await renderUi(<AiTab />);
    expect(findTestId("ai-state").getAttribute("data-on")).toBe("false");
    expect(readTestId("ai-state")).toContain("AI_ENABLED=true");
    expect(readTestId("ai-state")).toContain("setup-once.md");
    expect(findTestId<HTMLButtonElement>("ai-test-run-0").disabled).toBe(true);
    expect(readTestId("ai-model-ok-0")).toBe("never");
    expect(hasTestId("ai-uses-empty")).toBe(true);
    expect(hasTestId("ai-uses")).toBe(false);
  });

  it("names the env to fix for each setting problem and shows a code it does not know as sent", async () => {
    stubApi({ [LIST]: () => json(200, makeData({ is_on: false, problems: ["bad_endpoints", "bad_url", "bad_token", "no_model", "public_address", "brand_new_code"], models: [] })) });
    await renderUi(<AiTab />);
    expect(readTestId("ai-state")).toContain("setting problem");
    expect(readTestId("ai-problem-bad_endpoints")).toContain("AI_ENDPOINTS");
    expect(readTestId("ai-problem-bad_url")).toContain("AI_BASE_URL");
    expect(readTestId("ai-problem-bad_token")).toContain("AI_API_TOKEN");
    expect(readTestId("ai-problem-no_model")).toContain("AI_MODEL");
    expect(readTestId("ai-problem-public_address")).toContain("AI_ALLOW_PUBLIC_ADDRESS");
    expect(readTestId("ai-problem-brand_new_code")).toBe("brand_new_code");
    expect(hasTestId("ai-models-empty")).toBe(true);
  });

  it("keeps saying AI is on when only a public address came up while running", async () => {
    stubApi({ [LIST]: () => json(200, makeData({ problems: ["public_address"] })) });
    await renderUi(<AiTab />);
    expect(findTestId("ai-state").getAttribute("data-on")).toBe("true");
    expect(hasTestId("ai-problem-public_address")).toBe(true);
  });

  it("shows the status text for a failed read", async () => {
    stubApi({ [LIST]: () => json(500, { detail: "boom" }) });
    await renderUi(<AiTab />);
    expect(findTestId("ai-error").getAttribute("role")).toBe("alert");
    expect(hasTestId("ai-state")).toBe(false);
  });
});

describe("AiTab numbers", () => {
  it("lists the reasons with the most first and explains each on hover", async () => {
    stubApi({ [LIST]: () => json(200, makeData()) });
    await renderUi(<AiTab />);
    const row = readTestId("ai-use-draft") ?? "";
    expect(row).toContain("12");
    expect(row).toContain("12,345");
    expect(row).toContain("3.2 s");
    expect(row.indexOf("language")).toBeLessThan(row.indexOf("timeout"));
    expect(findTestId("ai-use-draft-failed-language").getAttribute("title")).toContain("not in this language");
    expect(findTestId("ai-use-draft-failed-timeout").getAttribute("title")).toContain("AI_TIMEOUT_SECONDS");
  });

  it("keeps a long model name in its cell and a feature without numbers readable", async () => {
    const name = "gateway-with-a-very-long-name/".repeat(6) + "model";
    stubApi({ [LIST]: () => json(200, makeData({ models: [{ name, last_ok_at: null, last_failed_at: null, last_code: null }], uses: [{ feature: "check", calls: 0, items: 0, failed: {}, median_ms: null, tokens: 0 }] })) });
    await renderUi(<AiTab />);
    expect(readTestId("ai-model-0")).toContain(name);
    expect(findTestId("ai-model-0").innerHTML).toContain("overflow-wrap:anywhere");
    expect(readTestId("ai-use-check")).toContain("Translation check");
    expect(readTestId("ai-use-check")).toContain("-");
  });
});

describe("AiTab test", () => {
  it("asks for one model by name, shows ok with the time and re-reads the numbers", async () => {
    let reads = 0;
    const bodies: unknown[] = [];
    const fetchMock = stubApi({
      [LIST]: () => {
        reads += 1;
        return json(200, makeData());
      },
      [TEST]: (init) => {
        bodies.push(bodyOf(init));
        return json(200, makeResult());
      },
    });
    await renderUi(<AiTab />);
    await clickTestId("ai-test-run-0");
    expect(bodies).toEqual([{ model: "main/model-a" }]);
    const result = findTestId("ai-test-result-0");
    expect(result.getAttribute("data-state")).toBe("ok");
    expect(result.textContent).toContain("1.2 s");
    expect(reads).toBe(2);
    expect(listCalls(fetchMock).filter((call) => call === TEST)).toHaveLength(1);
  });

  it("shows the code and what to do when the model said no", async () => {
    stubApi({
      [LIST]: () => json(200, makeData()),
      [TEST]: () => json(200, makeResult({ ok: false, code: "refused", latency_ms: 40 })),
    });
    await renderUi(<AiTab />);
    await clickTestId("ai-test-run-0");
    const result = findTestId("ai-test-result-0");
    expect(result.getAttribute("data-state")).toBe("failed");
    expect(result.getAttribute("data-code")).toBe("refused");
    expect(result.textContent).toContain("token");
    expect(result.textContent).toContain("40 ms");
  });

  it("shows a server refusal as text", async () => {
    stubApi({ [LIST]: () => json(200, makeData()), [TEST]: () => json(403, { detail: { code: "not_admin" } }) });
    await renderUi(<AiTab />);
    await clickTestId("ai-test-run-0");
    expect(findTestId("ai-test-result-0").getAttribute("data-state")).toBe("error");
  });

  it("waits with a stop button, and a stop ends the test without asking the next model", async () => {
    const asked: unknown[] = [];
    stubApi({
      [LIST]: () => json(200, makeData({ models: [{ name: "a", last_ok_at: null, last_failed_at: null, last_code: null }, { name: "b", last_ok_at: null, last_failed_at: null, last_code: null }] })),
      [TEST]: (init) =>
        new Promise<Response>((_resolve, reject) => {
          asked.push(bodyOf(init));
          init?.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
        }),
    });
    await renderUi(<AiTab />);
    await clickTestId("ai-test-all");
    expect(findTestId("ai-test-result-0").getAttribute("data-state")).toBe("waiting");
    expect(findTestId<HTMLButtonElement>("ai-test-run-1").disabled).toBe(true);
    expect(findTestId<HTMLButtonElement>("ai-test-all").disabled).toBe(true);
    await clickTestId("ai-test-stop");
    expect(findTestId("ai-test-result-0").getAttribute("data-state")).toBe("stopped");
    expect(hasTestId("ai-test-result-1")).toBe(false);
    expect(asked).toEqual([{ model: "a" }]);
    expect(hasTestId("ai-test-stop")).toBe(false);
    expect(findTestId<HTMLButtonElement>("ai-test-run-1").disabled).toBe(false);
  });

  it("tests every model in the order of the list", async () => {
    const asked: unknown[] = [];
    stubApi({
      [LIST]: () => json(200, makeData({ models: [{ name: "a", last_ok_at: null, last_failed_at: null, last_code: null }, { name: "b", last_ok_at: null, last_failed_at: null, last_code: null }] })),
      [TEST]: (init) => {
        const body = bodyOf(init) as { model: string };
        asked.push(body);
        return json(200, makeResult({ model: body.model, ok: body.model === "a", code: body.model === "a" ? "ok" : "timeout" }));
      },
    });
    await renderUi(<AiTab />);
    await clickTestId("ai-test-all");
    expect(asked).toEqual([{ model: "a" }, { model: "b" }]);
    expect(findTestId("ai-test-result-0").getAttribute("data-state")).toBe("ok");
    expect(findTestId("ai-test-result-1").getAttribute("data-code")).toBe("timeout");
  });
});

describe("AiTab copy", () => {
  it("copies the numbers with model names and nothing that names a place or a person", async () => {
    const writeText = vi.fn(async () => undefined);
    Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
    stubApi({ [LIST]: () => json(200, makeData({ problems: ["public_address"] })) });
    await renderUi(<AiTab />);
    await clickTestId("ai-copy");
    expect(writeText).toHaveBeenCalledTimes(1);
    const text = String((writeText.mock.calls as unknown[][])[0][0]);
    expect(text).toContain("main/model-a");
    expect(text).toContain("failed language=3 timeout=1");
    expect(text).toContain("problems: public_address");
    expect(text).not.toMatch(/https?:|@|token\b|login/i);
    expect(readTestId("ai-copy-result")).toBe("Copied");
  });

  it("falls back to a hidden text area when the clipboard API is missing, and says so when that fails too", async () => {
    Object.defineProperty(navigator, "clipboard", { value: undefined, configurable: true });
    const exec = vi.fn(() => false);
    Object.defineProperty(document, "execCommand", { value: exec, configurable: true });
    stubApi({ [LIST]: () => json(200, makeData()) });
    await renderUi(<AiTab />);
    await clickTestId("ai-copy");
    expect(exec).toHaveBeenCalledWith("copy");
    expect(readTestId("ai-copy-result")).toContain("Could not copy");
    Reflect.deleteProperty(document, "execCommand");
  });
});
