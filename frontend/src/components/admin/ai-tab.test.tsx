// 자동 번역 칸 시험 — 켜짐 · 꺼짐 · 설정 문제마다의 글, 모델마다의 칩 · 때와 기능별 수(0건 · 긴 이름), 시험(성공 · 까닭 · 서버 오류 · 멈춤 · 차례로), 시험 뒤 다시 읽기, 수만 복사(주소 · 사람이 들어갈 길이 없음 · 폴백).
import { Activity, useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AiAdmin, AiModelRow, AiTestResult } from "@/lib/api-admin";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, stubApi } from "@/test-utils/dom-harness";

import { AiTab } from "./ai-tab";

installDomHarness();

const LIST = "GET /api/admin/ai";
const TEST = "POST /api/admin/ai/test";

function makeData(over: Partial<AiAdmin> = {}): AiAdmin {
  return {
    is_on: true,
    is_private_only: true,
    problems: [],
    days: 30,
    models: [{ name: "main/model-a", state: "ok", median_ms: 1200, last_ok_at: "2026-12-22T09:00:00+09:00", last_failed_at: "2026-12-21T10:00:00+09:00", last_code: "timeout" }],
    uses: [{ feature: "draft", calls: 12, items: 40, failed: { timeout: 1, language: 3 }, median_ms: 3200, tokens: 12345 }],
    ...over,
  };
}

function makeUnused(name: string): AiModelRow {
  return { name, state: "unused", median_ms: null, last_ok_at: null, last_failed_at: null, last_code: null };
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

  it("says AI is off and how to turn it on, and that the model settings were not read (the server sends none while off)", async () => {
    stubApi({ [LIST]: () => json(200, makeData({ is_on: false, models: [], uses: [] })) });
    await renderUi(<AiTab />);
    expect(findTestId("ai-state").getAttribute("data-on")).toBe("false");
    expect(readTestId("ai-state")).toBe("Off");
    expect(readTestId("ai-off")).toContain("AI_ENABLED=true");
    expect(readTestId("ai-off")).toContain("AI_BASE_URL and AI_MODEL in the server .env");
    expect(hasTestId("ai-test-all")).toBe(false); // 시험할 모델이 없다
    expect(readTestId("ai-models-empty")).toContain("not read");
    expect(readTestId("ai-models-empty")).not.toContain("No model name");
    expect(hasTestId("ai-uses-empty")).toBe(true);
    expect(hasTestId("ai-uses")).toBe(false);
  });

  it("keeps the models of a setting problem on the screen with every test button off", async () => {
    stubApi({ [LIST]: () => json(200, makeData({ is_on: false, problems: ["bad_url"], models: [makeUnused("model-b")], uses: [] })) });
    await renderUi(<AiTab />);
    expect(findTestId<HTMLButtonElement>("ai-test-run-0").disabled).toBe(true);
    expect(readTestId("ai-model-ok-0")).toBe("never");
  });

  it("says no model name is set only for no_model, and that the settings could not be read for a bad AI_ENDPOINTS", async () => {
    stubApi({ [LIST]: () => json(200, makeData({ is_on: false, problems: ["no_model"], models: [] })) });
    await renderUi(<AiTab />);
    expect(readTestId("ai-models-empty")).toContain("No model name");
    expect(readTestId("ai-problem-no_model")).toContain("AI_BASE_URL");
  });

  it("names the env to fix for each setting problem and shows a code it does not know as sent", async () => {
    stubApi({ [LIST]: () => json(200, makeData({ is_on: false, problems: ["bad_endpoints", "bad_url", "bad_token", "no_model", "public_address", "brand_new_code"], models: [] })) });
    await renderUi(<AiTab />);
    expect(readTestId("ai-off")).toContain("setting problem");
    expect(readTestId("ai-problem-bad_endpoints")).toContain("AI_ENDPOINTS");
    expect(readTestId("ai-problem-bad_url")).toContain("AI_BASE_URL");
    expect(readTestId("ai-problem-bad_token")).toContain("AI_API_TOKEN");
    expect(readTestId("ai-problem-no_model")).toContain("AI_MODEL");
    expect(readTestId("ai-problem-public_address")).toContain("AI_ALLOW_PUBLIC_ADDRESS");
    expect(readTestId("ai-problem-brand_new_code")).toBe("brand_new_code");
    expect(readTestId("ai-models-empty")).toContain("No model name"); // no_model is among these
  });

  it("says the model settings could not be read for a bad AI_ENDPOINTS alone", async () => {
    stubApi({ [LIST]: () => json(200, makeData({ is_on: false, problems: ["bad_endpoints"], models: [] })) });
    await renderUi(<AiTab />);
    expect(readTestId("ai-models-empty")).toContain("could not be read");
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

describe("AiTab models", () => {
  it("says of each model how its latest call went, how long it takes and why the last one failed", async () => {
    window.localStorage.setItem("smde.lang", "ko");
    const failed = { ...makeData().models[0], name: "model-b", state: "failed" as const, median_ms: null, last_failed_at: "2026-12-22T10:00:00+09:00" };
    stubApi({ [LIST]: () => json(200, makeData({ models: [...makeData().models, failed, makeUnused("model-c")] })) });
    await renderUi(<AiTab />);
    expect([0, 1, 2].map((index) => [readTestId(`ai-model-state-${index}`), readTestId(`ai-model-time-${index}`)])).toEqual([["응답함", "1.2초"], ["실패", "-"], ["부른 적 없음", "-"]]);
    expect(readTestId("ai-model-failed-1")).toContain("timeout - 제한 시간(AI_TIMEOUT_SECONDS) 안에 응답이 없었습니다.");
    expect(readTestId("ai-model-0")).toContain("사내에서만");
    expect(readTestId("ai-state")).toBe("켜짐사람이 버튼을 누를 때만 부릅니다.");
  });

  it("does not claim that texts stay inside where a public address is allowed", async () => {
    stubApi({ [LIST]: () => json(200, makeData({ is_private_only: false })) });
    await renderUi(<AiTab />);
    expect(readTestId("ai-model-0")).not.toContain("Inside the company");
  });

  it("puts the most used feature first and draws the others against it", async () => {
    const use = makeData().uses[0];
    stubApi({ [LIST]: () => json(200, makeData({ uses: [{ ...use, feature: "check", items: 10 }, { ...use, feature: "draft", items: 40 }, { ...use, feature: "test", items: 0, failed: {} }] })) });
    await renderUi(<AiTab />);
    const rows = [...findTestId("ai-uses").querySelectorAll("tbody tr")] as HTMLElement[];
    expect(rows.map((row) => [row.dataset.testid, row.querySelector<HTMLElement>("[style]")?.style.width])).toEqual([["ai-use-draft", "100%"], ["ai-use-check", "25%"], ["ai-use-test", "0%"]]);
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
    stubApi({ [LIST]: () => json(200, makeData({ models: [makeUnused(name)], uses: [{ feature: "check", calls: 0, items: 0, failed: {}, median_ms: null, tokens: 0 }] })) });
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
    expect(result.textContent).toContain("0.1 s");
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
      [LIST]: () => json(200, makeData({ models: [makeUnused("a"), makeUnused("b")] })),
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
      [LIST]: () => json(200, makeData({ models: [makeUnused("a"), makeUnused("b")] })),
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
    expect(text).toContain("sent back language=3 timeout=1");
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
    expect(readTestId("ai-copy-failed")).toContain("Could not copy");
    expect(findTestId<HTMLTextAreaElement>("ai-copy-text").readOnly).toBe(true);
    expect(findTestId<HTMLTextAreaElement>("ai-copy-text").value).toContain("main/model-a"); // the person can select it by hand
    Reflect.deleteProperty(document, "execCommand");
  });
});

describe("AiTab leaving", () => {
  const TWO = [makeUnused("a"), makeUnused("b")];

  function Harness() {
    const [isShown, setShown] = useState(true);
    return (
      <>
        <button data-testid="toggle" onClick={() => setShown((value) => !value)} />
        <Activity mode={isShown ? "visible" : "hidden"}>
          <AiTab />
        </Activity>
      </>
    );
  }

  it("cuts the call and does not ask the next model when the tab is left, and shows Stopped on return", async () => {
    const asked: unknown[] = [];
    let aborted = 0;
    stubApi({
      [LIST]: () => json(200, makeData({ models: TWO })),
      [TEST]: (init) =>
        new Promise<Response>((_resolve, reject) => {
          asked.push(bodyOf(init));
          init?.signal?.addEventListener("abort", () => {
            aborted += 1;
            reject(new DOMException("aborted", "AbortError"));
          });
        }),
    });
    await renderUi(<Harness />);
    await clickTestId("ai-test-all");
    await clickTestId("toggle"); // leave the tab
    expect(aborted).toBe(1);
    await clickTestId("toggle"); // come back
    expect(asked).toEqual([{ model: "a" }]);
    expect(findTestId("ai-test-result-0").getAttribute("data-state")).toBe("stopped");
    expect(hasTestId("ai-test-result-1")).toBe(false);
    expect(hasTestId("ai-test-stop")).toBe(false);
  });

  it("gives the focus back to the test button after Stop so the keyboard does not fall to the page", async () => {
    stubApi({
      [LIST]: () => json(200, makeData()),
      [TEST]: (init) => new Promise<Response>((_resolve, reject) => init?.signal?.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")))),
    });
    await renderUi(<AiTab />);
    await clickTestId("ai-test-run-0");
    await clickTestId("ai-test-stop");
    expect(document.activeElement).toBe(findTestId("ai-test-run-0"));
  });
});
