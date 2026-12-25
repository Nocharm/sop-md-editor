// 튜토리얼의 시작 · 진행 · 그만두기 — 첫 화면의 카드와 물음표 메뉴가 연습 문서를 만들어 그리로 가고, 카드가 할 일이 되면 넘어가고, 어디까지 했는지가 설정에 남는다. 화면은 testid만 흉내 낸다(진짜 편집기로는 스모크 31이 돈다).
import { act } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Me, Preferences, TutorialPlace } from "@/lib/api-me";
import { listScenes } from "@/lib/tutorial-scenes";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, readTestId, renderUi, stubApi } from "@/test-utils/dom-harness";

import { HelpMenu } from "./help-menu";
import { StartCards } from "./start-cards";
import { TutorialLayer } from "./tutorial-layer";

const navigation = vi.hoisted(() => ({ pathname: "/", push: vi.fn() }));
vi.mock("next/navigation", () => ({ usePathname: () => navigation.pathname, useRouter: () => ({ push: navigation.push }) }));

installDomHarness();

const PREFERENCES: Preferences = {
  lang: "en", accent: "indigo", text_size: "normal", has_line_numbers: true, is_cursor_followed: true, new_doc_kind: null, new_doc_lang: null, new_doc_dept: null,
  is_comment_mail_on: true, is_due_mail_on: true, is_tutorial_card_on: true, tutorial: null,
};
const PLACE: TutorialPlace = { role: "author", lang: "en", document_id: 3, revision_id: 5, scene: 1, is_paused: false };
const EDITOR_PATH = "/documents/3/revisions/5";
const TICKS_MS = 400;

let kept: Preferences;

function stub(changes: Partial<Preferences>, routes: Parameters<typeof stubApi>[0] = {}) {
  kept = { ...PREFERENCES, ...changes };
  const me: Me = { login_id: "dev.admin", name: "Admin", korean_name: "", department: "", korean_dept: "", is_sysadmin: false, auth_mode: "dev", preferences: kept };
  return stubApi({
    "GET /api/me": () => json(200, { ...me, preferences: kept }),
    "PATCH /api/me/preferences": (init) => {
      kept = { ...kept, ...(JSON.parse(String(init?.body)) as Partial<Preferences>) };
      return json(200, kept);
    },
    "POST /api/practice": () => json(201, { document_id: 3, revision_id: 5 }),
    ...routes,
  });
}

async function wait() {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, TICKS_MS));
  });
}

/** 연습 문서의 편집 화면에서 튜토리얼이 보는 것만 */
function showEditor() {
  const screen = document.createElement("div");
  screen.innerHTML = '<button data-testid="lang-tab-en" aria-current="page"></button><button data-testid="check-pill"></button><button data-testid="editor-side-threads" aria-pressed="false"></button>';
  document.body.append(screen);
  return screen;
}

beforeEach(() => {
  Element.prototype.scrollIntoView = () => undefined; // jsdom에는 굴림도 글의 크기도 없다
  Range.prototype.getClientRects = () => [] as unknown as DOMRectList;
  navigation.pathname = "/";
  navigation.push.mockReset();
});

describe("StartCards", () => {
  it("starts a new practice document, goes there and does not come back", async () => {
    stub({});
    await renderUi(<StartCards />);
    expect(readTestId("tutorial-start")).toContain(`${listScenes("author").length} scenes`);
    await clickTestId("tutorial-start-author");
    expect(navigation.push).toHaveBeenCalledWith(`${EDITOR_PATH}?lang=en`);
    expect(kept).toMatchObject({ is_tutorial_card_on: false, tutorial: PLACE });
    expect(hasTestId("tutorial-start")).toBe(false);
  });

  it("closes for good without starting", async () => {
    stub({});
    await renderUi(<StartCards />);
    await clickTestId("tutorial-start-close");
    expect([hasTestId("tutorial-start"), kept.is_tutorial_card_on, kept.tutorial]).toEqual([false, false, null]);
  });

  it("says why it could not start, and stays", async () => {
    stub({}, { "POST /api/practice": () => json(500, { detail: "boom" }) });
    await renderUi(<StartCards />);
    await clickTestId("tutorial-start-author");
    expect(readTestId("tutorial-start-error")).toContain("Tutorial not started");
    expect([hasTestId("tutorial-start-author"), navigation.push.mock.calls.length]).toEqual([true, 0]);
  });
});

describe("HelpMenu", () => {
  const renderMenu = async () => {
    const onClose = vi.fn();
    await renderUi(<HelpMenu manualHref="/manual#write" isManualPath={false} isNewTab onClose={onClose} />);
    return onClose;
  };

  it("continues at the scene where the person stopped, and can start over", async () => {
    const fetchMock = stub({ tutorial: { ...PLACE, scene: 8, is_paused: true } });
    const onClose = await renderMenu();
    expect(readTestId("rail-tutorial-author")).toContain(`Continue 8 / ${listScenes("author").length}`);
    await clickTestId("rail-tutorial-author");
    expect(navigation.push).toHaveBeenLastCalledWith(`${EDITOR_PATH}?lang=ko`); // 장면 8은 다른 언어의 원문에서 시작한다
    expect([kept.tutorial?.is_paused, onClose.mock.calls.length]).toEqual([false, 1]);
    expect(fetchMock.mock.calls.filter(([url]) => url === "/api/practice")).toEqual([]);

    await clickTestId("rail-tutorial-restart-author");
    expect(kept.tutorial).toEqual(PLACE);
  });

  it("warns that the other practice clears the progress, and starts it on the review screen", async () => {
    stub({ tutorial: { ...PLACE, scene: 8 } });
    await renderMenu();
    expect(findTestId("rail-tutorial-reviewer").title).toBe("Starting this clears the progress of: Author practice");
    await clickTestId("rail-tutorial-reviewer");
    expect(navigation.push).toHaveBeenLastCalledWith(`${EDITOR_PATH}/review?lang=en`);
    expect(kept.tutorial).toEqual({ ...PLACE, role: "reviewer" });
  });

  it("opens the manual of the screen beside the work", async () => {
    stub({});
    await renderMenu();
    const link = findTestId("rail-manual");
    expect([link.getAttribute("href"), link.getAttribute("target")]).toEqual(["/manual#write", "_blank"]);
  });
});

describe("TutorialLayer", () => {
  it("shows nothing away from the practice document, or after the person stopped", async () => {
    stub({ tutorial: PLACE });
    await renderUi(<TutorialLayer />);
    await wait();
    expect(hasTestId("tutorial-card")).toBe(false);
  });

  it("waits for the screen, goes step by step, and keeps the scene", async () => {
    navigation.pathname = EDITOR_PATH;
    const checks = listScenes("author").findIndex(({ id }) => id === "threads") + 1;
    stub({ tutorial: { ...PLACE, scene: checks } });
    await renderUi(<TutorialLayer />);
    await wait();
    expect(hasTestId("tutorial-card")).toBe(false); // 화면을 읽는 중 — 다른 화면이라고 하지 않는다

    const screen = showEditor();
    const { EditorView } = await import("@codemirror/view");
    const source = document.createElement("div");
    source.dataset.testid = "editor-source";
    screen.append(source);
    const view = new EditorView({ doc: "# Purpose {#b-pur1}\n", parent: source });
    await wait();
    expect(findTestId("tutorial-card").dataset.step).toBe("threads-open");

    findTestId("editor-side-threads").setAttribute("aria-pressed", "true");
    await wait();
    expect(findTestId("tutorial-card").dataset.step).toBe("threads-accept");

    await clickTestId("tutorial-skip");
    await wait();
    expect([findTestId("tutorial-card").dataset.step, kept.tutorial?.scene]).toEqual(["confirm-confirm", checks + 1]);

    await clickTestId("tutorial-quit");
    await wait();
    expect([hasTestId("tutorial-card"), kept.tutorial?.is_paused]).toEqual([false, true]);
    view.destroy();
  });

  it("puts the cursor in place together with the card, so that a quick press lands where the card says", async () => {
    navigation.pathname = EDITOR_PATH;
    stub({ tutorial: { ...PLACE, scene: listScenes("author").findIndex(({ id }) => id === "write") + 1 } });
    const screen = showEditor();
    const { EditorView } = await import("@codemirror/view");
    const source = document.createElement("div");
    source.dataset.testid = "editor-source";
    screen.append(source);
    const doc = "# Requirements {#b-gen1}\n\n## Preparation {#b-rdy1}\n\nClean the pan. {#b-rdy3}\n";
    const view = new EditorView({ doc, parent: source });
    await renderUi(<TutorialLayer />);
    await wait();
    await act(async () => {
      findTestId("tutorial-skip").click();
    });
    expect([findTestId("tutorial-card").dataset.step, view.state.selection.main.head]).toEqual(["number-insert", doc.indexOf(" {#b-rdy3}")]);
    view.destroy();
  });

  it("leads back when the person went to another screen of the document", async () => {
    navigation.pathname = `${EDITOR_PATH}/pairs`;
    stub({ tutorial: PLACE });
    await renderUi(<TutorialLayer />);
    await wait();
    expect(readTestId("tutorial-do")).toBe("Practice continues on another screen");
    await clickTestId("tutorial-back");
    expect(navigation.push).toHaveBeenCalledWith(`${EDITOR_PATH}?lang=en`);
  });
});
