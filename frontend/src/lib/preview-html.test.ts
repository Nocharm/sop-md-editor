// 미리보기 HTML 거르기 시험 — 서버(app/dialect/html.py)가 내는 꼴은 남기고 스크립트 · 처리기 · 위험한 주소 · 낯선 클래스 · 글 맞춤 밖 style은 지운다.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { nameDocumentFields, placeGuides, sanitizePreviewHtml } from "./preview-html";

function parseHtml(html: string): DocumentFragment {
  const template = document.createElement("template");
  template.innerHTML = html;
  return template.content;
}

function readAttrs(root: DocumentFragment, selector: string): Record<string, string> {
  const element = root.querySelector(selector);
  if (!element) throw new Error(`no element matches ${selector}`);
  return Object.fromEntries(Array.from(element.attributes, (attr) => [attr.name, attr.value]));
}

describe("sanitizePreviewHtml", () => {
  it("strips scripts and event handlers", () => {
    const out = sanitizePreviewHtml('<p data-line="0">a<img src=x onerror=alert(1)><script>x</script></p><a href="javascript:x">l</a>');
    expect(out).not.toMatch(/onerror|script|javascript/);
    expect(out).toContain('data-line="0"');
  });

  it("keeps table spans and icon data", () => {
    const out = parseHtml(
      sanitizePreviewHtml(
        '<table class="md-table" data-line="3" data-block-id="b-ab12"><thead><tr data-line="3"><th colspan="2" style="text-align:center">h</th></tr></thead>' +
          '<tbody><tr data-line="5"><td rowspan="2">x</td></tr></tbody></table>' +
          '<p data-line="7"><img class="md-icon" data-icon-key="goggles" data-icon-status="provisional" alt="Goggles">' +
          '<img class="md-img" data-asset-id="a1b2c3" alt="cap"><span class="md-icon-missing" data-icon-key="gone">:icon[gone]</span></p>',
      ),
    );
    expect(readAttrs(out, "table")).toEqual({ class: "md-table", "data-line": "3", "data-block-id": "b-ab12" });
    expect(readAttrs(out, "th")).toEqual({ colspan: "2", style: "text-align:center" });
    expect(readAttrs(out, "td")).toEqual({ rowspan: "2" });
    expect(readAttrs(out, "img.md-icon")).toEqual({ class: "md-icon", "data-icon-key": "goggles", "data-icon-status": "provisional", alt: "Goggles" });
    expect(readAttrs(out, "img.md-img")).toEqual({ class: "md-img", "data-asset-id": "a1b2c3", alt: "cap" });
    expect(readAttrs(out, "span")).toEqual({ class: "md-icon-missing", "data-icon-key": "gone" });
  });

  it("keeps the column widths the server writes, on a column and in whole percent only", () => {
    const table = (cols: string) => `<table class="md-table"><colgroup>${cols}</colgroup><tbody><tr><td>a</td><td>b</td></tr></tbody></table>`;
    const html = table('<col style="width:6%"><col style="width:94%">');
    expect(sanitizePreviewHtml(html)).toBe(html);
    expect(sanitizePreviewHtml(table('<col style="width:100%">'))).toContain('<col style="width:100%">');

    const others = ["width:0%", "width:101%", "width:20px", "width:20%;position:fixed", "width:calc(100% + 9px)", "width: 20%", "min-width:20%", "background:url(//x)", "text-align:center"];
    for (const style of others) expect(sanitizePreviewHtml(table(`<col style="${style}">`)), style).toBe(table("<col>"));
    expect(sanitizePreviewHtml(table('<col span="2" width="50" class="fixed" onclick="x()">'))).toBe(table("<col>"));
    for (const tag of ["p", "div", "span"]) expect(sanitizePreviewHtml(`<${tag} style="width:20%">a</${tag}>`)).toBe(`<${tag}>a</${tag}>`);
    expect(sanitizePreviewHtml('<table style="width:20%"><tbody><tr><td style="width:20%">a</td></tr></tbody></table>')).toBe("<table><tbody><tr><td>a</td></tr></tbody></table>");
  });

  it("keeps the counted numbers and the depth of a section", () => {
    const html =
      '<div class="md-clause" data-depth="3"><span class="md-number">5.3.1</span><h3 data-line="0" data-block-id="b-h001">순환</h3></div>' +
      '<ol class="md-steps" data-depth="3" data-line="2"><li data-line="2"><span class="md-number">5.3.1.1</span><div class="md-step"><p data-line="2">연다</p></div></li></ol>' +
      '<ul data-depth="3" data-line="4"><li class="md-continued" data-line="4"><p data-line="5">뒤</p></li></ul>' +
      '<h1 data-depth="1" data-line="7" data-block-id="b-h002">부록</h1>'; // 번호 없는 제목은 감싸개가 없다
    expect(sanitizePreviewHtml(html)).toBe(html);
  });

  it("keeps http, https and mailto links and drops other addresses", () => {
    const out = parseHtml(
      sanitizePreviewHtml(
        '<a href="https://example.com/a" rel="noopener noreferrer" target="_blank">1</a><a href="http://example.com">2</a>' +
          '<a href="mailto:qa@example.com">3</a><a href="/api/me">4</a><a href="data:text/html,x">5</a>',
      ),
    );
    const hrefs = Array.from(out.querySelectorAll("a"), (link) => link.getAttribute("href"));
    expect(hrefs).toEqual(["https://example.com/a", "http://example.com", "mailto:qa@example.com", null, null]);
    expect(readAttrs(out, "a")).toEqual({ href: "https://example.com/a", rel: "noopener noreferrer", target: "_blank" });
  });

  it("keeps a link inside the document, and that one form of address only", () => {
    const link = '<a class="md-ref" href="#b-a1b2" data-ref="b-a1b2">5.3.2</a>';
    expect(sanitizePreviewHtml(`<p>${link}</p>`)).toBe(`<p>${link}</p>`);

    const others = [
      '<a href="#b-a1b2">x</a>', // 어느 블록인지 화면이 모르는 주소
      '<a href="#b-a1b2" data-ref="b-c3d4">x</a>',
      '<a href="#top" data-ref="top">x</a>',
      '<a href="#b-A1B2" data-ref="b-A1B2">x</a>',
      '<a href="javascript:x#b-a1b2" data-ref="b-a1b2">x</a>',
      '<a href="/api/me#b-a1b2" data-ref="b-a1b2">x</a>',
      '<a data-ref="b-a1b2">x</a>',
      '<p href="#b-a1b2" data-ref="b-a1b2">x</p>',
    ];
    for (const html of others) expect(sanitizePreviewHtml(html), html).toBe(html.startsWith("<p") ? "<p>x</p>" : "<a>x</a>");
    expect(sanitizePreviewHtml('<a href="https://example.com" data-ref="b-a1b2">x</a>')).toBe('<a href="https://example.com">x</a>');
  });

  it("makes a link that opens a new tab unable to reach this page", () => {
    const out = parseHtml(sanitizePreviewHtml('<a href="https://example.com" target="_blank" rel="opener">x</a>'));
    expect(readAttrs(out, "a").rel).toBe("noopener noreferrer");
  });

  it("keeps only text alignment in style and only md- classes", () => {
    const out = parseHtml(
      sanitizePreviewHtml(
        '<table class="md-table"><tbody><tr><td style="text-align:right">a</td><td style="color:red">b</td>' +
          '<td style="text-align:left;position:fixed">c</td></tr></tbody></table><div class="md-box md-box-note fixed inset-0">n</div><p class="fixed">p</p>',
      ),
    );
    const styles = Array.from(out.querySelectorAll("td"), (cell) => cell.getAttribute("style"));
    expect(styles).toEqual(["text-align:right", null, null]);
    expect(out.querySelector("div")?.getAttribute("class")).toBe("md-box md-box-note");
    expect(out.querySelector("p")?.hasAttribute("class")).toBe(false);
  });

  it("drops picture addresses, ids and data attributes the server does not send", () => {
    const out = parseHtml(
      sanitizePreviewHtml('<ol start="3" data-line="1" id="x" data-foo="y"><li data-line="1"><img class="md-img" data-asset-id="a1" src="https://example.com/t.png" alt="t"></li></ol>'),
    );
    expect(readAttrs(out, "ol")).toEqual({ start: "3", "data-line": "1" });
    expect(readAttrs(out, "img")).toEqual({ class: "md-img", "data-asset-id": "a1", alt: "t" });
  });

  it("drops tags the server never writes but keeps their text", () => {
    const out = sanitizePreviewHtml('<p data-line="0"><iframe src="https://example.com"></iframe><u>under</u><form><input value="v"></form></p>');
    expect(out).not.toMatch(/iframe|<u>|form|input/);
    expect(out).toContain("under");
  });
});

describe("sanitizePreviewHtml — compare front matter", () => {
  it("keeps the md-meta table the compare screen shows for the document head", () => {
    const out = parseHtml(sanitizePreviewHtml('<table class="md-meta"><tbody><tr><th>doc_no</th><td>SOP-001</td></tr></tbody></table>'));
    expect(out.querySelector("table.md-meta th")?.textContent).toBe("doc_no");
    expect(out.querySelector("table.md-meta td")?.textContent).toBe("SOP-001");
  });
});

// 서버가 그린 흐름도 SVG 견본 — backend 시험(tests/dialect/flowchart/test_svg_samples.py)이 만들어 두고 두 쪽이 같은 파일을 본다
const SAMPLES: Record<string, string> = JSON.parse(
  readFileSync(resolve(import.meta.dirname, "../../../backend/tests/dialect/flowchart/svg_samples.json"), "utf8"),
);

function readCanonical(html: string): string {
  // xmlns는 HTML 안에서 쓸모가 없어 거르개가 지운다 — 견본 쪽에서도 떼고 같은 직렬화로 맞춘다
  const box = document.createElement("div");
  box.innerHTML = html;
  box.querySelector("svg")?.removeAttribute("xmlns");
  return box.innerHTML;
}

describe("sanitizePreviewHtml — flowchart figure", () => {
  it("keeps every SVG the server draws as it is", () => {
    const names = Object.keys(SAMPLES);
    expect(names.length).toBeGreaterThanOrEqual(10);
    for (const name of names) {
      const figure = `<figure class="md-flow-figure" data-line="3" data-block-id="b-fc01">${SAMPLES[name]}</figure>`;
      expect(sanitizePreviewHtml(figure), name).toBe(readCanonical(figure));
    }
  });

  it("keeps the figure's text and classes of the compare marks", () => {
    const out = parseHtml(sanitizePreviewHtml(SAMPLES["markup-text"]));
    expect(out.querySelector("svg")?.getAttribute("viewBox")).toMatch(/^0 0 /);
    expect(Array.from(out.querySelectorAll("text"), (node) => node.textContent).join("")).toContain('pH <script> & "따옴표" (괄호)') // 줄은 낱말 사이에서 나뉘고 줄 끝 빈칸이 남는다;
    expect(out.querySelector("script")).toBeNull();
    const marked = parseHtml(sanitizePreviewHtml(SAMPLES["marked"]));
    expect(Array.from(marked.querySelectorAll("g.md-flow-box"), (node) => node.getAttribute("class"))[0]).toContain("md-flow-added");
    expect(marked.querySelector("path.md-flow-line.md-flow-changed")).not.toBeNull();
  });

  it("drops scripts, handlers, outside references and every SVG attribute outside its allowed form", () => {
    const hostile = [
      "<svg><script>alert(1)</script></svg>",
      '<svg onload="alert(1)"><rect/></svg>',
      '<svg><a href="javascript:alert(1)"><text>x</text></a></svg>',
      '<svg><image href="https://evil.example/x.png"/></svg>',
      '<svg><use href="#x"/></svg>',
      "<svg><foreignObject><img src=x onerror=alert(1)></foreignObject></svg>",
      "<svg><style>*{color:red}</style></svg>",
      '<svg><text fill="url(https://evil.example/)">x</text></svg>',
      '<svg class="fixed md-flow"><rect style="fill:url(//x)" stroke="url(#a)"/></svg>',
      '<svg><path d="M0 0 C 10 10 20 20 30 30" fill="red"/></svg>',
      '<svg><g data-box-id="a b&quot;c"><text x="1;2" font-family="url(x)">t</text></g></svg>',
    ].join("");

    const out = sanitizePreviewHtml(hostile);

    expect(out).not.toMatch(/script|onload|onerror|javascript|<image|<use|foreignObject|<style|<a |https|url\(|fixed|style=/i);
    const root = parseHtml(out);
    expect(root.querySelector("path")?.hasAttribute("d")).toBe(false);
    expect(root.querySelector("path")?.hasAttribute("fill")).toBe(false);
    expect(root.querySelector("g")?.hasAttribute("data-box-id")).toBe(false);
    expect(root.querySelector("text")?.getAttributeNames()).toEqual([]);
  });

  it("keeps the target of a linked box only when it is a block marker", () => {
    const out = parseHtml(sanitizePreviewHtml('<svg><g data-ref="b-a1b2"></g><g data-ref="javascript:x"></g><g data-ref="b-A1B2"></g></svg><p data-ref="b-a1b2">글</p>'));

    expect(Array.from(out.querySelectorAll("g"), (node) => node.getAttribute("data-ref"))).toEqual(["b-a1b2", null, null]);
    expect(out.querySelector("p")?.hasAttribute("data-ref")).toBe(false);
  });

  it("drops a link inside the drawing even when its address is a plain https one, and keeps body links", () => {
    const out = parseHtml(
      sanitizePreviewHtml('<p><a href="https://example.com/ok">링크</a></p><svg viewBox="0 0 10 10"><a href="https://example.com/evil"><text x="1" y="2">x</text></a><rect x="1" y="1" width="2" height="2"/></svg>'),
    );

    expect(Array.from(out.querySelectorAll("a"), (node) => node.getAttribute("href"))).toEqual(["https://example.com/ok"]);
    expect(out.querySelector("svg a")).toBeNull();
    expect(out.querySelector("svg rect")).not.toBeNull();
  });

  it("does not let HTML elements carry the drawing's attributes", () => {
    const out = parseHtml(sanitizePreviewHtml('<p x="1" y="2" fill="none" d="M0 0" width="9" data-box-id="n1">a</p><img width="999999" alt="t">'));
    expect(readAttrs(out, "p")).toEqual({});
    expect(readAttrs(out, "img")).toEqual({ alt: "t" });
  });
});

describe("placeGuides", () => {
  it("puts each guide under its own chapter as text, and leaves a guide without a chapter out", () => {
    const html = '<div class="md-clause" data-depth="1"><span class="md-number">1</span><h1 data-line="0">목적</h1></div><h1 data-line="2">절차</h1>';
    const placed = placeGuides(html, [{ line: 0, text: "<b>목적</b>을 쓰세요." }, { line: 2, text: "순서대로." }, { line: 9, text: "없는 장" }]);
    expect(sanitizePreviewHtml(placed)).toBe(
      '<div class="md-clause" data-depth="1"><span class="md-number">1</span><h1 data-line="0">목적</h1></div><p class="md-guide" data-depth="1">&lt;b&gt;목적&lt;/b&gt;을 쓰세요.</p><h1 data-line="2">절차</h1><p class="md-guide" data-depth="1">순서대로.</p>',
    );
  });
});

describe("nameDocumentFields", () => {
  it("names the fields it knows in the language of the screen and leaves everything else", () => {
    const t = (key: string) => ({ "front-matter.doc_no": "문서 번호", "front-matter.title": "제목" })[key] ?? key;
    const html = '<table class="md-meta"><tbody><tr><th>doc_no</th><td>title</td></tr><tr><th>title</th><td>A &amp; B</td></tr><tr><th>owner</th><td>x</td></tr></tbody></table>';
    expect(nameDocumentFields(html, t)).toBe('<table class="md-meta"><tbody><tr><th>문서 번호</th><td>title</td></tr><tr><th>제목</th><td>A &amp; B</td></tr><tr><th>owner</th><td>x</td></tr></tbody></table>');
    expect(nameDocumentFields("<table><tbody><tr><th>title</th></tr></tbody></table>", t)).toContain("<th>title</th>"); // 본문의 표는 사람의 글이다
  });
});
