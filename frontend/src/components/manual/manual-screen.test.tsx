// 매뉴얼 화면 시험 — 주소의 #자리가 절을 고르고 고리로 옮기면 따라간다, 찾기, 관리 절은 관리자만, 영어 화면의 알림.
import { act } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { parseManual } from "@/lib/manual";
import { langChoice } from "@/lib/screen-lang";
import type { Me } from "@/lib/use-me";
import { changeValue, clickTestId, findTestId, hasTestId, installDomHarness, json, readTestId, renderUi, stubApi } from "@/test-utils/dom-harness";

import { ManualScreen } from "./manual-screen";

installDomHarness();

const ME: Me = { login_id: "qa.member", name: "QA Member", korean_name: "품질담당", department: "QA", korean_dept: "품질", is_sysadmin: false, auth_mode: "dev" };
const SECTIONS = parseManual(`# 시작
## 한눈에 보기 {#overview}
**확정**은 [표](#tables) 뒤에 합니다. <b>글자</b>
# 작성
## 표 {#tables}
1. 행을 정합니다.

![표 편집 창](img/grid.webp)
## 관리 {#admin}
백업을 봅니다.
`);

async function mountManual(hash: string, me: Me = ME) {
  window.location.hash = hash;
  stubApi({ "GET /api/me": () => json(200, me) });
  await renderUi(<ManualScreen sections={SECTIONS} imageSizes={{ grid: { width: 640, height: 320 } }} />);
}

const readShown = () => findTestId("manual-section").dataset.section;

beforeEach(() => {
  window.location.hash = "";
  vi.stubGlobal("scrollTo", vi.fn());
});

describe("ManualScreen", () => {
  it("opens the section in the address, and the first one when there is none or it is unknown", async () => {
    await mountManual("#tables");
    expect(readShown()).toBe("tables");
    expect(findTestId("manual-toc-tables").getAttribute("aria-current")).toBe("page");
    await act(async () => {
      window.location.hash = "#nowhere";
      window.dispatchEvent(new HashChangeEvent("hashchange"));
    });
    expect(readShown()).toBe("overview");
    expect(window.scrollTo).toHaveBeenCalledWith(0, 0);
  });

  it("draws labels bold, links inside the manual, and tags as plain characters", async () => {
    await mountManual("");
    const article = findTestId("manual-section");
    expect(article.querySelector("strong")?.textContent).toBe("확정");
    expect(article.querySelector('a[href="#tables"]')?.textContent).toBe("표");
    expect(article.querySelector("b")).toBeNull();
    expect(article.textContent).toContain("<b>글자</b>");
  });

  it("keeps room for a picture and opens it larger in a dialog", async () => {
    await mountManual("#tables");
    const picture = findTestId("manual-image-grid").querySelector("img");
    expect([picture?.getAttribute("src"), picture?.getAttribute("width"), picture?.alt]).toEqual(["/manual/img/grid.webp", "640", "표 편집 창"]);
    await clickTestId("manual-image-grid");
    expect(findTestId("manual-image-dialog").textContent).toContain("표 편집 창");
    await clickTestId("manual-image-dialog-close");
    expect(hasTestId("manual-image-dialog")).toBe(false);
  });

  it("narrows the contents to what was searched and says when nothing matches", async () => {
    await mountManual("");
    await changeValue("manual-search", "행을");
    expect(["overview", "tables"].map((id) => hasTestId(`manual-toc-${id}`))).toEqual([false, true]);
    await changeValue("manual-search", "없는말");
    expect(readTestId("manual-search-status")).not.toBe("");
  });

  it("keeps the admin section to administrators, in the address too", async () => {
    await mountManual("#admin");
    expect([readShown(), hasTestId("manual-toc-admin")]).toEqual(["overview", false]);
  });

  it("shows the admin section to an administrator", async () => {
    await mountManual("#admin", { ...ME, is_sysadmin: true });
    expect([readShown(), hasTestId("manual-next"), hasTestId("manual-previous")]).toEqual(["admin", false, true]);
  });

  it("says on an English screen that the manual is in Korean", async () => {
    await mountManual("");
    expect(hasTestId("manual-korean-only")).toBe(true);
    await act(async () => langChoice.write("ko"));
    expect(hasTestId("manual-korean-only")).toBe(false);
  });
});
