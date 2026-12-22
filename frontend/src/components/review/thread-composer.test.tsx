// 의견 · 고침 제안 쓰기 시험 — 그대로면 못 보냄, 줄바꿈은 빈칸으로(커서는 그 자리), 비우면 지우자는 제안, 실패하면 까닭.
import { act, useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { MESSAGES } from "@/lib/i18n-messages";
import { changeValue, clickTestId, findTestId, installDomHarness, readTestId, renderUi } from "@/test-utils/dom-harness";

import { ThreadComposer } from "./thread-composer";

installDomHarness();

async function mountComposer(kind: "comment" | "suggestion", { quote = "±0.5%", error = null as string | null } = {}) {
  const onSubmit = vi.fn<() => void>();
  const values: { body: string; suggestion: string }[] = [];
  function Host() {
    const [value, setValue] = useState({ body: "", suggestion: quote });
    return (
      <ThreadComposer
        kind={kind}
        title="t"
        quote={quote}
        body={value.body}
        suggestion={value.suggestion}
        submitLabel="Post"
        isBusy={false}
        error={error}
        onChange={(next) => {
          values.push(next);
          setValue(next);
        }}
        onSubmit={onSubmit}
        onCancel={() => undefined}
      />
    );
  }
  await renderUi(<Host />);
  return { onSubmit, values };
}

function isSubmitOff(): boolean {
  return findTestId<HTMLButtonElement>("review-compose-submit").disabled;
}

describe("ThreadComposer", () => {
  it("cannot suggest the same text, and says what to do", async () => {
    const { onSubmit } = await mountComposer("suggestion");
    expect(findTestId<HTMLTextAreaElement>("review-compose-suggestion").value).toBe("±0.5%");
    expect(document.activeElement).toBe(findTestId("review-compose-suggestion"));
    expect(isSubmitOff()).toBe(true);
    expect(readTestId("review-compose")).toContain(MESSAGES.en["review.compose.unchanged"]);
    await changeValue("review-compose-suggestion", "±0.3%");
    expect(isSubmitOff()).toBe(false);
    await clickTestId("review-compose-submit");
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });

  it("turns Enter and pasted line breaks into spaces and leaves the cursor where it was", async () => {
    const { values } = await mountComposer("suggestion", { quote: "저울을 닦는다" });
    const area = findTestId<HTMLTextAreaElement>("review-compose-suggestion");
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")?.set?.call(area, "저울을\n매일 닦는다");
      area.setSelectionRange(4, 4); // Enter를 친 바로 뒤
      area.dispatchEvent(new Event("input", { bubbles: true }));
    });
    expect(values.at(-1)?.suggestion).toBe("저울을 매일 닦는다");
    expect(area.value).toBe("저울을 매일 닦는다");
    expect(area.selectionStart).toBe(4);
  });

  it("says that an empty suggestion deletes the text", async () => {
    await mountComposer("suggestion");
    await changeValue("review-compose-suggestion", "");
    expect(readTestId("review-compose")).toContain(MESSAGES.en["review.compose.delete-hint"]);
    expect(isSubmitOff()).toBe(false);
  });

  it("needs words for a comment, keeps its line breaks and shows why it was refused", async () => {
    const { values } = await mountComposer("comment", { quote: "", error: "why" });
    expect(isSubmitOff()).toBe(true);
    await changeValue("review-compose-body", "첫 줄\n둘째 줄");
    expect(values.at(-1)?.body).toBe("첫 줄\n둘째 줄");
    expect(isSubmitOff()).toBe(false);
    expect(readTestId("review-compose-error")).toBe("why");
  });
});
