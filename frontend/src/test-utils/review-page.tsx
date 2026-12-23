// 검토 화면 시험 도우미 — 판 · 원문 · 차수 · 의견의 견본과 읽기 다섯의 가짜 답, 미리보기에서 글 고르기(jsdom의 진짜 Selection), 탭으로 돌아오기. 시험 파일에서만 부른다(next/navigation은 시험마다 스스로 가짜로 바꾼다).
import { act } from "react";

import type { DocLang, RevisionDetail, SourceMeta, SourceView } from "@/lib/api-documents";
import type { ReviewOverview, ThreadsView, ThreadView } from "@/lib/api-review";

import { findTestId, json, settle, stubApi } from "./dom-harness";
import { makeAnchor, makeMessage, makeRound, makeThread } from "./review-fixtures";

export const REVISION = "GET /api/revisions/5";
export const OVERVIEW = "GET /api/revisions/5/review";
export const THREADS = "GET /api/revisions/5/review/threads?lang=ko";
export const SOURCE = "GET /api/revisions/5/sources/ko";
export const PREVIEW = "POST /api/revisions/5/preview";
export const CREATE = "POST /api/revisions/5/review/threads";
export const HTML =
  '<h2 data-line="0" data-block-id="b-head">6.2 원료 칭량</h2>' +
  '<p data-line="4" data-block-id="b-aaaa">칭량은 <strong>0.5%</strong> 이내로 한다.</p>' +
  '<p data-line="6" data-block-id="b-bbbb">저울을 닦는다.</p>';
/** 그린 흐름도(서버 app/dialect/flowchart/svg.py 꼴) — 두 줄로 나뉜 상자, 글이 똑같은 상자 둘, 화살표 글 하나. 블록 글은 FLOW_TEXT */
export const FLOW_HTML =
  '<figure class="md-flow-figure" data-line="8" data-block-id="b-flow"><svg class="md-flow" viewBox="0 0 160 150" width="224" height="210">' +
  '<path class="md-flow-line" fill="none" stroke="currentColor" d="M60 40L60 52"/>' +
  '<g class="md-flow-box" data-box-id="n1"><rect fill="#fff" stroke="currentColor" x="2" y="2" width="118" height="34" rx="0"/><text x="61" y="16">칭량실의 온도를 </text><text x="61" y="28">잰다</text></g>' +
  '<g class="md-flow-box" data-box-id="n2"><path fill="#fff" stroke="currentColor" d="M61 52L120 72L61 92L2 72Z"/><text x="61" y="76">확인</text></g>' +
  '<g class="md-flow-box" data-box-id="n3"><rect fill="#fff" stroke="currentColor" x="2" y="110" width="118" height="22" rx="0"/><text x="61" y="124">확인</text></g>' +
  '<g class="md-flow-label"><rect fill="#fff" x="63" y="94" width="10" height="12"/><text x="64" y="103">예</text></g></svg></figure>';
export const FLOW_TEXT = "칭량실의 온도를 잰다\n확인\n확인\n예";
const EN_HTML = '<h2 data-line="0" data-block-id="b-head">6.2 Weighing</h2><p data-line="4" data-block-id="b-bbbb">Wipe the balance.</p>';

export const COMMENT = makeThread(1, { anchor: makeAnchor(4, 4, { block_id: "b-bbbb", block_line: 6 }), quote: "닦는다", messages: [makeMessage(10, "무엇으로?")] });
export const SUGGESTION = makeThread(2, { kind: "suggestion", quote: "0.5%", suggestion_text: "0.3%", messages: [makeMessage(20, "")] });

function makeMeta(lang: DocLang): SourceMeta {
  return { lang, version: 3, author_login: "qa.jung", author_name: "Minseo Jung", updated_at: "2026-12-22T12:00:00+09:00", updated_by: "qa.jung" };
}

export function makeRevision(langs: DocLang[] = ["ko"], state: RevisionDetail["state"] = "draft"): RevisionDetail {
  return {
    id: 5,
    document: { id: 9, doc_no: "SOP-QA-001", title: "칭량 SOP", kind: "SOP" },
    seq: 1,
    state,
    rev: "4",
    rule_set: { id: 1, version: 1 },
    frozen_at: null,
    published_at: null,
    approved_on: null,
    effective_on: null,
    sources: langs.map(makeMeta),
    actions: [],
    steps: [],
    addable_langs: [],
    review: { round: null, open_counts: {}, closed_no: null },
    imported: null,
    previous: null,
    next_rev: null,
    reimport: null,
  };
}

export function makeSource(version: number, extra: Partial<SourceView> = {}): SourceView {
  return { lang: "ko", source: "## 원료 칭량 {#b-head}\n", version, author_login: "qa.jung", author_name: "Minseo Jung", updated_at: "2026-12-22T12:00:00+09:00", can_write: false, ...extra };
}

export function makeOverview(extra: Partial<ReviewOverview> = {}): ReviewOverview {
  return { rounds: [makeRound({ actions: ["done"] })], actions: ["comment", "suggest"], open_counts: { ko: 2 }, is_mail_on: true, review_url: null, ...extra };
}

export function makeThreads(threads: ThreadView[], version = 3): ThreadsView {
  return { versions: { ko: version }, threads };
}

type Routes = Parameters<typeof stubApi>[0];

/** 읽기 다섯의 답 — 시험마다 바꿀 것만 준다 */
export function stubPage(routes: Routes = {}) {
  return stubApi({
    [REVISION]: () => json(200, makeRevision()),
    [OVERVIEW]: () => json(200, makeOverview()),
    [THREADS]: () => json(200, makeThreads([SUGGESTION, COMMENT])),
    [SOURCE]: () => json(200, makeSource(3)),
    [PREVIEW]: () => json(200, { html: HTML, checks: [], numbers: [], targets: [], guides: [], blocks: [] }),
    ...routes,
  });
}

/** 두 언어 판 — 영어에는 의견이 없다 */
export function stubTwoLangs(routes: Routes = {}) {
  return stubPage({
    [REVISION]: () => json(200, makeRevision(["en", "ko"])),
    "GET /api/revisions/5/sources/en": () => json(200, makeSource(1, { lang: "en" })),
    "GET /api/revisions/5/review/threads?lang=en": () => json(200, { versions: { en: 1 }, threads: [] }),
    [PREVIEW]: (init) => json(200, { html: String(init?.body).includes('"lang":"en"') ? EN_HTML : HTML, checks: [], numbers: [], targets: [], guides: [], blocks: [] }),
    ...routes,
  });
}

export function readBody(fetchMock: ReturnType<typeof stubApi>, key: string): unknown {
  const call = fetchMock.mock.calls.findLast(([input, init]) => `${init?.method ?? "GET"} ${String(input)}` === key);
  if (!call) throw new Error(`${key} was not called`);
  return JSON.parse(String(call[1]?.body));
}

function findText(text: string): { node: Text; index: number } {
  const walker = document.createTreeWalker(findTestId("review-doc"), NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    if (node instanceof Text && node.data.includes(text)) return { node, index: node.data.indexOf(text) };
  }
  throw new Error(`"${text}" is not in the preview`);
}

/** 미리보기에서 from부터 to의 끝까지 끌어 고른다 — 누름 · 고르기 · 뗌 */
export async function selectText(from: string, to: string = from): Promise<void> {
  const start = findText(from);
  const end = findText(to);
  await act(async () => {
    start.node.parentElement?.dispatchEvent(new Event("pointerdown", { bubbles: true }));
    document.getSelection()?.setBaseAndExtent(start.node, start.index, end.node, end.index + to.length);
    end.node.parentElement?.dispatchEvent(new Event("pointerup", { bubbles: true }));
  });
  await settle();
}

/** 누름 하나 — 브라우저의 차례 그대로(포인터 · 마우스 · 클릭), 다른 곳을 누르면 고르기가 풀리는 것까지. detail은 몇 번째 누름인지 */
export async function pressOn(target: Element, detail = 1): Promise<void> {
  const init = { bubbles: true, cancelable: true, detail };
  await act(async () => {
    target.dispatchEvent(new MouseEvent("pointerdown", init));
    const isAllowed = target.dispatchEvent(new MouseEvent("mousedown", init));
    const selection = document.getSelection();
    const picked = selection && selection.rangeCount > 0 ? selection.getRangeAt(0) : null;
    const isOnPicked = Array.from(target.childNodes).some((node) => node instanceof Text && picked?.intersectsNode(node));
    if (isAllowed && !isOnPicked) selection?.removeAllRanges(); // 골라 둔 글자 위를 누르면 풀리지 않는다 — 두 번 눌러도 낱말로 바뀌지 않는다(크롬)
    target.dispatchEvent(new MouseEvent("pointerup", init));
    target.dispatchEvent(new MouseEvent("mouseup", init));
    target.dispatchEvent(new MouseEvent("click", init));
  });
  await settle();
}

export async function pressKey(target: Element, key: string): Promise<void> {
  await act(async () => {
    target.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
  });
  await settle();
}

export async function returnToTab(): Promise<void> {
  await act(async () => {
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await settle();
}

/** jsdom에는 글 범위의 자리 재기가 없다 — 자리 계산은 reveal-model.test.ts가 본다 */
export function installRangeBoxes(): void {
  Range.prototype.getBoundingClientRect ??= () => document.createElement("span").getBoundingClientRect();
  Range.prototype.getClientRects ??= () => document.createElement("span").getClientRects();
}
