// 왼쪽 막대 시험 — 관리 고리는 관리자만, "나" 메뉴(열기 · Escape로 닫고 연 단추로 포커스), dev 사용자 고르기는 dev 모드만(정말 떠날 때 바뀐다), 화면 언어, 이름, 지금 화면 표시.
import { act } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { readDevUser } from "@/lib/dev-auth";
import type { Me } from "@/lib/use-me";
import { clickTestId, findTestId, hasTestId, installDomHarness, json, readTestId, renderUi, stubApi } from "@/test-utils/dom-harness";

import { Rail } from "./rail";

const navigation = vi.hoisted(() => ({ pathname: "/" }));
vi.mock("next/navigation", () => ({ usePathname: () => navigation.pathname }));

installDomHarness();

const MEMBER: Me = { login_id: "qa.member", name: "QA Member", korean_name: "품질담당", department: "QA", korean_dept: "품질", is_sysadmin: false, auth_mode: "dev" };

async function mountRail(me: Me) {
  stubApi({ "GET /api/me": () => json(200, me) });
  await renderUi(<Rail />);
}

async function pressEscape() {
  await act(async () => {
    document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  });
}

beforeEach(() => {
  navigation.pathname = "/";
});

describe("Rail", () => {
  it("offers the six accent swatches, the chosen one pressed", async () => {
    await mountRail(MEMBER);
    await clickTestId("rail-me");
    for (const id of ["indigo", "green", "amber", "rose", "slate", "mono"]) {
      const swatch = findTestId(`rail-accent-${id}`);
      expect(swatch.getAttribute("aria-label")).toBeTruthy();
      expect(swatch.getAttribute("aria-pressed")).toBe(id === "indigo" ? "true" : "false");
    }
  });

  it("switches the accent on <html> when a swatch is pressed", async () => {
    await mountRail(MEMBER);
    await clickTestId("rail-me");
    await clickTestId("rail-accent-amber");
    expect(document.documentElement.dataset.accent).toBe("amber");
    expect(findTestId("rail-accent-amber").getAttribute("aria-pressed")).toBe("true");
    expect(findTestId("rail-accent-indigo").getAttribute("aria-pressed")).toBe("false");
    expect(window.localStorage.getItem("smde.accent")).toBe("amber");
  });


  it("shows the admin link only to an administrator", async () => {
    await mountRail(MEMBER);
    expect(hasTestId("rail-documents")).toBe(true);
    expect(hasTestId("rail-admin")).toBe(false);
  });

  it("shows the admin link to an administrator", async () => {
    await mountRail({ ...MEMBER, login_id: "dev.admin", is_sysadmin: true });
    expect(hasTestId("rail-admin")).toBe(true);
  });

  it("opens the me menu and closes it with Escape, focus back on the button", async () => {
    await mountRail(MEMBER);
    expect(hasTestId("rail-me-menu")).toBe(false);
    await clickTestId("rail-me");
    expect(hasTestId("rail-me-menu")).toBe(true);
    expect(findTestId("rail-me").getAttribute("aria-expanded")).toBe("true");
    findTestId("rail-lang").focus();
    await pressEscape();
    expect(hasTestId("rail-me-menu")).toBe(false);
    expect(document.activeElement).toBe(findTestId("rail-me"));
  });

  it("closes the me menu on an Escape from elsewhere and leaves the focus there", async () => {
    await mountRail(MEMBER);
    await clickTestId("rail-me");
    const field = document.createElement("input");
    document.body.append(field);
    field.focus();
    await pressEscape();
    expect(hasTestId("rail-me-menu")).toBe(false);
    expect(document.activeElement).toBe(field);
    field.remove();
  });

  it("offers the dev user picker in dev mode only", async () => {
    await mountRail(MEMBER);
    await clickTestId("rail-me");
    expect(hasTestId("rail-dev-user")).toBe(true);
  });

  it("hides the dev user picker behind Keycloak", async () => {
    await mountRail({ ...MEMBER, auth_mode: "keycloak" });
    await clickTestId("rail-me");
    expect(hasTestId("rail-dev-user")).toBe(false);
  });

  it("switches the dev user only when the page really goes — not when the person stays to finish what was typed", async () => {
    const reload = vi.fn();
    vi.stubGlobal("location", { reload });
    await mountRail(MEMBER);
    await clickTestId("rail-me");
    const choose = async (loginId: string) => {
      const select = findTestId<HTMLSelectElement>("rail-dev-user");
      await act(async () => {
        select.value = loginId;
        select.dispatchEvent(new Event("change", { bubbles: true }));
      });
    };
    const before = readDevUser();
    await choose("qa.lead");
    expect(reload).toHaveBeenCalledTimes(1);
    expect(readDevUser()).toBe(before); // 브라우저가 묻는 동안
    expect(findTestId<HTMLSelectElement>("rail-dev-user").value).toBe(before);
    window.dispatchEvent(new Event("pointerdown")); // 머물러 하던 일을 한다
    window.dispatchEvent(new Event("pagehide"));
    expect(readDevUser()).toBe(before);

    await choose("qa.lead");
    window.dispatchEvent(new Event("pagehide"));
    expect(readDevUser()).toBe("qa.lead");
  });

  it("switches the screen language and the html lang", async () => {
    await mountRail(MEMBER);
    await clickTestId("rail-me");
    const select = findTestId<HTMLSelectElement>("rail-lang");
    await act(async () => {
      select.value = "ko";
      select.dispatchEvent(new Event("change", { bubbles: true }));
    });
    expect(document.documentElement.lang).toBe("ko");
    expect(window.localStorage.getItem("smde.lang")).toBe("ko");
  });

  it("names the person in the screen language, falling back to the login id", async () => {
    await mountRail({ ...MEMBER, name: "", korean_name: "" });
    await clickTestId("rail-me");
    expect(readTestId("rail-user")).toBe("qa.member");
  });

  it("shows the English name on an English screen", async () => {
    await mountRail(MEMBER);
    await clickTestId("rail-me");
    expect(readTestId("rail-user")).toBe("QA Member");
    expect(readTestId("rail-version")).not.toBeNull();
  });

  it("marks the documents link as the current page inside a document", async () => {
    navigation.pathname = "/documents/3/revisions/5";
    await mountRail({ ...MEMBER, is_sysadmin: true });
    expect(findTestId("rail-documents").getAttribute("aria-current")).toBe("page");
    expect(findTestId("rail-admin").getAttribute("aria-current")).toBeNull();
  });

  it("marks the admin link as the current page on /admin", async () => {
    navigation.pathname = "/admin";
    await mountRail({ ...MEMBER, is_sysadmin: true });
    expect(findTestId("rail-admin").getAttribute("aria-current")).toBe("page");
    expect(findTestId("rail-documents").getAttribute("aria-current")).toBeNull();
  });
});
