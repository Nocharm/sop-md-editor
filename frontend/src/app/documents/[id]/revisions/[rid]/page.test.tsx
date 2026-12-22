// 판 편집 화면 시험 — 언어를 더하면 판을 다시 읽은 뒤에 새 언어로 옮기고(낡은 판에는 새 원문이 없다), 언어 탭 · 짝 보기를 주소로, ?line · ?top을 편집기에 넘긴다.
import { EditorView } from "@codemirror/view";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { DocLang, RevisionDetail, SourceMeta, SourceView } from "@/lib/api-documents";
import { clickTestId, hasTestId, installDomHarness, json, listCalls, renderUi, stubApi } from "@/test-utils/dom-harness";

import RevisionEditorPage from "./page";

const navigation = vi.hoisted(() => ({ query: "lang=ko", push: vi.fn<(href: string) => void>() }));
vi.mock("next/navigation", () => ({
  useParams: () => ({ id: "9", rid: "7" }),
  useSearchParams: () => new URLSearchParams(navigation.query),
  useRouter: () => ({ push: navigation.push }),
}));

installDomHarness();

const REVISION = "GET /api/revisions/7";
const SOURCE_KO = "GET /api/revisions/7/sources/ko";
const PREVIEW = "POST /api/revisions/7/preview";
const ADD_SOURCE = "POST /api/revisions/7/sources";
const SOURCE: SourceView = {
  lang: "ko",
  source: "a\nb\nc\nd\n",
  version: 1,
  author_login: "writer.one",
  author_name: "Writer One",
  updated_at: "2026-12-21T12:00:00+09:00",
  can_write: true,
};

function makeMeta(lang: DocLang): SourceMeta {
  return { lang, version: 1, author_login: "writer.one", author_name: "Writer One", updated_at: "2026-12-21T12:00:00+09:00", updated_by: "writer.one" };
}

function makeRevision(langs: DocLang[], addable: DocLang[]): RevisionDetail {
  return {
    id: 7,
    document: { id: 9, doc_no: "SOP-QA-001", title: "Weighing", kind: "SOP" },
    seq: 1,
    state: "draft",
    rev: "1",
    rule_set: { id: 1, version: 1 },
    frozen_at: null,
    published_at: null,
    approved_on: null,
    effective_on: null,
    sources: langs.map(makeMeta),
    actions: [],
    addable_langs: addable,
    review: { round: null, open_counts: {} },
  };
}

function stubPage(routes: Parameters<typeof stubApi>[0]) {
  return stubApi({ [SOURCE_KO]: () => json(200, SOURCE), [PREVIEW]: () => json(200, { html: "", checks: [], blocks: [] }), ...routes });
}

beforeEach(() => {
  navigation.query = "lang=ko";
  navigation.push.mockReset(); // vi.restoreAllMocks는 vi.fn의 기록을 비우지 않는다
  // jsdom에는 글 범위의 자리 재기가 없다 — CodeMirror가 커서 줄로 굴릴 때(scrollIntoView) 다음 틀에서 잰다
  Range.prototype.getClientRects ??= () => document.createElement("span").getClientRects();
  Range.prototype.getBoundingClientRect ??= () => document.createElement("span").getBoundingClientRect();
});

describe("RevisionEditorPage — languages", () => {
  it("reads the revision again before it opens the added language", async () => {
    let revisionReads = 0;
    let readsWhenMoved = 0;
    navigation.push.mockImplementation(() => {
      readsWhenMoved = revisionReads;
    });
    const fetchMock = stubPage({
      [REVISION]: () => {
        revisionReads += 1;
        return json(200, revisionReads === 1 ? makeRevision(["ko"], ["en"]) : makeRevision(["ko", "en"], []));
      },
      [ADD_SOURCE]: () => json(201, makeMeta("en")),
      "GET /api/revisions/7/pair-line?from=ko&to=en&line=0": () => json(200, { line: 0, found: true }),
    });
    await renderUi(<RevisionEditorPage />);

    await clickTestId("lang-add-en");

    expect(listCalls(fetchMock).filter((key) => key !== PREVIEW)).toEqual([REVISION, SOURCE_KO, ADD_SOURCE, "GET /api/revisions/7/pair-line?from=ko&to=en&line=0", REVISION]);
    expect(navigation.push).toHaveBeenCalledWith("/documents/9/revisions/7?lang=en&line=0&top=0");
    expect(readsWhenMoved).toBe(2); // 옮길 때는 이미 새 원문이 든 판이다 — 아니면 첫 원문(ko)으로 떨어진다
    expect(hasTestId("lang-tab-en")).toBe(true);
    expect(hasTestId("lang-add-en")).toBe(false);
  });

  it("opens the other language at the partner line and the height of the cursor line", async () => {
    stubPage({
      [REVISION]: () => json(200, makeRevision(["ko", "en"], [])),
      "GET /api/revisions/7/pair-line?from=ko&to=en&line=0": () => json(200, { line: 3, found: false }),
    });
    await renderUi(<RevisionEditorPage />);

    await clickTestId("lang-tab-en");

    expect(navigation.push).toHaveBeenCalledWith("/documents/9/revisions/7?lang=en&line=3&top=0");
  });

  it("opens the side-by-side view of the revision", async () => {
    stubPage({ [REVISION]: () => json(200, makeRevision(["ko", "en"], [])) });
    await renderUi(<RevisionEditorPage />);

    await clickTestId("lang-tab-pairs");

    expect(navigation.push).toHaveBeenCalledWith("/documents/9/revisions/7/pairs");
  });

  it("opens the line of the address at the height it gives", async () => {
    navigation.query = "lang=ko&line=2&top=120";
    stubPage({ [REVISION]: () => json(200, makeRevision(["ko"], [])) });
    const scrollIntoView = vi.spyOn(EditorView, "scrollIntoView");

    await renderUi(<RevisionEditorPage />);

    expect(scrollIntoView).toHaveBeenCalledWith(4, { y: "start", yMargin: 120 });
  });

  it("puts the line in the middle when the height in the address is not a whole number of pixels", async () => {
    navigation.query = "lang=ko&line=2&top=1e3";
    stubPage({ [REVISION]: () => json(200, makeRevision(["ko"], [])) });
    const scrollIntoView = vi.spyOn(EditorView, "scrollIntoView");

    await renderUi(<RevisionEditorPage />);

    expect(scrollIntoView).toHaveBeenCalledWith(4, { y: "center" });
  });
});
