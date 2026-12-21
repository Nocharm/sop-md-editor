// dev 인증 단위 시험 — 저장 · 읽기 왕복과 기본값, 시드 사용자 목록.
import { beforeEach, describe, expect, it } from "vitest";

import { LOCAL_USERS, readDevUser, writeDevUser } from "./dev-auth";

beforeEach(() => {
  window.localStorage.clear();
});

describe("dev user storage", () => {
  it("defaults to dev.admin", () => {
    expect(readDevUser()).toBe("dev.admin");
  });

  it("round-trips the dev user", () => {
    writeDevUser("qa.lead");
    expect(window.localStorage.getItem("smde.devUser")).toBe("qa.lead");
    expect(readDevUser()).toBe("qa.lead");
  });
});

describe("LOCAL_USERS", () => {
  it("matches the backend DEV_USERS login ids and English names", () => {
    // backend/app/dev_users.py DEV_USERS와 같은 값 — 한쪽을 바꾸면 여기서 걸린다
    expect(LOCAL_USERS.map((user) => [user.loginId, user.name])).toEqual([
      ["dev.admin", "Dev Admin"],
      ["qa.lead", "QA Lead"],
      ["qa.member", "QA Member"],
      ["prod.member", "Production Member"],
    ]);
  });
});
