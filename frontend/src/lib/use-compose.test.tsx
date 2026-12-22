// 새 의견 쓰기 들기 시험 — 묶음(언어)마다 따로, 다시 시작하면 글을 이어받고, 되면 보낸 초안만 비우고, 안 되면 글과 까닭이 남는다.
import { act, useState } from "react";
import { describe, expect, it } from "vitest";

import { installDomHarness, renderUi } from "@/test-utils/dom-harness";

import type { AnchorInput } from "./api-review";
import { useCompose, type ComposeStore } from "./use-compose";

installDomHarness();

const ANCHOR: AnchorInput = { block_id: "b-aaaa", quote: "0.5%", prefix: "", suffix: "", start: 0 };

async function mountCompose() {
  let setScope: (scope: string) => void = () => undefined;
  const stores: Record<string, ComposeStore> = {};
  function Host({ scope }: { scope: string }) {
    stores[scope] = useCompose(scope);
    return null;
  }
  function Parent() {
    const [scope, set] = useState("ko");
    setScope = set;
    return <Host scope={scope} />;
  }
  await renderUi(<Parent />);
  return { read: (scope = "ko") => stores[scope], visit: (scope: string) => act(async () => setScope(scope)) };
}

describe("useCompose", () => {
  it("keeps a draft per language, and says something is unsent whichever is shown", async () => {
    const { read, visit } = await mountCompose();
    await act(async () => read().start("comment", ANCHOR));
    expect(read().hasUnsent).toBe(false); // 고르기만 한 것은 잃을 글이 아니다
    await act(async () => read().change({ body: "쓰던 글", suggestion: "0.5%" }));
    await visit("en");
    expect(read("en")).toMatchObject({ draft: null, hasUnsent: true });
    await visit("ko");
    expect(read().draft?.body).toBe("쓰던 글");
    await act(async () => read().cancel());
    expect(read()).toMatchObject({ draft: null, hasUnsent: false });
  });

  it("clears only the draft it sent, not one started while waiting", async () => {
    const { read } = await mountCompose();
    await act(async () => read().start("comment", null));
    await act(async () => read().change({ body: "첫 의견", suggestion: "" }));
    let answer: (value: string) => void = () => undefined;
    let result: Promise<string> = Promise.resolve("");
    await act(async () => {
      result = read().post(() => new Promise<string>((resolve) => (answer = resolve)));
    });
    expect(read().isBusy).toBe(true);
    await act(async () => read().start("comment", ANCHOR));
    await act(async () => answer("답"));
    await expect(result).resolves.toBe("답");
    expect(read()).toMatchObject({ isBusy: false, draft: { anchor: ANCHOR } });
  });

  it("keeps the words and the reason when it could not be sent, until it is started again", async () => {
    const { read } = await mountCompose();
    await act(async () => read().start("comment", null));
    await act(async () => read().change({ body: "의견", suggestion: "" }));
    const down = new Error("down");
    await act(async () => {
      await expect(read().post(() => Promise.reject(down))).rejects.toBe(down);
    });
    expect(read()).toMatchObject({ isBusy: false, error: down, draft: { body: "의견" } });
    await act(async () => read().start("comment", ANCHOR));
    expect(read()).toMatchObject({ error: null, draft: { body: "의견", anchor: ANCHOR } });
  });
});
