// 아이콘 칸 시험 — 임시부터 서는 타일, 칩은 임시에만, 찾기와 상태마다의 수, 누가 올렸고 몇 문서가 쓰는지, 정식 등록과 병합.
import { describe, expect, it } from "vitest";

import type { IconEntry } from "@/lib/api-media";
import { changeSelect, changeValue, clickTestId, findTestId, hasTestId, installDomHarness, json, listCalls, readTestId, renderUi, stubApi } from "@/test-utils/dom-harness";

import { IconsTab } from "./icons-tab";

installDomHarness();

function makeIcon(key: string, status: IconEntry["status"], over: Partial<IconEntry> = {}): IconEntry {
  return { key, name_ko: `${key} 이름`, name_en: `${key} name`, status, merged_into: null, created_by: "qa.member", created_by_name: "품질담당", ...over };
}

const ICONS = [
  makeIcon("balance", "official"),
  makeIcon("gloves", "official", { created_by: "gone.person", created_by_name: "" }),
  makeIcon("lockout", "provisional"),
  makeIcon("old-gloves", "merged", { merged_into: "gloves" }),
];

async function mount(routes: Parameters<typeof stubApi>[0] = {}, icons: IconEntry[] = ICONS) {
  const images = Object.fromEntries(icons.map(({ key }) => [`GET /api/icons/${key}/image`, () => new Response(new Blob(["x"], { type: "image/png" }))]));
  const fetchMock = stubApi({ "GET /api/icons": () => json(200, icons), "GET /api/admin/icons/uses": () => json(200, { gloves: 3 }), ...images, ...routes });
  await renderUi(<IconsTab />);
  return fetchMock;
}

const listShown = () => [...findTestId("admin-icons-list").children].map((tile) => (tile as HTMLElement).dataset.testid?.replace("admin-icon-", ""));
const readTip = (key: string) => findTestId(`admin-icon-${key}`).querySelector<HTMLElement>("[data-tip]")?.dataset.tip;
const readCount = (status: string) => readTestId(`admin-icons-status-${status}`);

describe("IconsTab tiles", () => {
  it("starts with everything, what waits for a decision first, and marks only that", async () => {
    await mount();
    expect(listShown()).toEqual(["lockout", "balance", "gloves", "old-gloves"]);
    expect([readTestId("admin-icon-lockout"), readTestId("admin-icon-balance"), readTestId("admin-icon-old-gloves")]).toEqual(["lockout nameProvisionallockoutMake officialMerge", "balance namebalance", "old-gloves nameold-glovesgloves"]);
    expect([hasTestId("icon-promote-lockout"), hasTestId("icon-promote-balance"), hasTestId("icon-merge-old-gloves")]).toEqual([true, false, false]);
  });

  it("tells who added an icon and in how many documents it is used, to the eye and to a screen reader", async () => {
    await mount();
    expect(readTip("gloves")).toBe("gloves 이름 · added by gone.person · used in 3 documents"); // 직원 표에 없는 사람은 로그인 id로
    expect(readTip("lockout")).toBe("lockout 이름 · added by 품질담당 · not used in any document");
    const group = findTestId("admin-icon-old-gloves").querySelector<HTMLElement>("[role=group]");
    expect([group?.tabIndex, group?.getAttribute("aria-label")]).toEqual([0, "old-gloves name · old-gloves · merged into gloves · old-gloves 이름 · added by 품질담당 · not used in any document"]);
  });

  it("shows the tiles without the number of documents when that cannot be read", async () => {
    await mount({ "GET /api/admin/icons/uses": () => json(500, {}) });
    expect(readTip("gloves")).toBe("gloves 이름 · added by gone.person");
    expect(hasTestId("admin-icons-error")).toBe(false);
  });
});

describe("IconsTab filters", () => {
  it("counts each status among what the search found, so a button shows what pressing it gives", async () => {
    await mount();
    expect([readCount("all"), readCount("provisional"), readCount("official"), readCount("merged")]).toEqual(["All4", "Provisional1", "Official2", "Merged1"]);
    await changeValue("admin-icons-search", "gloves");
    expect([readCount("all"), readCount("provisional"), readCount("official")]).toEqual(["All2", "Provisional0", "Official1"]);
    await clickTestId("admin-icons-status-official");
    expect(listShown()).toEqual(["gloves"]);
    await clickTestId("admin-icons-status-provisional");
    expect([hasTestId("admin-icons-list"), hasTestId("admin-icons-empty")]).toEqual([false, true]);
  });

  it("offers Merged only where something was merged", async () => {
    await mount({}, ICONS.slice(0, 3));
    expect(hasTestId("admin-icons-status-merged")).toBe(false);
  });
});

describe("IconsTab decisions", () => {
  it("makes a provisional icon official in its place", async () => {
    let isOfficial = false;
    const fetchMock = await mount({
      "GET /api/icons": () => json(200, isOfficial ? ICONS.map((icon) => (icon.key === "lockout" ? { ...icon, status: "official" } : icon)) : ICONS),
      "POST /api/admin/icons/lockout/promote": () => {
        isOfficial = true;
        return json(200, {});
      },
    });
    await clickTestId("icon-promote-lockout");
    expect(listCalls(fetchMock)).toContain("POST /api/admin/icons/lockout/promote");
    expect([findTestId("admin-icon-lockout").dataset.status, hasTestId("icon-promote-lockout"), readCount("provisional")]).toEqual(["official", false, "Provisional0"]);
    expect(findTestId("admin-icon-lockout").contains(document.activeElement)).toBe(true); // 누른 단추가 사라져도 포커스는 그 타일에 남는다
  });

  it("says why it could not, and keeps the tiles", async () => {
    await mount({ "POST /api/admin/icons/lockout/promote": () => json(409, { detail: { code: "icon_not_provisional" } }) });
    await clickTestId("icon-promote-lockout");
    expect(findTestId("admin-icons-error").getAttribute("role")).toBe("alert");
    expect(listShown()).toHaveLength(4);
  });

  it("merges into an official icon only", async () => {
    const fetchMock = await mount({ "POST /api/admin/icons/lockout/merge": () => json(200, {}) });
    await clickTestId("icon-merge-lockout");
    expect([...findTestId("admin-merge-target").querySelectorAll("option")].map((option) => option.value)).toEqual(["", "balance", "gloves"]);
    await changeSelect("admin-merge-target", "gloves");
    await clickTestId("admin-merge-confirm");
    const sent = fetchMock.mock.calls.find(([input]) => String(input).endsWith("/merge"))?.[1]?.body;
    expect([JSON.parse(String(sent)), hasTestId("admin-merge-modal")]).toEqual([{ into: "gloves" }, false]);
  });
});
