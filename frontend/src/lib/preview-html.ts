// 미리보기 HTML 거르기 — 서버(app/dialect/html.py)가 내는 태그 · 속성만 남긴다. 서버가 이미 이스케이프하지만 화면에 HTML을 넣는 길이라 한 번 더 거른다.
import DOMPurify, { type Config, type DOMPurify as Purifier } from "dompurify";

import type { ChapterGuide } from "./api-preview";
import { MESSAGES, type Translate } from "./i18n-messages";

const ALLOWED_TAGS = [
  "h1", "h2", "h3", "h4", "h5", "h6", "p", "br", "hr", "strong", "em", "s", "code", "a", "img", "span", "div", "pre",
  "ul", "ol", "li", "blockquote", "figure", "figcaption", "table", "colgroup", "col", "thead", "tbody", "tr", "th", "td",
];
// 주소가 아닌 속성 — DOMPurify는 허용한 속성 값도 주소 규칙(ALLOWED_URI_REGEXP)으로 보므로 따로 알린다. start는 서버가 번호 목록에 쓴다
const PLAIN_ATTR = ["data-line", "data-depth", "data-block-id", "data-ai-draft", "data-icon-key", "data-icon-status", "data-asset-id", "colspan", "rowspan", "rel", "target", "start"];
// 흐름도 그림(서버가 그린 SVG, D42) — 태그 다섯과 속성 열다섯 개만. image · use · foreignObject · style · a · script는 없고, 속성은 SVG 안에서만, 값 꼴까지 본다
const SVG_TAGS = ["svg", "g", "path", "rect", "text"];
const NUMBER = "-?\\d+(?:\\.\\d+)?(?:e[+-]?\\d+)?"; // Python `:g`가 아주 크거나 작은 수에 지수 꼴을 쓴다
const NUMBER_RE = new RegExp(`^${NUMBER}$`);
const SVG_ATTR_RES: Record<string, RegExp> = {
  viewbox: new RegExp(`^0 0 ${NUMBER} ${NUMBER}$`),
  width: NUMBER_RE,
  height: NUMBER_RE,
  x: NUMBER_RE,
  y: NUMBER_RE,
  rx: NUMBER_RE,
  "stroke-width": NUMBER_RE,
  "font-size": NUMBER_RE,
  d: /^[MLZ0-9eE.+\- ]+$/, // 꺾은선과 화살촉 — 곡선 · 호 명령은 쓰지 않는다
  fill: /^(?:none|currentColor|#fff)$/, // url(…)로 바깥 자원을 부르지 못하게 값까지 본다
  stroke: /^(?:none|currentColor|#fff)$/,
  "text-anchor": /^(?:start|middle|end)$/,
  "font-family": /^[\p{L}\p{N} ,'-]+$/u,
  "data-box-id": /^[\w-]{1,64}$/,
  "data-ref": /^b-[a-z0-9]{4,12}$/, // 링크가 있는 상자 — 누르면 갈 블록의 표지(서버 types.py BLOCK_ID_PATTERN)
};
const SVG_NS = "http://www.w3.org/2000/svg";
const DOC_LINK_ATTRS: ReadonlySet<string> = new Set(["href", "data-ref"]);
const ALLOWED_ATTR = [...PLAIN_ATTR, ...Object.keys(SVG_ATTR_RES), "class", "style", "alt", "href"]; // src는 없다 — 그림은 useMediaBlobs가 인증 헤더로 받아 꽂는다
const LINK_RE = /^(?:https?|mailto):/i; // href만 이 규칙을 탄다
const TEXT_ALIGN_RE = /^\s*text-align\s*:\s*(?:left|center|right)\s*;?\s*$/i; // 서버가 쓰는 style은 둘뿐이다 — 표 칸의 맞춤과
const COLUMN_WIDTH_RE = /^width:(?:[1-9]\d?|100)%$/; // 열의 폭(<col>에만, 설계 S28)
const CLASS_RE = /^md-[a-z0-9-]+$/; // 서버 클래스는 md- 접두 — 앱의 Tailwind 클래스(fixed · inset-0 …)를 끌어 쓰지 못하게

const CONFIG: Config = {
  ALLOWED_TAGS: [...ALLOWED_TAGS, ...SVG_TAGS],
  ALLOWED_ATTR,
  ADD_URI_SAFE_ATTR: [...PLAIN_ATTR, ...Object.keys(SVG_ATTR_RES)],
  ALLOW_DATA_ATTR: false,
  ALLOW_ARIA_ATTR: false,
  ALLOWED_URI_REGEXP: LINK_RE,
};

/** 문서 안 링크인가 — <a href="#b-xxxx" data-ref="b-xxxx">, 둘이 같은 표지일 때만. 밖으로 나가지 않는 주소는 이 꼴 하나뿐이고, 누르면 화면이 그 블록을 보인다(doc-links.ts) */
function isDocLink(node: Element): boolean {
  const blockId = node.getAttribute("data-ref") ?? "";
  return node.localName === "a" && node.namespaceURI !== SVG_NS && SVG_ATTR_RES["data-ref"].test(blockId) && node.getAttribute("href") === `#${blockId}`;
}

let purifier: Purifier | null = null;

// 고리는 이 미리보기 전용 인스턴스에만 건다 — 기본 인스턴스에 걸면 다른 쓰임(붙여넣기 변환 등)에도 걸린다
function createPurifier(win: Window & typeof globalThis): Purifier {
  const created = DOMPurify(win);
  created.addHook("uponSanitizeAttribute", (node, data) => {
    if (DOC_LINK_ATTRS.has(data.attrName) && isDocLink(node)) {
      data.forceKeepAttr = true; // 주소 규칙(LINK_RE)은 바깥 주소만 안다
      return;
    }
    const valueRe = SVG_ATTR_RES[data.attrName.toLowerCase()];
    if (valueRe && !(node.namespaceURI === SVG_NS && valueRe.test(data.attrValue))) data.keepAttr = false; // SVG 밖 · 정한 꼴 밖의 값은 버린다
    if (data.attrName === "style" && !(node.localName === "col" ? COLUMN_WIDTH_RE : TEXT_ALIGN_RE).test(data.attrValue)) data.keepAttr = false;
    if (data.attrName === "class") {
      data.attrValue = data.attrValue.split(/\s+/).filter((name) => CLASS_RE.test(name)).join(" ");
      if (data.attrValue === "") data.keepAttr = false;
    }
  });
  created.addHook("uponSanitizeElement", (node) => {
    // <a>는 본문 링크를 위해 허용 태그에 있어 SVG 안의 <a href="https://…">도 통과한다 — 서버 그림에는 없으니 SVG 안의 링크는 통째로 뗀다
    if (node instanceof win.Element && node.namespaceURI === SVG_NS && node.nodeName.toLowerCase() === "a") node.parentNode?.removeChild(node);
  });
  created.addHook("afterSanitizeAttributes", (node) => {
    // 새 탭으로 여는 링크가 이 창(window.opener)을 만지지 못하게 — 서버가 단 rel과 같은 값
    if (node instanceof win.HTMLAnchorElement && node.hasAttribute("target")) node.setAttribute("rel", "noopener noreferrer");
  });
  return created;
}

export function sanitizePreviewHtml(html: string): string {
  // 서버 렌더에는 창이 없어 DOMPurify가 거르지 못하고 글을 그대로 돌려준다 — 미리보기는 브라우저에서만 받으므로 빈 글
  if (typeof window === "undefined") return "";
  purifier ??= createPurifier(window);
  return purifier.sanitize(html, CONFIG);
}

/** 빈 장의 안내 글을 그 제목 아래에 넣은 HTML — 거르기 전의 글에 넣고, 거르는 것은 보이는 쪽(PreviewHtml)이 한다 */
export function placeGuides(html: string, guides: readonly ChapterGuide[]): string {
  if (guides.length === 0 || typeof window === "undefined") return html;
  const page = new DOMParser().parseFromString(html, "text/html");
  for (const { line, text } of guides) {
    const heading = page.querySelector(`h1[data-line="${line}"]`);
    const guide = page.createElement("p");
    guide.className = "md-guide";
    guide.dataset.depth = "1";
    guide.textContent = text;
    (heading?.closest(".md-clause") ?? heading)?.after(guide);
  }
  return page.body.innerHTML;
}

/** 문서 정보 표(md-meta — 비교 · 나란히 보기)의 칸 이름을 화면 말로. 서버는 원문의 이름(doc_no …) 그대로 보낸다 */
export function nameDocumentFields(html: string, t: Translate): string {
  if (!html.includes("md-meta") || typeof window === "undefined") return html;
  const page = new DOMParser().parseFromString(html, "text/html");
  page.querySelectorAll(".md-meta th").forEach((cell) => {
    const key = `front-matter.${cell.textContent ?? ""}`;
    if (key in MESSAGES.en) cell.textContent = t(key);
  });
  return page.body.innerHTML;
}
