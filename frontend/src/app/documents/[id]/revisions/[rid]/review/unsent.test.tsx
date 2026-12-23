// 검토 화면에서 쓰던 글을 잃거나 두 번 보내지 않는지 — 보내는 사이, 서버가 거절한 뒤(차수가 닫혔다 · 판이 얼었다 · 남이 먼저 처리했다 · 의견이 지워졌다), 다른 언어를 보고 온 뒤, 창을 닫을 때.
import { act, useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ThreadView } from "@/lib/api-review";
import { MESSAGES } from "@/lib/i18n-messages";
import { AuthLayer, changeValue, clickTestId, findTestId, hasTestId, installDomHarness, isAskedOnClose, json, listCalls, readTestId, renderUi, settle } from "@/test-utils/dom-harness";
import { makeAnchor, makeMessage, makeThread } from "@/test-utils/review-fixtures";
import {
  COMMENT,
  CREATE,
  HTML,
  installRangeBoxes,
  makeOverview,
  makeSource,
  makeThreads,
  OVERVIEW,
  PREVIEW,
  returnToTab,
  selectText,
  SOURCE,
  stubPage,
  stubTwoLangs,
  SUGGESTION,
  THREADS,
} from "@/test-utils/review-page";

import ReviewPage from "./page";

const navigation = vi.hoisted(() => ({ query: "lang=ko", push: vi.fn<(href: string) => void>() }));
vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "9", rid: "5" }),
  useSearchParams: () => new URLSearchParams(navigation.query),
  useRouter: () => ({ push: navigation.push }),
}));

installDomHarness();

const REPLY = "POST /api/review/threads/1/messages";
const EDIT = "PATCH /api/review/messages/20";
/** 까닭 없이 남긴 내 고침 제안 — 아직 고치고 지울 수 있다 */
const MINE: ThreadView = { ...SUGGESTION, messages: [makeMessage(20, "", { actions: ["edit", "delete"] })] };

beforeEach(() => {
  navigation.query = "lang=ko";
  navigation.push.mockReset();
  navigation.push.mockImplementation((href) => {
    navigation.query = href.split("?")[1];
  });
  installRangeBoxes();
});

afterEach(() => {
  vi.useRealTimers();
});

/** 답을 붙들어 두는 길 — release로 한꺼번에 놓는다 */
function holdAnswer(answer: () => Response) {
  const releases: (() => void)[] = [];
  return {
    route: () => new Promise<Response>((resolve) => releases.push(() => resolve(answer()))),
    release: async () => {
      await act(async () => releases.forEach((release) => release()));
      await settle();
    },
  };
}

/** 평문 HTTP의 복사 길(execCommand) — 복사된 글을 모은다 */
function stubCopy(): string[] {
  const copied: string[] = [];
  const execCommand = () => {
    copied.push([...document.querySelectorAll("textarea")].at(-1)?.value ?? "");
    return true;
  };
  Object.defineProperty(document, "execCommand", { value: execCommand, configurable: true });
  return copied;
}

async function visitOtherLang(): Promise<void> {
  await clickTestId("lang-tab-en");
  await returnToTab(); // 시험의 주소는 스스로 다시 그리지 않는다
  await clickTestId("lang-tab-ko");
  await returnToTab();
}

function readField(id: string): string {
  return findTestId<HTMLTextAreaElement>(id).value;
}

describe("while a comment is being sent", () => {
  it("starts no other comment until the answer is here", async () => {
    const held = holdAnswer(() => json(201, makeThread(3, { anchor: makeAnchor(4, 4), quote: "0.5%" })));
    const fetchMock = stubPage({ [CREATE]: held.route });
    await renderUi(<ReviewPage />);
    await selectText("0.5%");
    await clickTestId("review-toolbar-comment");
    await changeValue("review-compose-body", "첫 의견");
    await clickTestId("review-compose-submit");

    await selectText("닦는다"); // 답이 늦는 사이 다음 글을 고른다
    expect(hasTestId("review-toolbar")).toBe(false);
    expect(findTestId<HTMLButtonElement>("review-general-add").disabled).toBe(true);
    await held.release();
    expect(listCalls(fetchMock).filter((key) => key === THREADS)).toHaveLength(2); // 열 때 · 답을 얹은 뒤
    expect(hasTestId("review-compose")).toBe(false);
    expect(findTestId<HTMLButtonElement>("review-general-add").disabled).toBe(false);
    await clickTestId("review-toolbar-comment"); // 골라 둔 글은 그대로라 이제 쓸 수 있다
    expect(readTestId("review-compose-quote")).toBe("닦는다");
    expect(readField("review-compose-body")).toBe("");
  });

  it("does not take the cursor from a reply the reader started meanwhile", async () => {
    const held = holdAnswer(() => json(201, makeThread(3, { quote: "0.5%" })));
    stubPage({ [CREATE]: held.route });
    await renderUi(<ReviewPage />);
    await clickTestId("review-general-add");
    await changeValue("review-compose-body", "첫 의견");
    await clickTestId("review-compose-submit");
    await clickTestId("review-card-1");
    findTestId("review-reply-input-1").focus();
    await changeValue("review-reply-input-1", "답글");
    await held.release();
    expect(document.activeElement).toBe(findTestId("review-reply-input-1"));
    expect(findTestId("review-card-1").dataset.selected).toBe("true");
  });

  it("cannot be sent twice by looking at the other language in between", async () => {
    const held = holdAnswer(() => json(201, makeThread(3, { quote: "0.5%" })));
    const fetchMock = stubTwoLangs({ [CREATE]: held.route });
    await renderUi(<ReviewPage />);
    await selectText("0.5%");
    await clickTestId("review-toolbar-comment");
    await changeValue("review-compose-body", "의견");
    await clickTestId("review-compose-submit");
    await visitOtherLang();
    expect(findTestId("review-compose").getAttribute("aria-busy")).toBe("true");
    await clickTestId("review-compose-submit");
    expect(listCalls(fetchMock).filter((key) => key === CREATE)).toHaveLength(1);
    await held.release();
    expect(hasTestId("review-compose")).toBe(false);
  });

  it("does not take the cursor back to a reply just sent once the reader writes in another card", async () => {
    const held = holdAnswer(() => json(201, COMMENT));
    stubPage({ [REPLY]: held.route });
    await renderUi(<ReviewPage />);
    await clickTestId("review-card-1");
    await changeValue("review-reply-input-1", "답글");
    await clickTestId("review-reply-submit-1");
    await clickTestId("review-card-2");
    findTestId("review-reply-input-2").focus();
    await held.release();
    expect(hasTestId("review-reply-input-1")).toBe(false); // 비운 답글 칸은 고른 카드에만 있다
    expect(document.activeElement).toBe(findTestId("review-reply-input-2"));
  });

  it("holds for replies too", async () => {
    const held = holdAnswer(() => json(201, COMMENT));
    const fetchMock = stubTwoLangs({ [REPLY]: held.route });
    await renderUi(<ReviewPage />);
    await clickTestId("review-card-1");
    await changeValue("review-reply-input-1", "답글");
    await clickTestId("review-reply-submit-1");
    await visitOtherLang();
    expect(readField("review-reply-input-1")).toBe("답글");
    expect(findTestId<HTMLButtonElement>("review-reply-submit-1").disabled).toBe(true);
    await held.release();
    expect(readField("review-reply-input-1")).toBe("");
    expect(listCalls(fetchMock).filter((key) => key === REPLY)).toHaveLength(1);
  });
});

describe("when only the answer is lost", () => {
  it("shows the comment that got through, so that it is not left twice", async () => {
    let list = [COMMENT];
    stubPage({
      [THREADS]: () => json(200, makeThreads(list)),
      [CREATE]: () => {
        list = [makeThread(3, { quote: "0.5%" }), COMMENT];
        throw new TypeError("network down");
      },
    });
    await renderUi(<ReviewPage />);
    await selectText("0.5%");
    await clickTestId("review-toolbar-comment");
    await changeValue("review-compose-body", "의견");
    await clickTestId("review-compose-submit");
    expect(hasTestId("review-card-3")).toBe(true);
    expect(readTestId("review-compose-error")).toBe(MESSAGES.en["review.answer-lost"]);
    expect(readField("review-compose-body")).toBe("의견"); // 정말 안 갔을 수도 있다 — 버릴지는 사람이
  });

  it("shows the reply that got through too", async () => {
    let list = [COMMENT];
    stubPage({
      [THREADS]: () => json(200, makeThreads(list)),
      [REPLY]: () => {
        list = [{ ...COMMENT, messages: [...COMMENT.messages, makeMessage(11, "저울 천으로")] }];
        throw new TypeError("network down");
      },
    });
    await renderUi(<ReviewPage />);
    await clickTestId("review-card-1");
    await changeValue("review-reply-input-1", "저울 천으로");
    await clickTestId("review-reply-submit-1");
    expect(readTestId("review-message-11")).toContain("저울 천으로");
    expect(readTestId("review-card-error-1")).toBe(MESSAGES.en["review.answer-lost"]);
  });
});

describe("a new comment when the round closes meanwhile", () => {
  it("is refused, stays to copy, and can be sent once a round is open again", async () => {
    let isOpen = true;
    const fetchMock = stubPage({
      [OVERVIEW]: () => json(200, isOpen ? makeOverview() : makeOverview({ rounds: [], actions: [] })),
      [CREATE]: () => (isOpen ? json(201, makeThread(3, { quote: "" })) : json(409, { detail: { code: "review_round_closed" } })),
    });
    await renderUi(<ReviewPage />);
    await clickTestId("review-general-add");
    await changeValue("review-compose-body", "약어 목록이 필요합니다.");
    isOpen = false;
    await clickTestId("review-compose-submit");

    expect(readTestId("review-compose-error")).toBe(MESSAGES.en["rule.review_round_closed"]);
    expect(readTestId("review-compose-locked")).toContain(MESSAGES.en["review.readonly.no-round"]);
    expect(readField("review-compose-body")).toBe("약어 목록이 필요합니다.");
    expect(hasTestId("review-compose-submit")).toBe(false);
    isOpen = true;
    await returnToTab();
    await clickTestId("review-compose-submit");
    expect(listCalls(fetchMock).filter((key) => key === CREATE)).toHaveLength(2);
    expect(hasTestId("review-compose")).toBe(false);
  });
});

describe("a reply that can no longer be sent", () => {
  /** 답글을 보내는 순간(또는 탭을 떠난 사이) 판이 얼었다 */
  function stubFrozen() {
    const state = { isFrozen: false };
    stubPage({
      [THREADS]: () => json(200, makeThreads([{ ...COMMENT, actions: state.isFrozen ? [] : ["reply"] }])),
      [REPLY]: () => {
        state.isFrozen = true;
        return json(409, { detail: { code: "revision_not_draft" } });
      },
    });
    return state;
  }

  it("stays in a read-only box with the reason, to copy or throw away", async () => {
    const copied = stubCopy();
    stubFrozen();
    await renderUi(<ReviewPage />);
    await clickTestId("review-card-1");
    await changeValue("review-reply-input-1", "길게 쓴 답글");
    await clickTestId("review-reply-submit-1");

    expect(readTestId("review-card-error-1")).toBe(MESSAGES.en["rule.revision_not_draft"]);
    expect(readField("review-reply-input-1")).toBe("길게 쓴 답글");
    expect(findTestId<HTMLTextAreaElement>("review-reply-input-1").readOnly).toBe(true);
    expect(hasTestId("review-reply-submit-1")).toBe(false);
    expect(readTestId("review-reply-locked-1")).toContain(MESSAGES.en["review.reply-locked"]);
    await clickTestId("review-reply-locked-1-copy");
    expect(copied).toEqual(["길게 쓴 답글"]);
    await clickTestId("review-reply-locked-1-discard");
    expect(hasTestId("review-reply-input-1")).toBe(false);
  });

  it("stays after returning to the tab as well", async () => {
    const state = stubFrozen();
    await renderUi(<ReviewPage />);
    await clickTestId("review-card-1");
    await changeValue("review-reply-input-1", "길게 쓴 답글");
    state.isFrozen = true;
    await returnToTab();
    expect(readField("review-reply-input-1")).toBe("길게 쓴 답글");
  });

  it("moves to a note above the list when the comment itself was deleted", async () => {
    let isGone = false;
    stubPage({
      [THREADS]: () => json(200, makeThreads(isGone ? [SUGGESTION] : [SUGGESTION, COMMENT])),
      [REPLY]: () => {
        isGone = true;
        return json(404, { detail: { code: "review_thread_closed" } });
      },
    });
    await renderUi(<ReviewPage />);
    await clickTestId("review-card-1");
    await changeValue("review-reply-input-1", "길게 쓴 답글");
    await clickTestId("review-reply-submit-1");

    expect(hasTestId("review-card-1")).toBe(false);
    expect(findTestId("review-orphan-1").querySelector('[role="alert"]')?.textContent).toBe(MESSAGES.en["review.text-orphaned"]);
    expect(readTestId("review-orphan-1")).toContain("길게 쓴 답글");
    await clickTestId("review-orphan-1-discard");
    expect(hasTestId("review-orphan-1")).toBe(false);
  });
});

describe("my own words being edited", () => {
  it("are still there after looking at the other language", async () => {
    stubTwoLangs({ [THREADS]: () => json(200, makeThreads([MINE, COMMENT])) });
    await renderUi(<ReviewPage />);
    await clickTestId("review-message-edit-20");
    await changeValue("review-message-form-20-body", "길게 고쳐 쓴 까닭");
    await clickTestId("lang-tab-en");
    await returnToTab();
    expect(hasTestId("review-orphan-2")).toBe(false); // 영어 목록에 없을 뿐, 지워진 의견이 아니다
    await clickTestId("lang-tab-ko");
    await returnToTab();
    expect(readField("review-message-form-20-body")).toBe("길게 고쳐 쓴 까닭");
  });

  it("stay, read only, when someone replied first — even on a suggestion that had no reason to show", async () => {
    const copied = stubCopy();
    let isAnswered = false;
    const answered = { ...SUGGESTION, messages: [makeMessage(20, ""), makeMessage(21, "근거가 있나요?")] };
    stubPage({
      [THREADS]: () => json(200, makeThreads([isAnswered ? answered : MINE, COMMENT])),
      [EDIT]: () => {
        isAnswered = true;
        return json(409, { detail: { code: "review_message_locked" } });
      },
    });
    await renderUi(<ReviewPage />);
    await clickTestId("review-message-edit-20");
    await changeValue("review-message-form-20-suggestion", "0.2%");
    await changeValue("review-message-form-20-body", "새 저울의 허용 오차입니다");
    await clickTestId("review-message-form-20-submit");

    expect(readTestId("review-card-error-2")).toBe(MESSAGES.en["rule.review_message_locked"]);
    expect(readField("review-message-form-20-suggestion")).toBe("0.2%");
    expect(findTestId<HTMLTextAreaElement>("review-message-form-20-body").readOnly).toBe(true);
    expect(readTestId("review-message-form-20-locked")).toContain(MESSAGES.en["review.edit-locked"]);
    expect(hasTestId("review-message-form-20-submit")).toBe(false);
    await clickTestId("review-message-form-20-locked-copy");
    expect(copied).toEqual(["0.2%\n새 저울의 허용 오차입니다"]);
    await clickTestId("review-message-form-20-locked-discard");
    expect(hasTestId("review-message-form-20")).toBe(false);
  });

  it("are not replaced by editing a newer reply of mine", async () => {
    let isAnswered = false;
    const mine = makeMessage(11, "제 답글", { actions: ["edit", "delete"] });
    const later = [makeMessage(11, "제 답글"), makeMessage(12, "근거는요?"), makeMessage(13, "부록 2입니다", { actions: ["edit", "delete"] })];
    stubPage({ [THREADS]: () => json(200, makeThreads([{ ...COMMENT, messages: [...COMMENT.messages, ...(isAnswered ? later : [mine])] }])) });
    await renderUi(<ReviewPage />);
    await clickTestId("review-message-edit-11");
    await changeValue("review-message-form-11-body", "고쳐 쓴 답글");
    isAnswered = true;
    await returnToTab();
    expect(findTestId<HTMLButtonElement>("review-message-edit-13").disabled).toBe(true);
    await clickTestId("review-message-form-11-locked-discard");
    expect(findTestId<HTMLButtonElement>("review-message-edit-13").disabled).toBe(false);
  });

  it("stay when the filters would hide the card", async () => {
    stubPage({ [THREADS]: () => json(200, makeThreads([MINE, COMMENT])) });
    await renderUi(<ReviewPage />);
    await clickTestId("review-card-2");
    await clickTestId("review-filter-block");
    await clickTestId("review-message-edit-20");
    await changeValue("review-message-form-20-body", "고쳐 쓰던 까닭");
    await selectText("닦는다"); // 다른 문단의 글을 골라 확인한다
    await clickTestId("review-toolbar-comment");
    expect(readField("review-message-form-20-body")).toBe("고쳐 쓰던 까닭");
  });

  it("stay when someone closes the comment and another card is selected", async () => {
    let isClosed = false;
    const rejected: ThreadView = { ...SUGGESTION, state: "rejected" };
    stubPage({ [THREADS]: () => json(200, makeThreads([isClosed ? rejected : MINE, COMMENT])) });
    await renderUi(<ReviewPage />);
    await clickTestId("review-message-edit-20");
    await changeValue("review-message-form-20-body", "고쳐 쓰던 까닭");
    await clickTestId("review-card-1");
    isClosed = true;
    await returnToTab();
    expect(readField("review-message-form-20-body")).toBe("고쳐 쓰던 까닭");
  });

  it("are shown to copy when that message was deleted in another window", async () => {
    let isGone = false;
    const reply = makeMessage(11, "제 답글", { actions: ["edit", "delete"] });
    stubPage({ [THREADS]: () => json(200, makeThreads([{ ...COMMENT, messages: isGone ? COMMENT.messages : [...COMMENT.messages, reply] }])) });
    await renderUi(<ReviewPage />);
    await clickTestId("review-message-edit-11");
    await changeValue("review-message-form-11-body", "고쳐 쓴 답글");
    isGone = true;
    await returnToTab();
    expect(readTestId("review-edit-lost-1")).toContain("고쳐 쓴 답글");
  });
});

describe("picking the text again", () => {
  it("puts the cursor back in the box even at the same place", async () => {
    stubPage();
    await renderUi(<ReviewPage />);
    await selectText("0.5%");
    await clickTestId("review-toolbar-comment");
    findTestId("review-compose-body").blur();
    await selectText("0.5%", " 이내로");
    await clickTestId("review-toolbar-comment");
    expect(readTestId("review-compose-quote")).toBe("0.5% 이내로");
    expect(document.activeElement).toBe(findTestId("review-compose-body"));
  });

  it("clears the changed-document bar once the comment is in or the document was read again", async () => {
    let version = 3;
    const created = makeThread(3, { anchor: makeAnchor(4, 4), quote: "0.6%" });
    let list: ThreadView[] = [];
    stubPage({
      [SOURCE]: () => json(200, makeSource(version)),
      [THREADS]: () => json(200, makeThreads(list, version)),
      [PREVIEW]: () => json(200, { html: version === 3 ? HTML : HTML.replace("0.5%", "0.6%"), checks: [], numbers: [], targets: [], guides: [], blocks: [] }),
      [CREATE]: (init) => {
        version = 4; // 작성자가 그 사이 저장했다
        if (!String(init?.body).includes('"quote":"0.6%"')) return json(422, { detail: { code: "review_anchor_not_found" } });
        list = [created];
        return json(201, created);
      },
    });
    await renderUi(<ReviewPage />);
    await selectText("0.5%");
    await clickTestId("review-toolbar-comment");
    await changeValue("review-compose-body", "근거를 적어 주세요.");
    await clickTestId("review-compose-submit");
    await clickTestId("review-refresh");
    await clickTestId("review-compose-submit"); // 다시 고르지 않고 한 번 더 — 지금 문서에도 그 글은 없다
    expect(hasTestId("review-stale-bar")).toBe(true);
    await clickTestId("review-refresh");
    expect(hasTestId("review-stale-bar")).toBe(false);

    await clickTestId("review-compose-submit");
    expect(hasTestId("review-stale-bar")).toBe(true);
    await selectText("0.6%");
    await clickTestId("review-toolbar-comment");
    await clickTestId("review-compose-submit");
    expect(hasTestId("review-card-3")).toBe(true);
    expect(hasTestId("review-stale-bar")).toBe(false);
  });
});

/** 문서 화면에 다녀오는 앱 — 그동안 검토 화면은 내려간다 */
function App() {
  const [isAway, setIsAway] = useState(false);
  return (
    <AuthLayer>
      <button type="button" data-testid="go" onClick={() => setIsAway((away) => !away)} />
      {isAway ? null : <ReviewPage />}
    </AuthLayer>
  );
}

describe("going to another screen of the app", () => {
  it("keeps the words written so far, and forgets a comment that got through meanwhile", async () => {
    const held = holdAnswer(() => json(201, makeThread(3, { quote: "0.5%" })));
    stubPage({ [CREATE]: held.route });
    await renderUi(<App />);
    await selectText("0.5%");
    await clickTestId("review-toolbar-comment");
    await changeValue("review-compose-body", "쓰던 의견");
    await clickTestId("review-card-1");
    await changeValue("review-reply-input-1", "쓰던 답글");
    await clickTestId("go");
    await clickTestId("go");
    expect(readTestId("review-compose-quote")).toBe("0.5%");
    expect([readField("review-compose-body"), readField("review-reply-input-1")]).toEqual(["쓰던 의견", "쓰던 답글"]);

    await clickTestId("review-compose-submit");
    await clickTestId("go");
    await held.release();
    await clickTestId("go");
    expect(hasTestId("review-compose")).toBe(false);
    expect(readField("review-reply-input-1")).toBe("쓰던 답글");
  });

  it("shows a comment and a reply that were answered only after coming straight back", async () => {
    let list = [COMMENT];
    const created = holdAnswer(() => {
      list = [makeThread(3, { quote: "0.5%" }), ...list];
      return json(201, list[0]);
    });
    const replied = holdAnswer(() => {
      list = list.map((thread) => (thread.id === COMMENT.id ? { ...COMMENT, messages: [...COMMENT.messages, makeMessage(11, "저울 천으로")] } : thread));
      return json(201, list.at(-1));
    });
    stubPage({ [CREATE]: created.route, [REPLY]: replied.route, [THREADS]: () => json(200, makeThreads(list)) });
    await renderUi(<App />);
    await selectText("0.5%");
    await clickTestId("review-toolbar-comment");
    await changeValue("review-compose-body", "쓰던 의견");
    await clickTestId("review-compose-submit");
    await clickTestId("go");
    await clickTestId("go"); // 답이 오기 전 — 목록은 새 의견 없이 읽혔다
    expect(findTestId("review-compose").getAttribute("aria-busy")).toBe("true");
    await created.release();
    expect(hasTestId("review-compose")).toBe(false);
    expect(hasTestId("review-card-3")).toBe(true);

    await clickTestId("review-card-1");
    await changeValue("review-reply-input-1", "저울 천으로");
    await clickTestId("review-reply-submit-1");
    await clickTestId("go");
    await clickTestId("go");
    await replied.release();
    expect(readTestId("review-message-11")).toContain("저울 천으로");
  });
});

describe("closing the window", () => {
  it("asks only while there are words that were not sent", async () => {
    stubTwoLangs({ [THREADS]: () => json(200, makeThreads([MINE, COMMENT])) });
    await renderUi(<App />);
    await selectText("0.5%");
    await clickTestId("review-toolbar-suggest");
    await clickTestId("review-message-edit-20");
    expect(isAskedOnClose()).toBe(false); // 고르고 열기만 했다

    await changeValue("review-compose-suggestion", "0.3%");
    expect(isAskedOnClose()).toBe(true);
    await clickTestId("review-compose-cancel");
    expect(isAskedOnClose()).toBe(false);

    await clickTestId("review-card-1");
    await changeValue("review-reply-input-1", "답글");
    await clickTestId("lang-tab-en"); // 다른 언어를 보는 동안에도
    await returnToTab();
    expect(isAskedOnClose()).toBe(true);
    await clickTestId("lang-tab-ko");
    await returnToTab();
    await changeValue("review-reply-input-1", "");
    expect(isAskedOnClose()).toBe(false);

    await changeValue("review-message-form-20-body", "까닭");
    expect(isAskedOnClose()).toBe(true);
  });

  it("asks on another screen of the app too, until they are sent or thrown away", async () => {
    stubPage();
    await renderUi(<App />);
    await selectText("0.5%");
    await clickTestId("review-toolbar-comment");
    await changeValue("review-compose-body", "쓰던 의견");
    await clickTestId("go");
    expect(isAskedOnClose()).toBe(true);
    await clickTestId("go");
    await clickTestId("review-compose-cancel");
    await clickTestId("go");
    expect(isAskedOnClose()).toBe(false);
  });
});
