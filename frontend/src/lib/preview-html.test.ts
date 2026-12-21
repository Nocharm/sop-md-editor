// 미리보기 HTML 거르기 시험 — 서버(app/dialect/html.py)가 내는 꼴은 남기고 스크립트 · 처리기 · 위험한 주소 · 낯선 클래스 · 글 맞춤 밖 style은 지운다.
import { describe, expect, it } from "vitest";

import { sanitizePreviewHtml } from "./preview-html";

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
