// 관리 화면 모델 단위 시험 — 아이콘 거르기 · 합치기 대상 · 규칙 JSON 읽기 · 종류별 판 묶기.
import { describe, expect, it } from "vitest";

import {
  buildRunCountArgs,
  filterIcons,
  findBatchRunAt,
  findMailLabelKey,
  formatAge,
  formatBytes,
  getNextVersion,
  groupRuleSetsByKind,
  isPreviewStale,
  isSampleCapped,
  listMergeTargets,
  needsSyncConfirm,
  parseHrReason,
  parseRulesJson,
} from "./admin-model";
import { MESSAGES } from "./i18n-messages";
import type { HrSyncCounts, HrSyncPreview, RuleSetEntry } from "./api-admin";
import type { IconEntry } from "./api-media";

function makeIcon(key: string, status: IconEntry["status"], overrides: Partial<IconEntry> = {}): IconEntry {
  return { key, name_ko: `${key}-ko`, name_en: `${key}-en`, status, merged_into: null, created_by: "gd.hong", created_by_name: "", ...overrides };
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
    return { id, kind, version, rules: {}, skeleton: {}, created_by: "dev.admin", created_by_name: "", created_at: "2026-12-21T09:00:00+09:00" };
  }

  it("groups by kind in first-seen order with the newest version first", () => {
    const groups = groupRuleSetsByKind([makeSet(1, "SOP", 1), makeSet(2, "WI", 1), makeSet(3, "SOP", 2)]);
    expect(groups.map((group) => group.kind)).toEqual(["SOP", "WI"]);
    expect(groups[0].versions.map((set) => set.version)).toEqual([2, 1]);
  });
});

describe("getNextVersion", () => {
  it("is the newest version plus one, whichever version is on screen", () => {
    const sets = [1, 3, 2].map((version) => ({ id: version, kind: "SOP", version, rules: {}, skeleton: {}, created_by: "dev.admin", created_by_name: "", created_at: "2026-12-21T09:00:00+09:00" }));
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

const ZERO_COUNTS: HrSyncCounts = {
  scanned: 0, skipped: 0, duplicates: 0, managed: 0, created: 0, updated: 0, deactivated: 0, reactivated: 0,
  departments_scanned: 0, departments_skipped: 0, departments_created: 0, departments_updated: 0, departments_deleted: 0,
};

function makePreview(over: Partial<HrSyncPreview> = {}): HrSyncPreview {
  return { ...ZERO_COUNTS, would_abort: null, create_login_ids: [], deactivate_login_ids: [], reactivate_login_ids: [], delete_dept_codes: [], orphan_documents_after: 0, ...over };
}

describe("parseHrReason", () => {
  it("splits the code from the detail after the first colon", () => {
    expect(parseHrReason("employees_count_mismatch: 9 != 8")).toEqual({ code: "employees_count_mismatch", detail: "9 != 8" });
    expect(parseHrReason("source_failed: HTTP 502: bad")).toEqual({ code: "source_failed", detail: "HTTP 502: bad" });
  });

  it("takes a bare code with no detail", () => {
    expect(parseHrReason("employees_empty")).toEqual({ code: "employees_empty", detail: null });
    expect(parseHrReason("internal_error: ")).toEqual({ code: "internal_error", detail: null });
  });

  it("keeps the whole text as the detail of an unknown code", () => {
    expect(parseHrReason("brand_new: 3")).toEqual({ code: "unknown", detail: "brand_new: 3" });
  });

  it("returns null for nothing", () => {
    expect(parseHrReason(null)).toBeNull();
    expect(parseHrReason("  ")).toBeNull();
  });

  it("knows a code by its message, so every reason message has both languages and a new one needs no list", () => {
    const keys = Object.keys(MESSAGES.en).filter((key) => key.startsWith("admin.directory.reason."));
    expect(keys.length).toBeGreaterThanOrEqual(9);
    for (const key of keys) {
      expect(MESSAGES.ko[key], key).toBeTruthy();
      const code = key.slice("admin.directory.reason.".length);
      expect(parseHrReason(code + ": x")?.code, code).toBe(code);
    }
  });

  it("does not take an inherited property name as a code", () => {
    expect(parseHrReason("constructor: 1")).toEqual({ code: "unknown", detail: "constructor: 1" });
  });
});

describe("needsSyncConfirm", () => {
  it("asks when there is no preview yet", () => {
    expect(needsSyncConfirm(null)).toBe(true);
  });

  it("asks when the preview shows deactivations or department deletions", () => {
    expect(needsSyncConfirm(makePreview({ deactivated: 1 }))).toBe(true);
    expect(needsSyncConfirm(makePreview({ departments_deleted: 2 }))).toBe(true);
  });

  it("does not ask for a preview that only adds and updates", () => {
    expect(needsSyncConfirm(makePreview({ created: 8, updated: 2, reactivated: 1, departments_created: 4 }))).toBe(false);
  });
});

describe("buildRunCountArgs / isSampleCapped", () => {
  it("maps the counts to the run-counts message arguments", () => {
    const args = buildRunCountArgs({ ...ZERO_COUNTS, created: 8, deactivated: 1, departments_created: 4, departments_deleted: 2 });
    expect(args).toEqual({ created: 8, updated: 0, deactivated: 1, reactivated: 0, depts_created: 4, depts_updated: 0, depts_deleted: 2 });
  });

  it("says capped only when the total is more than the list shows", () => {
    expect(isSampleCapped(Array.from({ length: 49 }, String), 49)).toBe(false);
    expect(isSampleCapped(Array.from({ length: 50 }, String), 50)).toBe(false);
    expect(isSampleCapped(Array.from({ length: 50 }, String), 51)).toBe(true);
  });
});

describe("isPreviewStale", () => {
  it("is stale only when a run is newer than the preview", () => {
    expect(isPreviewStale("2026-12-22T10:00:00+09:00", "2026-12-22T10:00:01+09:00")).toBe(true);
    expect(isPreviewStale("2026-12-22T10:00:00+09:00", "2026-12-22T09:59:59+09:00")).toBe(false);
    expect(isPreviewStale("2026-12-22T10:00:00+09:00", null)).toBe(false);
    expect(isPreviewStale("2026-12-22T01:00:00Z", "2026-12-22T10:00:01+09:00")).toBe(true);
  });
});

describe("findMailLabelKey", () => {
  it("finds a message key only for names the message table knows", () => {
    expect(findMailLabelKey("kind", "review_request")).toBe("admin.mail.kind.review_request");
    expect(findMailLabelKey("row", "failed")).toBe("admin.mail.row.failed");
    expect(findMailLabelKey("problem", "bad_security")).toBe("admin.mail.problem.bad_security");
    expect(findMailLabelKey("kind", "brand_new")).toBeNull();
    expect(findMailLabelKey("row", "toString")).toBeNull(); // an inherited name is not a message
  });

  it("has a message for every kind, state and settings problem the backend can send", () => {
    const names = {
      kind: ["test", "review_request", "review_digest", "review_due"], // backend app/mail/models.py MailKind
      row: ["queued", "sent", "failed", "skipped"], // MailState
      problem: ["bad_security", "plaintext_auth_not_allowed", "password_missing", "ca_file_unreadable", "mail_from_invalid"], // settings.list_mail_problems
    } as const;
    for (const [group, values] of Object.entries(names)) {
      for (const value of values) {
        const key = `admin.mail.${group}.${value}`;
        expect(MESSAGES.en[key], key).toBeTruthy();
        expect(MESSAGES.ko[key], key).toBeTruthy();
      }
    }
  });
});
