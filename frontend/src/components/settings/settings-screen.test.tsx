// 설정 화면 시험 — 고르면 바로 바뀌고 저장됨(그림까지), 서버의 설정이 오기 전에는 고르지 못함, 저장하지 못하면 한 줄, 새 문서에 먼저 골라 둘 것, 내 정보와 로그아웃(남긴 글이 있으면 묻기), 윈도우 앱은 설치 파일이 있을 때만.
import { act } from "react";
import { describe, expect, it, vi } from "vitest";

import type { Me, PreferenceChange, Preferences } from "@/lib/api-me";
import { MESSAGES } from "@/lib/i18n-messages";
import { SignOutContext, type SignOut } from "@/lib/sign-out";
import { changeSelect, clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";

import { SettingsScreen } from "./settings-screen";

installDomHarness();

const DEFAULTS: Preferences = {
  lang: null, accent: "indigo", text_size: "normal", has_line_numbers: true, is_cursor_followed: true,
  new_doc_kind: null, new_doc_lang: null, new_doc_dept: null, is_comment_mail_on: true, is_due_mail_on: true, is_tutorial_card_on: false, tutorial: null,
};
const ME: Me = {
  login_id: "qa.member", name: "QA Member", korean_name: "품질담당", department: "QA Team 1", korean_dept: "품질보증1팀", is_sysadmin: false, auth_mode: "dev", preferences: DEFAULTS,
};
const SAVE = "PATCH /api/me/preferences";
const LISTS = {
  "GET /api/doc-kinds": () => json(200, [{ kind: "SOP", version: 1 }, { kind: "WI", version: 1 }]),
  "GET /api/directory/departments": () => json(200, [{ dept_code: "PR1", name: "Production Team 1", name_ko: "생산1팀" }, { dept_code: "QA1", name: "QA Team 1", name_ko: "품질보증1팀" }]),
  "GET /desktop/latest.yml": () => new Response("<html>not found</html>", { status: 404 }),
};

/** 바꾼 칸을 얹어 돌려주는 서버 — 받은 본문을 차례로 */
async function openSettings({ me = {}, routes = {}, signOut = null }: { me?: Partial<Me>; routes?: Parameters<typeof stubApi>[0]; signOut?: SignOut | null } = {}) {
  let kept = me.preferences ?? DEFAULTS;
  const bodies: PreferenceChange[] = [];
  const fetchMock = stubApi({
    ...LISTS,
    "GET /api/me": () => json(200, { ...ME, ...me, preferences: kept }),
    [SAVE]: (init) => {
      bodies.push(JSON.parse(String(init?.body)) as PreferenceChange);
      kept = { ...kept, ...bodies.at(-1) };
      return json(200, kept);
    },
    ...routes,
  });
  await renderUi(<SignOutContext.Provider value={signOut}><SettingsScreen /></SignOutContext.Provider>);
  return { bodies, fetchMock };
}

const isPressed = (id: string) => findTestId(id).getAttribute("aria-pressed") === "true";
const isOn = (id: string) => findTestId(id).getAttribute("aria-checked") === "true";

/** 칩은 빨리 끝난 저장을 알리지 않는다 — 그만큼 기다린 뒤의 모습 */
async function waitForChip() {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 280));
  });
}

describe("SettingsScreen", () => {
  it("shows what is chosen, saves each change by itself, and draws it in the picture", async () => {
    const { bodies } = await openSettings();
    expect(["settings-lang-en", "settings-accent-indigo", "settings-size-normal", "settings-kind-SOP", "settings-doc-lang-en"].filter((id) => !isPressed(id))).toEqual([]);
    expect(["settings-line-numbers", "settings-cursor-follow", "settings-mail-comments", "settings-mail-due"].filter((id) => !isOn(id))).toEqual([]);
    expect(readTestId("settings-look")).toContain("54");

    await clickTestId("settings-lang-ko");
    expect(readTestId("settings-look")).toContain(MESSAGES.ko["settings.look.first"]);
    expect(isPressed("settings-look-ko")).toBe(true);
    await clickTestId("settings-accent-rose");
    await clickTestId("settings-size-large");
    expect([document.documentElement.dataset.accent, document.documentElement.dataset.textSize]).toEqual(["rose", "large"]);
    await clickTestId("settings-line-numbers");
    expect(readTestId("settings-look")).not.toContain("54");
    await clickTestId("settings-cursor-follow");
    await clickTestId("settings-mail-comments");
    await clickTestId("settings-mail-due");
    expect(bodies).toEqual([
      { lang: "ko" }, { accent: "rose" }, { text_size: "large" }, { has_line_numbers: false }, { is_cursor_followed: false }, { is_comment_mail_on: false }, { is_due_mail_on: false },
    ]);
    expect(["settings-line-numbers", "settings-cursor-follow", "settings-mail-comments", "settings-mail-due"].filter(isOn)).toEqual([]);
    expect(readTestId("settings-save")).toBe(MESSAGES.ko["settings.save.saved"]);
  });

  it("offers no control of the picture, and no way to turn review requests off", async () => {
    await openSettings();
    expect(findTestId("settings-look").querySelector("[inert]")).not.toBeNull();
    const names = [...document.querySelectorAll('[role="switch"]')].map((each) => each.getAttribute("aria-label"));
    expect(names).toEqual(["settings.line-numbers", "settings.cursor-follow", "settings.mail.comments", "settings.mail.due"].map((key) => MESSAGES.en[key]));
    expect(document.body.textContent).toContain(MESSAGES.en["settings.mail.always"]);
  });

  it("gives nothing to choose from what only the server knows until it has answered", async () => {
    const answer = Promise.withResolvers<Response>();
    await openSettings({ routes: { "GET /api/me": () => answer.promise } });
    const served = ["settings-kind-SOP", "settings-doc-lang-en", "settings-dept", "settings-mail-comments", "settings-mail-due"];
    expect(served.filter(hasTestId)).toEqual([]);
    expect(hasTestId("settings-lang-en")).toBe(true);
    await act(async () => answer.resolve(json(200, ME)));
    await settle();
    expect(served.filter((id) => !hasTestId(id))).toEqual([]);
  });

  it("says in one line that a change was not saved, and that it is saved again", async () => {
    let isUp = false;
    await openSettings({ routes: { [SAVE]: (init) => (isUp ? json(200, { ...DEFAULTS, ...(JSON.parse(String(init?.body)) as PreferenceChange) }) : json(503, {})) } });
    await clickTestId("settings-accent-rose");
    await waitForChip();
    expect(findTestId("settings-save").dataset.state).toBe("failed");
    expect(readTestId("settings-save-reason")).toBe(MESSAGES.en["settings.save.again"]);
    expect(isPressed("settings-accent-rose")).toBe(true); // 화면에는 이미 바뀌었다
    isUp = true;
    await clickTestId("settings-mail-due");
    await waitForChip();
    expect(findTestId("settings-save").dataset.state).toBe("saved");
    expect(hasTestId("settings-save-reason")).toBe(false);
  });

  it("says that it is saving when that takes a while", async () => {
    await openSettings({ routes: { [SAVE]: () => new Promise<Response>(() => {}) } });
    await clickTestId("settings-size-small");
    expect(findTestId("settings-save").dataset.state).toBe("saved"); // 잠깐이면 알리지 않는다
    await waitForChip();
    expect(readTestId("settings-save")).toBe(MESSAGES.en["settings.save.saving"]);
  });

  it("says why the server did not tell who this is", async () => {
    await openSettings({ routes: { "GET /api/me": () => json(502, {}) } });
    expect(readTestId("settings-error")).toBe(MESSAGES.en["status.502"]);
  });
});

describe("what a new document starts with", () => {
  it("is my department unless another is picked, and mine again when it is picked back", async () => {
    window.localStorage.setItem("smde.lang", "ko");
    const { bodies } = await openSettings({ me: { preferences: { ...DEFAULTS, lang: "ko" } } });
    const select = findTestId<HTMLSelectElement>("settings-dept");
    expect([...select.options].map((option) => [option.value, option.textContent, option.dataset.hint])).toEqual([["", "품질보증1팀", "내 부서"], ["PR1", "생산1팀", undefined]]);
    await changeSelect("settings-dept", "PR1");
    expect(select.value).toBe("PR1");
    await changeSelect("settings-dept", "");
    expect(select.value).toBe("");
    await clickTestId("settings-kind-WI");
    await clickTestId("settings-doc-lang-en");
    expect(bodies).toEqual([{ new_doc_dept: "PR1" }, { new_doc_dept: null }, { new_doc_kind: "WI" }, { new_doc_lang: "en" }]);
  });

  it("falls back to the usual when what was picked is gone", async () => {
    await openSettings({ me: { department: "", korean_dept: "", preferences: { ...DEFAULTS, new_doc_kind: "OLD", new_doc_dept: "GONE" } } });
    expect(isPressed("settings-kind-SOP")).toBe(true);
    const select = findTestId<HTMLSelectElement>("settings-dept");
    expect([select.value, select.selectedOptions[0].textContent]).toEqual(["", MESSAGES.en["new-doc.dept.none"]]);
  });
});

describe("about me", () => {
  it("shows the person in the screen language, the administrator mark only for one", async () => {
    await openSettings({ me: { is_sysadmin: true } });
    expect(["settings-name", "settings-login-id", "settings-my-dept", "settings-admin"].map(readTestId)).toEqual(["QA Member", "qa.member", "QA Team 1", "Administrator"]);
    await clickTestId("settings-lang-ko");
    expect(["settings-name", "settings-my-dept"].map(readTestId)).toEqual(["품질담당", "품질보증1팀"]);
  });

  it("has the dev user picker in dev mode and no sign-out", async () => {
    await openSettings();
    expect([hasTestId("settings-dev-user"), hasTestId("settings-sign-out"), hasTestId("settings-admin")]).toEqual([true, false, false]);
  });

  it("signs out at once behind Keycloak, but asks first when this tab holds text that was not saved", async () => {
    const signOut = vi.fn(async () => {});
    await openSettings({ me: { auth_mode: "keycloak" }, signOut });
    expect(hasTestId("settings-dev-user")).toBe(false);
    await clickTestId("settings-sign-out");
    expect(signOut).toHaveBeenCalledTimes(1);

    const { keepText, buildKeptTextKey } = await import("@/lib/kept-text");
    await act(async () => void keepText(buildKeptTextKey("dev.admin", 7, "ko"), "저장하지 못한 글"));
    await clickTestId("settings-sign-out");
    expect(readTestId("settings-sign-out-ask")).toContain(MESSAGES.en["settings.sign-out.ask"]);
    await clickTestId("settings-sign-out-cancel");
    expect(hasTestId("settings-sign-out-ask")).toBe(false);
    expect(signOut).toHaveBeenCalledTimes(1);
    await clickTestId("settings-sign-out");
    await clickTestId("settings-sign-out-confirm");
    expect(signOut).toHaveBeenCalledTimes(2);
  });
});

describe("the Windows app", () => {
  const FEED = "version: 0.2.0\nfiles:\n  - url: sop-md-editor-setup-0.2.0.exe\n    sha512: abc==\n    size: 125829120\npath: sop-md-editor-setup-0.2.0.exe\nsha512: abc==\nreleaseDate: '2026-12-22T00:00:00.000Z'\n";

  it("is offered when the server has the installer", async () => {
    const { fetchMock } = await openSettings({ routes: { "GET /desktop/latest.yml": () => new Response(FEED) } });
    expect(findTestId("settings-app-download").getAttribute("href")).toBe("/desktop/sop-md-editor-setup-0.2.0.exe");
    expect(new Headers(fetchMock.mock.calls.find(([input]) => String(input).startsWith("/desktop/"))?.[1]?.headers).has("X-Dev-User")).toBe(false);
  });

  it("is not mentioned without one", async () => {
    await openSettings();
    expect(hasTestId("settings-app")).toBe(false);
  });

  it("does not even look for it inside that very app", async () => {
    const store = { get: async () => null, set: async () => {}, remove: async () => null, getAllKeys: async () => [] };
    vi.stubGlobal("smdeDesktop", { version: 1, authStore: store });
    const { fetchMock } = await openSettings({ routes: { "GET /desktop/latest.yml": () => new Response(FEED) } });
    expect(hasTestId("settings-app")).toBe(false);
    expect(listCalls(fetchMock).filter((call) => call.includes("/desktop/"))).toEqual([]);
  });
});
