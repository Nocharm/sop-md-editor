// 표지 글자를 읽는 규칙 시험 — backend가 읽는 표지만, 그 안의 표시(.no-number · .ai-draft)째로. 하나라도 놓치면 표지가 글로 보이고, 붙여 넣기 · 잘라내기에서 표시가 떨어진다.
import { Text } from "@codemirror/state";
import { describe, expect, it } from "vitest";

import { MARKER_RE, readTextMarker, renewCopiedIds, toggleNoNumber } from "./marker-model";

const readMarkers = (text: string) => text.match(MARKER_RE) ?? [];
const NO_NUMBER = ["{#b-aaaa .no-number}", "{#b-aaaa .no-number .ai-draft}", "{#b-aaaa .ai-draft .no-number}"];

describe("MARKER_RE", () => {
  it.each(["{#b-aaaa}", "{#b-aaaa .ai-draft}", ...NO_NUMBER])("reads %s whole", (marker) => {
    expect(readMarkers(`# 작업 지시 ${marker}`)).toEqual([marker]);
  });

  it.each(["{#b-aaaa .other}", "{#b-aaaa .no-number .other}", "{#b-aaaa .no-number .no-number}", "{#b-aaaa  .no-number}", "{#b-aaaa .no-number }", "{.no-number}"])("leaves %s as text, like the server", (marker) => {
    expect(readMarkers(`# 작업 지시 ${marker}`)).toEqual([]);
  });
});

describe("a heading without a number", () => {
  it.each(NO_NUMBER)("ends its text before %s", (marker) => {
    const line = Text.of([`# 작업 지시 ${marker}`]).line(1);
    expect(readTextMarker(line)).toEqual({ textEnd: "# 작업 지시".length, from: "# 작업 지시 ".length, to: line.length, isDraft: marker.includes(".ai-draft") });
  });

  it.each(NO_NUMBER)("keeps %s apart from the id when it is pasted beside the original", (marker) => {
    const doc = Text.of([`# 작업 지시 ${marker}`, "", ""]);
    const pasted = renewCopiedIds(doc, { from: doc.length, to: doc.length, text: `# 작업 지시 ${marker}` }, () => "bbbb");
    expect(pasted).toBe(`# 작업 지시 ${marker.replace("b-aaaa", "b-bbbb")}`);
  });
});

describe("toggleNoNumber", () => {
  function toggle(text: string): string | null {
    const doc = Text.of([text]);
    const change = toggleNoNumber(doc.line(1), () => "new1");
    return change && doc.replace(change.from, change.to, Text.of([change.insert])).toString();
  }

  it("switches the number of a heading off and on inside its marker", () => {
    expect(toggle("# 부록 {#b-aaaa}")).toBe("# 부록 {#b-aaaa .no-number}");
    expect(toggle("# 부록 {#b-aaaa .no-number}")).toBe("# 부록 {#b-aaaa}");
    expect(toggle("## Part {#b-aaaa .ai-draft}")).toBe("## Part {#b-aaaa .no-number .ai-draft}");
    expect(toggle("## Part {#b-aaaa .no-number .ai-draft}")).toBe("## Part {#b-aaaa .ai-draft}");
  });

  it("gives a heading that was never saved a marker of its own, and leaves other lines alone", () => {
    expect([toggle("# 부록"), toggle("# ")]).toEqual(["# 부록 {#b-new1 .no-number}", "# {#b-new1 .no-number}"]);
    expect([toggle("본문 {#b-aaaa}"), toggle("#부록"), toggle("")]).toEqual([null, null, null]);
  });
});
