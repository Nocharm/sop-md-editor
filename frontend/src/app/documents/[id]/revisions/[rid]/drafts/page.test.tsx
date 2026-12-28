// AI 초안 확인 화면 시험 — 첫 초안부터 크게, 확인하면 다음으로 · 수가 오름, 고친 글은 함께 저장되고 거절되면 남는다, 버리기는 한 번 묻는다, 장을 한꺼번에, 다 하면 점검 보고서로, 읽지 않은 것을 확인하지 않게 누른 채 둔 Enter는 듣지 않는다.
import { act } from "react";
import { describe, expect, it, vi } from "vitest";

import type { PairRow } from "@/lib/api-pairs";
import type { PairDetail } from "@/lib/api-report";
import { HELD_STEP_MS } from "@/lib/use-held-step";
import { changeValue, clickTestId, findTestId, hasTestId, installDomHarness, json, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";

import DraftsPage from "./page";

const navigation = vi.hoisted(() => ({ query: "" }));
vi.mock("next/navigation", () => ({ useParams: () => ({ id: "3", rid: "7" }), useSearchParams: () => new URLSearchParams(navigation.query) }));

installDomHarness();

function makeRow(id: string, chapter: string | null, isDraft: boolean, ko = id): PairRow {
  return {
    block_id: id,
    en: { line: 4, html: `<p>${id} in English</p>`, hash: `en-${id}`, is_draft: isDraft, can_draft: false },
    ko: { line: 5, html: `<p>${ko}</p>`, hash: `ko-${id}`, is_draft: false, can_draft: false },
    issues: [],
    chapter,
    suspect: null,
  };
}

const STATE = { is_on: true, can_check: true, drafts: [{ lang: "en", blocks: 0, batches: [] }], check: { seen: 0, suspects: 0, unseen: 0, skipped: {}, batches: [] } };

function makeDetail(id: string, change: Partial<PairDetail> = {}): PairDetail {
  return {
    row: makeRow(id, "b-ch01", true),
    place: { number: "5.1", names: { ko: "세척" } },
    pieces: { en: [{ kind: "text", text: `${id} for 20 minutes`, marks: [] }], ko: [{ kind: "text", text: `${id} 20분`, marks: [] }] },
    facts: [{ kind: "number", en: "20", ko: "20", is_same: true }, { kind: "unit", en: "", ko: "분", is_same: false }],
    ...change,
  };
}

interface Sent {
  url: string;
  body: Record<string, unknown>;
}

async function mount({ query = "", refuse = false, detail = {}, saved }: { query?: string; refuse?: boolean; detail?: Partial<PairDetail>; saved?: Promise<void> } = {}) {
  navigation.query = query;
  const rows = new Map(["b-aaaa", "b-bbbb", "b-cccc"].map((id) => [id, makeRow(id, "b-ch01", true)]));
  const sent: Sent[] = [];
  const answer = (ids: string[]) => {
    for (const id of ids) rows.set(id, makeRow(id, "b-ch01", false));
    return json(200, { rows: ids.map((id) => rows.get(id)), changed: [], state: STATE });
  };
  const readBody = (init: RequestInit | undefined) => JSON.parse(String(init?.body)) as Record<string, unknown>;
  const routes: Parameters<typeof stubApi>[0] = {
    "GET /api/revisions/7": () => json(200, { id: 7, document: { id: 3, doc_no: "SOP-1", title: "Tank", kind: "SOP" }, seq: 1, state: "draft", rev: "1.0", sources: [{ lang: "ko" }, { lang: "en" }] }),
    "GET /api/revisions/7/pairs": () => json(200, { rows: [makeRow("b-ch01", null, false, "절차"), ...rows.values()] }),
    "GET /api/ai/revisions/7": () => json(200, STATE),
    "POST /api/revisions/7/sources/en/drafts": (init) => {
      const body = readBody(init);
      sent.push({ url: "settle", body });
      return answer((body.blocks as { block_id: string }[]).map(({ block_id: id }) => id));
    },
  };
  routes["POST /api/ai/revisions/7/draft"] = (init) => {
    const [id] = readBody(init).block_ids as string[];
    sent.push({ url: "make", body: readBody(init) });
    rows.set(id, makeRow(id, "b-ch01", true));
    return json(200, { rows: [rows.get(id)], failed: [], state: STATE });
  };
  for (const id of rows.keys()) {
    routes[`GET /api/revisions/7/pairs/${id}`] = () => json(200, makeDetail(id, detail));
    routes[`PUT /api/revisions/7/sources/en/blocks/${id}/pieces`] = async (init) => {
      sent.push({ url: "pieces", body: readBody(init) });
      await saved; // 느린 저장
      return refuse ? json(422, { detail: { code: "piece_text_invalid", reason: "empty" } }) : answer([id]);
    };
  }
  stubApi(routes);
  await renderUi(<DraftsPage />);
  await settle();
  return sent;
}

/** 마우스로 누른다 — 글쇠로 누른 확인은 포커스가 온 뒤 잠깐 듣지 않는다 */
async function pressConfirm() {
  await act(async () => {
    findTestId("draft-confirm").dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true, detail: 1 }));
  });
  await settle();
}

/** 확인된 것이 잠깐 보인 뒤 다음으로 넘어간다 */
async function waitForStep() {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, HELD_STEP_MS + 20));
  });
  await settle();
}

const readStatus = (id: string) => findTestId(`draft-item-en:${id}`).dataset.status;
const readCurrent = () => (hasTestId("draft-panel") ? findTestId("draft-panel").dataset.key : null);

describe("DraftsPage", () => {
  it("opens the first draft large, with what the app compared, and moves on when it is confirmed", async () => {
    const sent = await mount();
    expect([readTestId("drafts-progress"), readCurrent(), readTestId("draft-place"), readTestId("draft-source")]).toEqual(["0 / 3 confirmed", "en:b-aaaa", "5.1 세척", "b-aaaa 20분"]);
    expect([readTestId("draft-fact-0"), readTestId("draft-fact-1")]).toEqual(["Unit 분 ≠ none", "Number 20"]); // 어긋난 것 먼저
    expect(document.activeElement).toBe(findTestId("draft-confirm"));
    await pressConfirm();
    expect(sent).toEqual([{ url: "settle", body: { action: "confirm", blocks: [{ block_id: "b-aaaa", hash: "en-b-aaaa", partner_hash: "ko-b-aaaa" }] } }]);
    expect([readTestId("drafts-progress"), readStatus("b-aaaa"), readCurrent()]).toEqual(["1 / 3 confirmed", "confirmed", "en:b-aaaa"]); // 확인된 것을 잠깐 보인다
    await waitForStep();
    expect(readCurrent()).toBe("en:b-bbbb");
  });

  it("goes on at once when pressed again meanwhile, without confirming the next one", async () => {
    const sent = await mount();
    await pressConfirm();
    await pressConfirm();
    expect([readCurrent(), readStatus("b-bbbb"), sent.length]).toEqual(["en:b-bbbb", "draft", 1]);
    await waitForStep();
    expect(readCurrent()).toBe("en:b-bbbb"); // 앞의 기다림이 한 번 더 넘기지 않는다
  });

  it("stays where the person went while the confirmed one was shown", async () => {
    await mount();
    await pressConfirm();
    await clickTestId("draft-item-en:b-cccc");
    await waitForStep();
    expect(readCurrent()).toBe("en:b-cccc");
  });

  it("starts at the paragraph of the address", async () => {
    await mount({ query: "block=b-cccc" });
    expect(readCurrent()).toBe("en:b-cccc");
  });

  it("saves the changed text while confirming, and keeps it when it is refused", async () => {
    const sent = await mount({ refuse: true });
    await changeValue("draft-piece-0", "Rinse\nfor 20 minutes");
    expect(findTestId<HTMLTextAreaElement>("draft-piece-0").value).toBe("Rinse for 20 minutes"); // 조각은 한 줄이다
    await pressConfirm();
    expect(sent).toEqual([{ url: "pieces", body: { hash: "en-b-aaaa", partner_hash: "ko-b-aaaa", texts: ["Rinse for 20 minutes"], confirm: true } }]);
    expect([readCurrent(), findTestId<HTMLTextAreaElement>("draft-piece-0").value, hasTestId("draft-failure")]).toEqual(["en:b-aaaa", "Rinse for 20 minutes", true]);
  });

  it("moves on after an edited one too, and a late save does not hold up the one looked at by then", async () => {
    let answer: () => void = () => undefined;
    await mount({ saved: new Promise((resolve) => (answer = resolve)) });
    await changeValue("draft-piece-0", "Edited");
    await pressConfirm();
    await clickTestId("draft-item-en:b-bbbb");
    await pressConfirm();
    await act(async () => answer()); // 앞의 저장이 뒤의 것이 머무는 동안 답한다
    await settle();
    expect([readCurrent(), readStatus("b-aaaa")]).toEqual(["en:b-bbbb", "confirmed"]);
    await waitForStep();
    expect(readCurrent()).toBe("en:b-cccc");
  });

  it("keeps an edit while another draft is looked at", async () => {
    await mount();
    await changeValue("draft-piece-0", "Edited");
    await clickTestId("draft-item-en:b-bbbb");
    await clickTestId("draft-previous");
    await settle();
    expect(findTestId<HTMLTextAreaElement>("draft-piece-0").value).toBe("Edited");
  });

  it("asks before discarding, and a discarded draft leaves the list", async () => {
    const sent = await mount();
    await clickTestId("draft-discard");
    expect(sent).toEqual([]);
    await clickTestId("draft-discard-yes");
    await settle();
    expect(sent[0].body).toMatchObject({ action: "discard" });
    expect([hasTestId("draft-item-en:b-aaaa"), readTestId("drafts-progress"), readCurrent()]).toEqual([false, "0 / 2 confirmed", "en:b-bbbb"]);
  });

  it("writes a draft again, and counts it once it is confirmed", async () => {
    const sent = await mount();
    await clickTestId("draft-remake");
    await settle();
    expect(sent.map(({ url }) => url)).toEqual(["settle", "make"]);
    expect([readCurrent(), readStatus("b-aaaa"), readTestId("drafts-progress")]).toEqual(["en:b-aaaa", "draft", "0 / 3 confirmed"]);
    await pressConfirm();
    expect([readStatus("b-aaaa"), readTestId("drafts-progress")]).toEqual(["confirmed", "1 / 3 confirmed"]);
  });

  it("confirms a chapter after asking, then shows the way to the report", async () => {
    const sent = await mount();
    await clickTestId("draft-chapter-all-b-ch01");
    expect(sent).toEqual([]);
    await clickTestId("draft-item-en:b-bbbb"); // 하나를 골라 보던 중이어도
    await clickTestId("draft-chapter-yes-b-ch01");
    await settle();
    expect((sent[0].body.blocks as unknown[]).length).toBe(3);
    expect(readTestId("drafts-progress")).toBe("3 / 3 confirmed");
    expect(findTestId<HTMLAnchorElement>("drafts-open-report").getAttribute("href")).toBe("/documents/3/revisions/7/report");
  });

  it("confirms only what was on the screen when it asked, and leaves out a draft being edited", async () => {
    const sent = await mount();
    await changeValue("draft-piece-0", "Edited");
    await clickTestId("draft-chapter-all-b-ch01");
    expect(findTestId("draft-chapter-b-ch01").textContent).toContain("Confirm all 2 suggestions of this chapter");
    await clickTestId("draft-item-en:b-bbbb"); // 묻는 사이 하나를 따로 확인한다
    await pressConfirm();
    await clickTestId("draft-chapter-yes-b-ch01");
    await settle();
    const listIds = ({ body }: Sent) => (body.blocks as { block_id: string }[]).map(({ block_id: id }) => id);
    expect(sent.map(listIds)).toEqual([["b-bbbb"], ["b-bbbb", "b-cccc"]]); // 물을 때의 것 그대로 — 이미 확인한 것은 서버가 건너뛴다
    expect(readStatus("b-aaaa")).toBe("draft");
  });

  it("does not confirm the next one while Enter is held down", async () => {
    await mount();
    const press = async (init: KeyboardEventInit) => {
      const event = new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true, ...init });
      await act(async () => {
        findTestId("draft-confirm").dispatchEvent(event);
      });
      return event.defaultPrevented;
    };
    expect([await press({ repeat: true }), await press({})]).toEqual([true, false]);
  });

  it("shows a paragraph that cannot be taken apart as it is, with the way to the editor", async () => {
    await mount({ detail: { pieces: { en: null, ko: null } } });
    expect([hasTestId("draft-piece-0"), findTestId("draft-not-editable").querySelector("a")?.getAttribute("href")]).toEqual([false, "/documents/3/revisions/7?lang=en&line=4"]);
  });
});
