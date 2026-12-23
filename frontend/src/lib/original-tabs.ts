// 원래 Word의 탭 — 그리개는 탭을 빈칸 하나로 그린다. 서버가 탭마다 글자 스타일의 이름에 적어 보낸 탭 자리(backend view_paragraph.py TAB_STYLE, 계약 "보기용 사본")를 읽어, 배치된 뒤에 잰 곳에서 다음 자리까지 벌린다.
// 번호와 글 사이도 탭이라, 이것이 없으면 번호 목록의 첫 줄이 둘째 줄보다 앞에서 시작한다.

type TabKind = "l" | "c" | "r" | "d"; // 왼쪽 · 가운데 · 오른쪽 · 소수점
type TabLeader = "n" | "d" | "h" | "u" | "m"; // 없음 · 점 · 줄표 · 밑줄 · 가운뎃점

export interface TabStop {
  at: number; // pt — 글의 왼쪽 끝(여백이나 칸의 안쪽)에서
  kind: TabKind;
  leader: TabLeader;
}

export interface TabRule {
  interval: number; // pt — 정한 자리를 지난 뒤의 기본 간격
  stops: readonly TabStop[]; // 가까운 것부터
}

const TAB_SELECTOR = 'span[class*="ov_smde-tab-"]';
const RULE_RE = /(?:^|\s)ov_smde-tab-(\d+)((?:-\d+[lcrd][ndhum])*)(?=\s|$)/;
const TWIPS_PER_POINT = 20;
const SLACK = 0.5; // pt — 자리에 거의 닿은 글은 그 자리를 지난 것으로. 폭을 재는 오차에 탭이 0으로 접히지 않게
const LEADER_LINES: Partial<Record<TabLeader, string>> = { d: "underline dotted", m: "underline dotted", h: "underline dashed", u: "underline" };

export function readTabRule(className: string): TabRule | null {
  const found = RULE_RE.exec(className);
  if (!found) return null;
  const stops = Array.from(found[2].matchAll(/-(\d+)([lcrd])([ndhum])/g), ([, at, kind, leader]) => ({ at: Number(at) / TWIPS_PER_POINT, kind: kind as TabKind, leader: leader as TabLeader }));
  return { interval: Number(found[1]) / TWIPS_PER_POINT, stops };
}

/** at을 지나 처음 나오는 탭 자리 — 정한 것이 없으면 기본 간격의 다음 자리 */
export function findStop({ interval, stops }: TabRule, at: number): TabStop {
  const next = stops.find((stop) => stop.at > at + SLACK);
  return next ?? { at: (Math.floor((at + SLACK) / interval) + 1) * interval, kind: "l", leader: "n" };
}

/** 탭의 폭 — after는 탭 뒤로 이어진 글의 폭(다음 탭까지). 오른쪽 맞춤은 그 글이 자리에서 끝나게, 가운데 맞춤은 걸치게 */
export function measureTab(stop: TabStop, at: number, after: number): number {
  const share = { l: 0, c: 0.5, r: 1, d: 1 }[stop.kind]; // 소수점 맞춤은 오른쪽 맞춤으로 — 수의 끝은 가지런하다
  return Math.max(stop.at - at - after * share, 0);
}

interface TabbedParagraph {
  paragraph: HTMLElement;
  tabs: { element: HTMLElement; rule: TabRule }[];
  indent: number; // pt — 문단의 들여쓰기
  scale: number; // 화면 px ÷ pt — 종이를 줄여 그렸으면 그만큼 작다
}

const POINTS_PER_PX = 72 / 96;

/** 계산된 길이를 pt로 — 브라우저는 px로 준다 */
function readPoints(length: string): number {
  const value = Number.parseFloat(length) || 0;
  return length.endsWith("pt") ? value : value * POINTS_PER_PX;
}

/** 탭이 든 문단들 — 가운데 · 오른쪽 맞춤은 뺀다: 탭을 벌리면 줄이 통째로 밀린다 */
function listTabbed(body: HTMLElement): TabbedParagraph[] {
  const view = body.ownerDocument.defaultView;
  const found = new Map<HTMLElement, TabbedParagraph | null>();
  const scales = new Map<Element, number>();
  for (const element of body.querySelectorAll<HTMLElement>(TAB_SELECTOR)) {
    const rule = readTabRule(element.className);
    const [paragraph, paper] = [element.closest("p"), element.closest<HTMLElement>("section")];
    if (!view || !rule || !paragraph || !paper) continue;
    if (!found.has(paragraph)) {
      const style = view.getComputedStyle(paragraph);
      const scale = scales.get(paper) ?? paper.getBoundingClientRect().width / Number.parseFloat(paper.style.width);
      scales.set(paper, scale);
      const isMoved = style.textAlign === "center" || style.textAlign === "right";
      found.set(paragraph, isMoved ? null : { paragraph, tabs: [], indent: readPoints(style.getPropertyValue("margin-inline-start")), scale });
    }
    found.get(paragraph)?.tabs.push({ element, rule });
  }
  return Array.from(found.values()).filter((each) => each !== null);
}

function readWidthAfter(paragraph: HTMLElement, tab: HTMLElement, next: HTMLElement | undefined): number {
  const range = paragraph.ownerDocument.createRange();
  range.setStartAfter(tab);
  if (next) range.setEndBefore(next);
  else range.setEndAfter(paragraph.lastChild ?? tab);
  return range.getBoundingClientRect().width;
}

/** 탭 하나에 더할 폭(pt)과 채움 */
function readTab({ paragraph, tabs, indent, scale }: TabbedParagraph, index: number): { tab: HTMLElement; extra: number; leader: TabLeader } {
  const { element: tab, rule } = tabs[index];
  const box = tab.getBoundingClientRect();
  const at = (box.left - paragraph.getBoundingClientRect().left) / scale + indent;
  const stop = findStop(rule, at);
  const after = stop.kind === "l" ? 0 : readWidthAfter(paragraph, tab, tabs[index + 1]?.element) / scale;
  return { tab, extra: measureTab(stop, at, after) - box.width / scale, leader: stop.leader };
}

const settled = new WeakSet<HTMLElement>(); // 틀을 옮길 때마다 다시 재지 않는다

/** 그린 문서의 탭을 모두 벌린다 — 틀에 붙어 배치된 뒤에 부른다. 배치되지 않았으면(보이지 않는 틀 · jsdom) 다음에 불릴 때 */
export function layOutTabs(body: HTMLElement): void {
  if (settled.has(body) || !(body.querySelector("section")?.getBoundingClientRect().width ?? 0)) return;
  settled.add(body);
  const tabbed = listTabbed(body);
  for (const { tabs } of tabbed) for (const { element } of tabs) element.textContent = " "; // 빈칸의 폭을 늘린다(word-spacing) — 밑줄 친 탭의 줄이 그대로 이어진다
  const longest = Math.max(0, ...tabbed.map(({ tabs }) => tabs.length));
  for (let index = 0; index < longest; index += 1) {
    // 앞 탭을 벌려야 뒤 탭의 자리를 안다. 문단마다의 같은 차례를 모아 읽고 모아 쓴다 — 하나씩 하면 탭마다 문서를 다시 배치한다
    const found = tabbed.filter(({ tabs }) => index < tabs.length).map((each) => readTab(each, index));
    for (const { tab, extra, leader } of found) {
      tab.style.wordSpacing = `${extra.toFixed(2)}pt`;
      const line = LEADER_LINES[leader];
      if (line) tab.style.textDecoration = line;
    }
  }
}
