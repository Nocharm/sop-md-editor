// 로그인한 사람과 설정의 저장소 시험 — 몇 곳에서 불러도 한 번 묻고, 서버의 답이 이 브라우저의 것을 이기고(아직 고르지 않은 언어만 이 브라우저의 것), 바꾸면 바로 보이며 한 번에 하나씩 저장되고, 저장하지 못한 것은 다음에 바꿀 때 함께 간다.
import { act } from "react";
import { describe, expect, it, vi } from "vitest";

import { installDomHarness, json, listCalls, readTestId, renderUi, settle, stubApi } from "@/test-utils/dom-harness";

import { accentChoice } from "./accent";
import type { Me, PreferenceChange, Preferences } from "./api-me";
import { changePreferences, subscribeMe } from "./me-store";
import { langChoice } from "./screen-lang";
import { textSizeChoice } from "./text-size";
import { useMe } from "./use-me";

installDomHarness();

const DEFAULTS: Preferences = {
  lang: "en", accent: "indigo", text_size: "normal", has_line_numbers: true, is_cursor_followed: true,
  new_doc_kind: null, new_doc_lang: null, new_doc_dept: null, is_comment_mail_on: true, is_due_mail_on: true, is_tutorial_card_on: false, tutorial: null,
};
const ME: Me = { login_id: "dev.admin", name: "Dev Admin", korean_name: "", department: "", korean_dept: "", is_sysadmin: true, auth_mode: "dev", preferences: DEFAULTS };
const SAVE = "PATCH /api/me/preferences";

function Probe({ id }: { id: string }) {
  const { me, saveState, error } = useMe();
  const { accent, is_due_mail_on: isDueMailOn } = me?.preferences ?? {};
  return <p data-testid={id}>{error ? "error" : me ? `${me.login_id} ${accent} ${String(isDueMailOn)} ${saveState}` : "loading"}</p>;
}

/** 서버 흉내 — 받은 칸을 얹어 모두를 돌려준다 */
function serve(preferences: Partial<Preferences> = {}) {
  let kept: Preferences = { ...DEFAULTS, ...preferences };
  const bodies: PreferenceChange[] = [];
  const fetchMock = stubApi({
    "GET /api/me": () => json(200, { ...ME, preferences: kept }),
    [SAVE]: (init) => {
      const change = JSON.parse(String(init?.body)) as PreferenceChange;
      bodies.push(change);
      kept = { ...kept, ...change };
      return json(200, kept);
    },
  });
  return { bodies, fetchMock };
}

async function change(preferences: PreferenceChange): Promise<void> {
  await act(async () => changePreferences(preferences));
  await settle();
}

describe("the person who signed in", () => {
  it("is asked for once however many places read it, and a change shows in all of them", async () => {
    const { fetchMock, bodies } = serve();
    await renderUi(<><Probe id="a" /><Probe id="b" /></>);
    expect(listCalls(fetchMock)).toEqual(["GET /api/me"]);

    await change({ accent: "rose", is_due_mail_on: false });
    expect([readTestId("a"), readTestId("b")]).toEqual(["dev.admin rose false saved", "dev.admin rose false saved"]);
    expect(bodies).toEqual([{ accent: "rose", is_due_mail_on: false }]);
    expect(listCalls(fetchMock)).toEqual(["GET /api/me", SAVE]);
  });

  it("is asked for again by the next screen when the server did not answer", async () => {
    let isUp = false;
    const fetchMock = stubApi({ "GET /api/me": () => (isUp ? json(200, ME) : json(502, {})) });
    await renderUi(<Probe id="a" />);
    expect(readTestId("a")).toBe("error");
    isUp = true;
    await act(async () => void subscribeMe("dev.admin", () => {}));
    await settle();
    expect(readTestId("a")).toBe("dev.admin indigo true saved");
    expect(listCalls(fetchMock)).toHaveLength(2);
  });
});

describe("a page that stays open", () => {
  it("asks again in the background when another screen opens much later, and keeps what it had when that fails", async () => {
    let now = 5000;
    vi.spyOn(performance, "now").mockImplementation(() => now);
    let answer = () => json(200, ME);
    const fetchMock = stubApi({ "GET /api/me": () => answer() });
    await renderUi(<Probe id="a" />);
    const openScreen = async () => {
      await act(async () => void subscribeMe("dev.admin", () => {}));
      await settle();
    };
    now += 9 * 60_000;
    await openScreen();
    expect(listCalls(fetchMock)).toHaveLength(1);

    now += 2 * 60_000;
    answer = () => json(502, {});
    await openScreen();
    expect([listCalls(fetchMock).length, readTestId("a")]).toEqual([2, "dev.admin indigo true saved"]);

    answer = () => json(200, { ...ME, preferences: { ...DEFAULTS, accent: "green" } }); // 다른 PC에서 바꿨다
    await openScreen();
    expect([listCalls(fetchMock).length, readTestId("a"), accentChoice.read()]).toEqual([3, "dev.admin green true saved", "green"]);
  });
});

describe("the preferences", () => {
  it("of the server win over what this browser had", async () => {
    accentChoice.write("green");
    textSizeChoice.write("large");
    langChoice.write("ko");
    const { bodies } = serve({ lang: "en", accent: "amber", text_size: "small" });
    await renderUi(<Probe id="a" />);
    expect([langChoice.read(), accentChoice.read(), textSizeChoice.read()]).toEqual(["en", "amber", "small"]);
    expect(document.documentElement.dataset.accent).toBe("amber");
    expect(bodies).toEqual([]);
  });

  it("take over the language already chosen in this browser when the person never chose one", async () => {
    window.localStorage.setItem("smde.lang", "ko");
    const { bodies } = serve({ lang: null });
    await renderUi(<Probe id="a" />);
    expect(langChoice.read()).toBe("ko");
    expect(bodies).toEqual([{ lang: "ko" }]);
  });

  it("stay unchosen when this browser has no language either", async () => {
    const { bodies } = serve({ lang: null });
    await renderUi(<Probe id="a" />);
    expect([langChoice.read(), langChoice.readKept()]).toEqual(["en", null]);
    expect(bodies).toEqual([]);
  });

  it("are left to this browser by a server that does not know them yet", async () => {
    accentChoice.write("green");
    stubApi({ "GET /api/me": () => json(200, { ...ME, preferences: undefined }) });
    await renderUi(<Probe id="a" />);
    expect(accentChoice.read()).toBe("green");
  });

  it("change on the screen and in this browser before the server has answered, one request at a time", async () => {
    const answers: ((response: Response) => void)[] = [];
    const bodies: unknown[] = [];
    stubApi({
      "GET /api/me": () => json(200, ME),
      [SAVE]: (init) => {
        bodies.push(JSON.parse(String(init?.body)));
        return new Promise<Response>((resolve) => answers.push(resolve));
      },
    });
    await renderUi(<Probe id="a" />);
    await change({ accent: "rose" });
    expect(readTestId("a")).toBe("dev.admin rose true saving");
    expect(accentChoice.read()).toBe("rose");

    await change({ is_due_mail_on: false });
    await change({ accent: "slate" });
    expect(bodies).toEqual([{ accent: "rose" }]); // 답을 기다리는 동안은 모아 둔다
    await act(async () => answers[0](json(200, { ...DEFAULTS, accent: "rose" })));
    await settle();
    expect(readTestId("a")).toBe("dev.admin slate false saving"); // 앞 요청의 답이 그사이 바꾼 것을 덮지 않는다
    expect(accentChoice.read()).toBe("slate");
    expect(bodies).toEqual([{ accent: "rose" }, { is_due_mail_on: false, accent: "slate" }]);
    await act(async () => answers[1](json(200, { ...DEFAULTS, accent: "slate", is_due_mail_on: false })));
    await settle();
    expect(readTestId("a")).toBe("dev.admin slate false saved");
  });

  it("that could not be saved stay, and go with the next change", async () => {
    let isUp = false;
    const bodies: unknown[] = [];
    stubApi({
      "GET /api/me": () => json(200, ME),
      [SAVE]: (init) => {
        const body = JSON.parse(String(init?.body)) as PreferenceChange;
        bodies.push(body);
        return isUp ? json(200, { ...DEFAULTS, ...body }) : json(503, {});
      },
    });
    await renderUi(<Probe id="a" />);
    await change({ accent: "rose" });
    expect(readTestId("a")).toBe("dev.admin rose true failed");
    isUp = true;
    await change({ is_due_mail_on: false });
    expect(readTestId("a")).toBe("dev.admin rose false saved");
    expect(bodies).toEqual([{ accent: "rose" }, { accent: "rose", is_due_mail_on: false }]);
  });

  it("that the server refuses go back to what it has, and are not sent again", async () => {
    const bodies: unknown[] = [];
    stubApi({
      "GET /api/me": () => json(200, ME),
      [SAVE]: (init) => {
        const body = JSON.parse(String(init?.body)) as PreferenceChange;
        bodies.push(body);
        return "new_doc_dept" in body ? json(422, { detail: { code: "unknown_department", dept_code: "GONE" } }) : json(200, { ...DEFAULTS, ...body });
      },
    });
    await renderUi(<Probe id="a" />);
    await change({ accent: "rose", new_doc_dept: "GONE" });
    expect(readTestId("a")).toBe("dev.admin indigo true failed");
    expect(accentChoice.read()).toBe("indigo");
    await change({ accent: "green" });
    expect(readTestId("a")).toBe("dev.admin green true saved");
    expect(bodies).toEqual([{ accent: "rose", new_doc_dept: "GONE" }, { accent: "green" }]);
  });

  it("changed before the server said who this is are not undone by its late answer", async () => {
    const answer = Promise.withResolvers<Response>();
    stubApi({ "GET /api/me": () => answer.promise, [SAVE]: (init) => json(200, { ...DEFAULTS, ...(JSON.parse(String(init?.body)) as PreferenceChange) }) });
    await renderUi(<Probe id="a" />);
    await change({ accent: "rose" }); // 저장까지 끝났다
    await act(async () => answer.resolve(json(200, ME))); // 그 전에 떠난 물음의 답 — 아직 남보라다
    await settle();
    expect(readTestId("a")).toBe("dev.admin rose true saved");
    expect(accentChoice.read()).toBe("rose");
  });

  it("that another tab changed are not put back by this one, which has been open for long", async () => {
    stubApi({ "GET /api/me": () => json(200, ME), [SAVE]: () => new Promise<Response>(() => {}) });
    await renderUi(<Probe id="a" />);
    window.localStorage.setItem("smde.accent", "rose"); // 다른 탭의 설정 화면이 썼다
    window.dispatchEvent(new StorageEvent("storage", { key: "smde.accent" }));
    await change({ text_size: "large" });
    expect([accentChoice.read(), textSizeChoice.read()]).toEqual(["rose", "large"]);
  });

  it("of one person are not shown to the next, nor sent as theirs", async () => {
    const waiting = Promise.withResolvers<Response>();
    const bodies: unknown[] = [];
    stubApi({
      "GET /api/me": () => json(200, ME),
      [SAVE]: (init) => {
        bodies.push(JSON.parse(String(init?.body)));
        return waiting.promise;
      },
    });
    await renderUi(<Probe id="a" />);
    await change({ accent: "rose" });
    await change({ accent: "green" }); // 앞 요청의 답 뒤에 보낼 것
    const seen = vi.fn();
    await act(async () => void subscribeMe("qa.lead", seen)); // 같은 탭에 다른 사람이 들어왔다
    await act(async () => waiting.resolve(json(200, { ...DEFAULTS, accent: "rose" })));
    await settle();
    expect(bodies).toEqual([{ accent: "rose" }]);
  });
});
