// 관리 화면 모델 단위 시험 — 아이콘 거르기 · 합치기 대상 · 규칙 JSON 읽기 · 종류별 판 묶기.
import { describe, expect, it } from "vitest";

import { filterIcons, findBatchRunAt, formatAge, formatBytes, getNextVersion, groupRuleSetsByKind, listMergeTargets, parseRulesJson } from "./admin-model";
import type { RuleSetEntry } from "./api-admin";
import type { IconEntry } from "./api-media";

function makeIcon(key: string, status: IconEntry["status"], overrides: Partial<IconEntry> = {}): IconEntry {
  return { key, name_ko: `${key}-ko`, name_en: `${key}-en`, status, merged_into: null, created_by: "gd.hong", ...overrides };
}

const ICONS: IconEntry[] = [
  makeIcon("goggles", "official", { name_ko: "보안경", name_en: "Safety goggles" }),
  makeIcon("gloves", "provisional", { name_ko: "장갑", name_en: "Gloves", created_by: "mj.kim" }),
  makeIcon("hat", "provisional", { name_ko: "모자", name_en: "Hat" }),
  makeIcon("old-goggles", "merged", { merged_into: "goggles" }),
];

describe("filterIcons", () => {
  it("keeps only the chosen status", () => {
    expect(filterIcons(ICONS, { q: "", status: "provisional" }).map((icon) => icon.key)).toEqual(["gloves", "hat"]);
  });

  it("shows every status for all", () => {
    expect(filterIcons(ICONS, { q: "", status: "all" })).toHaveLength(4);
  });

  it("finds by key, either name, or creator, ignoring case and outer spaces", () => {
    expect(filterIcons(ICONS, { q: " SAFETY ", status: "all" }).map((icon) => icon.key)).toEqual(["goggles"]);
    expect(filterIcons(ICONS, { q: "장갑", status: "all" }).map((icon) => icon.key)).toEqual(["gloves"]);
    expect(filterIcons(ICONS, { q: "mj.kim", status: "all" }).map((icon) => icon.key)).toEqual(["gloves"]);
    expect(filterIcons(ICONS, { q: "goggles", status: "provisional" })).toEqual([]);
  });
});

describe("listMergeTargets", () => {
  it("lists official icons only, never the icon itself", () => {
    const icons = [...ICONS, makeIcon("mask", "official")];
    expect(listMergeTargets(icons, "gloves").map((icon) => icon.key)).toEqual(["goggles", "mask"]);
    expect(listMergeTargets(icons, "mask").map((icon) => icon.key)).toEqual(["goggles"]);
  });

  it("is empty when there is no official icon", () => {
    expect(listMergeTargets([makeIcon("a", "provisional")], "a")).toEqual([]);
  });
});

describe("parseRulesJson", () => {
  it("returns the parsed value", () => {
    expect(parseRulesJson('{"a": [1, 2]}')).toEqual({ ok: true, value: { a: [1, 2] } });
  });

  it("reports broken JSON without throwing", () => {
    const result = parseRulesJson("{ not json");
    expect(result.ok).toBe(false);
    if (!result.ok) expect(result.message).not.toBe("");
  });

  it("rejects empty text and non-object JSON", () => {
    expect(parseRulesJson("   ").ok).toBe(false);
    expect(parseRulesJson("[1]").ok).toBe(false);
    expect(parseRulesJson("3").ok).toBe(false);
    expect(parseRulesJson("null").ok).toBe(false);
  });
});

describe("groupRuleSetsByKind", () => {
  function makeSet(id: number, kind: string, version: number): RuleSetEntry {
    return { id, kind, version, rules: {}, skeleton: {}, created_by: "dev.admin", created_at: "2026-12-21T09:00:00+09:00" };
  }

  it("groups by kind in first-seen order with the newest version first", () => {
    const groups = groupRuleSetsByKind([makeSet(1, "SOP", 1), makeSet(2, "WI", 1), makeSet(3, "SOP", 2)]);
    expect(groups.map((group) => group.kind)).toEqual(["SOP", "WI"]);
    expect(groups[0].versions.map((set) => set.version)).toEqual([2, 1]);
  });
});

describe("getNextVersion", () => {
  it("is the newest version plus one, whichever version is on screen", () => {
    const sets = [1, 3, 2].map((version) => ({ id: version, kind: "SOP", version, rules: {}, skeleton: {}, created_by: "dev.admin", created_at: "2026-12-21T09:00:00+09:00" }));
    expect(getNextVersion(sets)).toBe(4);
  });
});

describe("formatBytes", () => {
  it("shows bytes below 1 KB and one decimal above", () => {
    expect(formatBytes(0)).toBe("0 B");
    expect(formatBytes(1023)).toBe("1023 B");
    expect(formatBytes(1536)).toBe("1.5 KB");
    expect(formatBytes(5 * 1024 * 1024)).toBe("5.0 MB");
    expect(formatBytes(3 * 1024 ** 3)).toBe("3.0 GB");
  });
});

describe("formatAge", () => {
  it("shortens seconds, minutes and hours", () => {
    expect(formatAge(12, "en")).toBe("12 s");
    expect(formatAge(185, "en")).toBe("3 min");
    expect(formatAge(7200, "en")).toBe("2 h");
    expect(formatAge(7500, "en")).toBe("2 h 5 min");
    expect(formatAge(-4, "en")).toBe("0 s");
  });

  it("writes Korean units without a space before them", () => {
    expect(formatAge(20, "ko")).toBe("20초");
    expect(formatAge(185, "ko")).toBe("3분");
    expect(formatAge(7500, "ko")).toBe("2시간 5분");
  });
});

describe("findBatchRunAt", () => {
  it("returns the time of the job's outcome or null", () => {
    const runs = [{ job: "db_backup", outcome: "success", ran_at: "2026-12-22T06:00:00+09:00", detail: null }];
    expect(findBatchRunAt(runs, "db_backup", "success")).toBe("2026-12-22T06:00:00+09:00");
    expect(findBatchRunAt(runs, "db_backup", "failure")).toBeNull();
  });
});
