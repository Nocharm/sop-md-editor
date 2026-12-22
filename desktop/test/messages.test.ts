// messages 시험 — 앱 문구 en · ko 한 쌍(키 · {변수} 집합이 같다), 윈도우 표시 언어로 고르기, 변수 채우기.
import { describe, expect, it } from "vitest";

import { formatMessage, MESSAGES, pickLang } from "../src/messages";

function readVariables(text: string): string[] {
  return [...text.matchAll(/\{(\w+)\}/g)].map((match) => match[1] ?? "").sort();
}

describe("MESSAGES", () => {
  it("has the same keys in en and ko", () => {
    expect(Object.keys(MESSAGES.ko).sort()).toEqual(Object.keys(MESSAGES.en).sort());
  });

  it("uses the same {variables} in both languages and no empty text", () => {
    const koByKey: Record<string, string> = MESSAGES.ko;
    for (const [key, en] of Object.entries(MESSAGES.en)) {
      const ko = koByKey[key] ?? "";
      expect(readVariables(ko), key).toEqual(readVariables(en));
      expect(en.trim(), key).not.toBe("");
      expect(ko.trim(), key).not.toBe("");
    }
  });
});

describe("pickLang", () => {
  it("follows a Korean display language and falls back to English", () => {
    expect(pickLang("ko-KR")).toBe("ko");
    expect(pickLang("ko")).toBe("ko");
    expect(pickLang("KO_kr")).toBe("ko");
    expect(pickLang("en-US")).toBe("en");
    expect(pickLang("ja-JP")).toBe("en");
    expect(pickLang("")).toBe("en");
  });
});

describe("formatMessage", () => {
  it("fills the variables and leaves unknown ones as written", () => {
    expect(formatMessage("en", "about.detail", { version: "0.1.0", server: "http://10.0.0.5:8080" })).toContain("0.1.0");
    expect(formatMessage("ko", "about.detail", { version: "0.1.0", server: "http://10.0.0.5:8080" })).toContain("http://10.0.0.5:8080");
    expect(formatMessage("en", "about.detail")).toContain("{version}");
  });
});
