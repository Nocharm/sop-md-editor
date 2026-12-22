// 보내지 않은 검토 글 시험 — 언어마다 따로, 되면 보낸 초안만 비우고 안 되면 글과 까닭이 남는다. 화면이 내려간 사이에도(답이 와도), 새로 고쳐도, 저장소가 막혀도, 같은 탭에 다시 로그인해도(같은 사람 · 다른 사람) 어떻게 되는지.
import { act, useState } from "react";
import { describe, expect, it, vi } from "vitest";

import { changeValue, findTestId, hasTestId, installDomHarness, isAskedOnClose, renderUi } from "@/test-utils/dom-harness";

import type { DocLang } from "./api-documents";
import type { AnchorInput } from "./api-review";
import { LoginIdContext } from "./signed-in-user";
import { forgetUnsentWork } from "./unsent-work";
import { useForgetOthers } from "./use-forget-others";
import { useTabTextWarning } from "./use-leave-warning";
import { useUnsentWork, type UnsentWorkStore } from "./use-unsent-work";

installDomHarness();

const ANCHOR: AnchorInput = { block_id: "b-aaaa", quote: "0.5%", prefix: "", suffix: "", start: 0 };
const KEY = "smde.unsentReview.1.qa.member.7.ko";

interface Place {
  revisionId: number;
  lang: DocLang;
}

/** 7번 판 한국어로 연 화면, qa.member로 로그인해서 — visit(null)이면 앱 안의 다른 화면으로 간 것(이 화면은 내려간다) */
async function mountScreen() {
  let store: UnsentWorkStore | null = null;
  let go: (place: Place | null) => void = () => undefined;
  let signIn: (loginId: string | null) => void = () => undefined;
  function Screen({ revisionId, lang }: Place) {
    const current = useUnsentWork(revisionId, lang);
    store = current;
    return <textarea data-testid="body" value={current.compose.draft?.body ?? ""} onChange={(event) => current.compose.change({ body: event.target.value, suggestion: "" })} />;
  }
  // 인증 층처럼 — 로그인하지 않은 동안은 화면이 없고, 로그인한 사람을 알면 다른 사람의 글을 지우고 그 사람의 글이 있으면 창을 닫을 때 묻는다
  function App() {
    const [place, setPlace] = useState<Place | null>({ revisionId: 7, lang: "ko" });
    const [loginId, setLoginId] = useState<string | null>("qa.member");
    go = setPlace;
    signIn = setLoginId;
    useForgetOthers(loginId);
    useTabTextWarning(loginId);
    return place === null || loginId === null ? null : (
      <LoginIdContext.Provider value={loginId}>
        <Screen {...place} />
      </LoginIdContext.Provider>
    );
  }
  await renderUi(<App />);
  const read = (): UnsentWorkStore => {
    if (!store) throw new Error("the screen is not shown");
    return store;
  };
  const visit = (lang: DocLang | null, revisionId = 7) => act(async () => go(lang === null ? null : { revisionId, lang }));
  return {
    read,
    visit,
    /** 새로 고침 — 남는 것은 탭의 저장소뿐이다 */
    reload: async (lang: DocLang = "ko") => {
      await visit(null);
      forgetUnsentWork();
      await visit(lang);
    },
    /** 세션이 끝나 로그인 화면에 다녀온다 — isReloaded면 그 사이 페이지를 새로 읽었다(Keycloak으로 가는 길) */
    signInAgain: async (loginId: string, isReloaded: boolean) => {
      await act(async () => signIn(null));
      if (isReloaded) forgetUnsentWork();
      await act(async () => signIn(loginId));
    },
    write: async (body: string, anchor: AnchorInput | null = null) => {
      await act(async () => read().compose.start("comment", anchor));
      await act(async () => read().compose.change({ body, suggestion: anchor?.quote ?? "" }));
    },
  };
}

function holdAnswer() {
  let answer: (value: string) => void = () => undefined;
  let refuse: (reason: unknown) => void = () => undefined;
  const promise = new Promise<string>((resolve, reject) => {
    answer = resolve;
    refuse = reject;
  });
  return { send: () => promise, answer: (value: string) => act(async () => answer(value)), refuse: (reason: unknown) => act(async () => refuse(reason)) };
}

describe("a new comment", () => {
  it("is kept per language, and closing the window asks about it whichever language is shown", async () => {
    const { read, visit, write } = await mountScreen();
    await act(async () => read().compose.start("comment", ANCHOR));
    expect(isAskedOnClose()).toBe(false); // 고르기만 한 것은 잃을 글이 아니다
    await write("쓰던 글", ANCHOR);
    await visit("en");
    expect(read().compose.draft).toBeNull();
    expect(isAskedOnClose()).toBe(true);
    await visit("ko");
    expect(read().compose.draft?.body).toBe("쓰던 글");
    await act(async () => read().compose.cancel());
    expect(read().compose.draft).toBeNull();
    expect(isAskedOnClose()).toBe(false);
  });

  it("clears only the draft it sent, not one started while waiting", async () => {
    const { read, write } = await mountScreen();
    await write("첫 의견");
    const held = holdAnswer();
    let result: Promise<string> = Promise.resolve("");
    await act(async () => {
      result = read().compose.post(held.send);
    });
    expect(read().compose.isBusy).toBe(true);
    await act(async () => read().compose.start("comment", ANCHOR));
    await held.answer("답");
    await expect(result).resolves.toBe("답");
    expect(read().compose).toMatchObject({ isBusy: false, draft: { anchor: ANCHOR } });
  });

  it("keeps the words and the reason when it could not be sent, until it is started again", async () => {
    const { read, write } = await mountScreen();
    await write("의견");
    const down = new Error("down");
    await act(async () => {
      await expect(read().compose.post(() => Promise.reject(down))).rejects.toBe(down);
    });
    expect(read().compose).toMatchObject({ isBusy: false, error: down, draft: { body: "의견" } });
    await act(async () => read().compose.start("comment", ANCHOR));
    expect(read().compose).toMatchObject({ error: null, draft: { body: "의견", anchor: ANCHOR } });
  });
});

describe("leaving the screen for another one", () => {
  it("keeps the words, and what is still being sent stays so — it cannot be sent twice", async () => {
    const { read, visit, write } = await mountScreen();
    await write("쓰던 의견");
    const held = holdAnswer();
    await act(async () => void read().compose.post(held.send));
    await act(async () => read().cards.update(12, { reply: "쓰던 답글" }));
    await visit(null);
    expect(hasTestId("body")).toBe(false);
    expect(isAskedOnClose()).toBe(true); // 그 글을 쓰던 화면이 아니어도
    await visit("ko");
    expect(read().compose).toMatchObject({ isBusy: true, draft: { body: "쓰던 의견" } });
    expect(read().cards.works[12].reply).toBe("쓰던 답글");
    await held.answer("답");
    expect(read().compose).toMatchObject({ isBusy: false, draft: null });
  });

  it("forgets a comment that was answered meanwhile", async () => {
    const { read, visit, write } = await mountScreen();
    await write("보낸 의견");
    const held = holdAnswer();
    await act(async () => void read().compose.post(held.send));
    await visit(null);
    expect(isAskedOnClose()).toBe(true); // 아직 갔는지 모른다
    await held.answer("답");
    expect(isAskedOnClose()).toBe(false);
    expect(window.sessionStorage.getItem(KEY)).toBeNull();
    await visit("ko");
    expect(read().compose.draft).toBeNull();
  });

  it("does not bring back a refusal that was seen, unless it explains words that are still here", async () => {
    const { read, visit } = await mountScreen();
    const refusal = new Error("closed");
    await act(async () => read().cards.update(1, { error: refusal }));
    await act(async () => read().cards.update(2, { error: refusal, reply: "보내지 못한 답글" }));
    await visit(null);
    await visit("ko");
    expect(read().cards.works[1].error).toBeNull();
    expect(read().cards.works[2]).toMatchObject({ error: refusal, reply: "보내지 못한 답글" });
  });
});

describe("reloading the page", () => {
  it("brings back what was typed — not what was only opened, being sent or refused", async () => {
    const { read, reload, write } = await mountScreen();
    await write("쓰던 의견", ANCHOR);
    await act(async () => read().cards.update(12, { reply: "쓰던 답글", isBusy: true, error: new Error("x") }));
    await act(async () => read().cards.update(13, { edit: { messageId: 130, body: "고치던 글", suggestion: "", isTouched: true } }));
    await act(async () => read().cards.update(14, { edit: { messageId: 140, body: "열기만 한 글", suggestion: "", isTouched: false } }));
    await reload();
    expect(read().compose).toMatchObject({ isBusy: false, error: null, draft: { kind: "comment", anchor: ANCHOR, body: "쓰던 의견" } });
    expect(read().cards.works).toEqual({
      12: { reply: "쓰던 답글", edit: null, isBusy: false, error: null },
      13: { reply: "", edit: { messageId: 130, body: "고치던 글", suggestion: "", isTouched: true }, isBusy: false, error: null },
    });
    expect(isAskedOnClose()).toBe(true);
  });

  it("asks about words written in a language that has not been opened again yet", async () => {
    const { read, reload, write } = await mountScreen();
    await write("쓰던 의견");
    await reload("en");
    expect(read().compose.draft).toBeNull();
    expect(isAskedOnClose()).toBe(true);
  });

  it("keeps every revision apart, and leaves nothing behind once the words are gone", async () => {
    const { read, visit, write } = await mountScreen();
    await write("쓰던 의견");
    expect(Object.keys(window.sessionStorage)).toEqual([KEY]);
    await visit("ko", 8);
    expect(read().compose.draft).toBeNull();
    expect(isAskedOnClose()).toBe(true); // 7번 판에 쓰던 것이 있다
    await visit("ko");
    await act(async () => read().compose.change({ body: "  ", suggestion: "" }));
    expect(Object.keys(window.sessionStorage)).toEqual([]);
    expect(isAskedOnClose()).toBe(false);
  });

  it("starts empty instead of breaking when what the tab kept cannot be read", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    window.sessionStorage.setItem(KEY, "{broken");
    const { read } = await mountScreen();
    expect(read().compose.draft).toBeNull();
    expect(window.sessionStorage.getItem(KEY)).toBeNull();
    expect(warn).toHaveBeenCalledWith(expect.stringContaining("unsent work"), { error: "SyntaxError" });
  });
});

describe.each([
  ["with the page loaded again on the way", true],
  ["without leaving the page", false],
])("signing in again in the same tab, %s", (_, isReloaded) => {
  it("brings the words back to the same person", async () => {
    const { read, signInAgain, write } = await mountScreen();
    await write("쓰던 의견", ANCHOR);
    await act(async () => read().cards.update(12, { reply: "쓰던 답글" }));
    await signInAgain("qa.member", isReloaded);
    expect(read().compose.draft).toMatchObject({ body: "쓰던 의견", anchor: ANCHOR });
    expect(read().cards.works[12].reply).toBe("쓰던 답글");
    expect(isAskedOnClose()).toBe(true);
  });

  it("shows nothing of it to someone else, and leaves nothing of it in the tab", async () => {
    const { read, signInAgain, write } = await mountScreen();
    await write("쓰던 의견", ANCHOR);
    await act(async () => read().cards.update(12, { reply: "쓰던 답글" }));
    await signInAgain("member", isReloaded); // 앞사람의 아이디 끝과 같은 아이디
    expect(read()).toMatchObject({ compose: { draft: null }, cards: { works: {} } });
    expect(isAskedOnClose()).toBe(false);
    expect(Object.keys(window.sessionStorage)).toEqual([]);
    await signInAgain("qa.member", isReloaded); // 그 뒤에 앞사람이 돌아와도 이미 없다
    expect(read().compose.draft).toBeNull();
  });
});

describe("a tab that cannot keep anything", () => {
  it("still has the words after another screen of the app, and says they are unsent", async () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new DOMException("full", "QuotaExceededError");
    });
    const { visit, write } = await mountScreen();
    await write("쓰던");
    await changeValue("body", "쓰던 의견");
    await visit(null);
    await visit("ko");
    expect(findTestId<HTMLTextAreaElement>("body").value).toBe("쓰던 의견");
    expect(isAskedOnClose()).toBe(true); // 창을 닫으면 사라지니 묻는다
    expect(warn).toHaveBeenCalledWith(expect.stringContaining("kept text"), { error: "QuotaExceededError" });
  });
});
